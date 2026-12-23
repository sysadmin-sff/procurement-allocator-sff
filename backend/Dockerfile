# syntax=docker/dockerfile:1

# --- build stage: compile deps (psycopg[binary]/pgvector wheels, ortools) ---
# separately from the runtime image, so the final image doesn't carry
# compilers/headers it never needs at run time.
FROM python:3.10-slim AS build

WORKDIR /app

RUN apt-get update \
    && apt-get install -y --no-install-recommends build-essential \
    && rm -rf /var/lib/apt/lists/*

COPY pyproject.toml ./
COPY app ./app

# Installs into the system site-packages of THIS stage only; copied wholesale
# into the runtime stage below rather than re-resolved there.
RUN pip install --no-cache-dir --prefix=/install .

# --- runtime stage ---
FROM python:3.10-slim AS runtime

WORKDIR /app

RUN groupadd --system app && useradd --system --gid app --no-create-home app

# DejaVu Sans: a TTF with Cyrillic for the measurements PDF (ADR-0063).
RUN apt-get update \
    && apt-get install -y --no-install-recommends fonts-dejavu-core \
    && rm -rf /var/lib/apt/lists/*

COPY --from=build /install /usr/local
COPY app ./app
COPY alembic ./alembic
COPY alembic.ini ./alembic.ini
COPY data ./data

RUN mkdir -p /run/gantt && chown app:app /run/gantt
# ADR-0091: seeds the pm_data volume; group-writable for pm-worker (uid 1000, gid app).
RUN mkdir -p /data/pm && chown app:app /data/pm && chmod 775 /data/pm
USER app

# Binds 0.0.0.0 *inside the container* so other containers on the compose
# network (nginx) can reach it by service name — this is not "exposed to the
# internet": docker-compose.yml never publishes this port to the host (no
# `ports:` mapping), so it is unreachable from outside the docker network.
EXPOSE 8000

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
