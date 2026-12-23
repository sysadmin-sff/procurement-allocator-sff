#!/usr/bin/env bash
# Installed outside the checkout. Never run a script from an unverified revision.
set -Eeuo pipefail
export PATH=/usr/local/bin:/usr/bin:/bin GIT_TERMINAL_PROMPT=0
state="$HOME/.local/state/procurement"
mkdir -p "$state"
exec 9>"$state/lock"
flock -n 9 || exit 0
cd "$HOME/procurement-allocator-sff"
[[ ! -e "$state/paused" ]] || exit 0
[[ $(git branch --show-current) == main ]] || exit 1
old=$(git rev-parse HEAD)
git fetch --quiet --no-tags origin refs/heads/main:refs/remotes/origin/main
sha=$(git rev-parse origin/main)
[[ "$old" != "$sha" ]] || exit 0
[[ ! -e "$state/failed-$sha" ]] || exit 0
echo "$(date -Is) $old -> $sha"
git diff --quiet HEAD --
git merge-base --is-ancestor "$old" "$sha"
if ! git diff --quiet "$old" "$sha" -- backend/alembic backend/alembic.ini docker-compose.yml; then
    echo "Manual rollout required for migrations or Compose"
    exit 1
fi
api=https://api.github.com/repos/sysadmin-sff/procurement-allocator-sff/actions/workflows/ci.yml/runs
result=$(curl -fsS --max-time 20 "$api?head_sha=$sha&event=push&branch=main&per_page=1" |
    python3 -c '
import json, sys
runs = json.load(sys.stdin)["workflow_runs"]
if runs:
    r = runs[0]
    if (r["event"],r["head_branch"],r["head_sha"],r["status"]) == ("push","main",sys.argv[1],"completed"):
        print(r["conclusion"])
' "$sha")
if [[ "$result" != success ]]; then
    echo "CI: ${result:-pending}"
    exit 0
fi
echo "CI passed"
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT
git archive "$sha" backend frontend | tar -x -C "$tmp"
project=procurement-allocator-sff
compose=(docker compose --profile measurements)
backend=0
frontend=0
git diff --quiet "$old" "$sha" -- backend || backend=1
git diff --quiet "$old" "$sha" -- frontend || frontend=1
# Validate both Dockerfiles on first installation even if only CI files changed.
if (( backend )) || [[ ! -e "$state/verified" ]]; then
    docker build -q -t "$project-backend:candidate" "$tmp/backend"
fi
if (( frontend )) || [[ ! -e "$state/verified" ]]; then
    docker build -q -t "$project-frontend:candidate" "$tmp/frontend"
    docker run --rm --network none "$project-frontend:candidate" test -s /app/dist/index.html
fi
[[ $(git ls-remote origin refs/heads/main | cut -f1) == "$sha" ]] || exit 0
[[ ! -e "$state/paused" && $(git rev-parse HEAD) == "$old" ]] || exit 0
git diff --quiet HEAD --
health() {
    for i in {1..30}; do
        if curl -fs --max-time 3 http://127.0.0.1:8000/health | grep -q '"ok"'; then return 0; fi
        sleep 2
    done
    return 1
}
restart() {
    "${compose[@]}" up -d --no-deps --no-build --force-recreate backend measurements-worker
    # ADR-0091: pm-worker runs the backend image; recreate it once it was started by hand.
    if [[ -n $(docker compose --profile pm ps -q pm-worker) ]]; then
        docker compose --profile pm up -d --no-deps --no-build --force-recreate pm-worker
    fi
}
dist="$PWD/deploy/frontend_dist"
rollback() {
    trap - ERR
    set +e
    touch "$state/failed-$sha"
    echo "Release failed, restoring previous version"
    if (( frontend )); then
        docker run --rm --network none -v "$dist:/out" -v "$tmp/previous:/backup:ro" \
            "$project-frontend:candidate" sh -ec 'cp -a /backup/. /out/'
        docker tag "$project-frontend:previous" "$project-frontend:latest"
    fi
    if (( backend )); then
        for svc in backend measurements-worker; do
            docker tag "$project-$svc:previous" "$project-$svc:latest"
        done
        restart && health && echo "Previous API healthy"
    fi
    exit 1
}
health
if (( backend )); then
    for svc in backend measurements-worker; do
        id=$("${compose[@]}" ps -q "$svc")
        docker tag "$(docker inspect -f '{{.Image}}' "$id")" "$project-$svc:previous"
    done
fi
if (( frontend )); then
    docker tag "$project-frontend:latest" "$project-frontend:previous"
    cp -r "$dist" "$tmp/previous"
fi
trap rollback ERR
if (( backend )); then
    for svc in backend measurements-worker; do
        docker tag "$project-backend:candidate" "$project-$svc:latest"
    done
    restart
    health
    worker=$("${compose[@]}" ps -q measurements-worker)
    for i in {1..45}; do
        status=$(docker inspect -f '{{.State.Health.Status}}' "$worker")
        [[ "$status" == healthy ]] && break
        sleep 4
    done
    [[ "$status" == healthy ]]
fi
if (( frontend )); then
    docker tag "$project-frontend:candidate" "$project-frontend:latest"
    docker run --rm --network none -v "$dist:/out" "$project-frontend:candidate" sh -ec '
        cd /app/dist
        for item in *; do
            if [ "$item" != index.html ]; then cp -r "$item" /out/; fi
        done
        cp index.html /out/.index-next
        mv /out/.index-next /out/index.html'
    curl -fsS --max-time 10 --resolve procurement.screen-pool.com:443:127.0.0.1 \
        https://procurement.screen-pool.com/ | cmp - "$dist/index.html"
fi
git merge --ff-only "$sha"
trap - ERR
echo "$sha" > "$state/verified"
echo "$(date -Is) OK $sha backend=$backend frontend=$frontend"
