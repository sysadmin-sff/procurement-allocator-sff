"""Run via ssh tech. No credentials or staff email addresses in the output."""

import json
import subprocess
import sys
from pathlib import Path


def run(args, source):
    p = subprocess.run(["docker", *args], input=source.encode(), capture_output=True, timeout=720)
    if p.returncode:
        raise RuntimeError("Reader failed")
    return json.loads(p.stdout)


def execute(amo_source, channel_source, start, end):
    crm = run(
        [
            "exec",
            "-i",
            "procurement-allocator-sff-measurements-worker-1",
            "python",
            "-",
            str(start),
            str(end),
        ],
        amo_source,
    )
    users = crm.pop("users")
    if channel_source:
        image = subprocess.check_output(
            ["docker", "inspect", "-f", "{{.Image}}", "procurement-allocator-sff-backend-1"],
            text=True,
        ).strip()
        args = [
            "run",
            "--rm",
            "-i",
            "--read-only",
            "--user",
            "1000:1000",
            "--cap-drop=ALL",
            "--security-opt=no-new-privileges",
        ]
        for key in ("google-workspace", "ringcentral"):
            path = Path.home() / ".config/sff-pm" / (key + ".json")
            if path.is_file():
                args.extend(
                    ["--mount", f"type=bind,src={path},dst=/run/secrets/{key}.json,readonly"]
                )
        crm["channels"] = run(
            [*args, "--entrypoint", "python", image, "-B", "-", str(start), str(end)],
            "PILOT_USERS=" + repr(users) + "\n" + channel_source,
        )
    print(json.dumps(crm))


if __name__ == "__main__":
    execute(*json.load(sys.stdin))
