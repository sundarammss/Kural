FROM ghcr.io/astral-sh/uv:0.14.0@sha256:63f073253f2826c7776cfd6072c08003422c4ada0ed87c7edc734ad2358f2c7f AS uv
FROM python:3.11-slim-bookworm@sha256:e71b1f7571b52420579dcbbc36b618151cb8658e6ad85a479ee247d1a784969f AS runtime
COPY --from=uv /uv /usr/local/bin/uv
WORKDIR /app
ENV UV_PYTHON_DOWNLOADS=never UV_LINK_MODE=copy PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
RUN apt-get update && apt-get install -y --no-install-recommends libgomp1 libsndfile1 ca-certificates \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --create-home --uid 10001 kural && install -d -o kural /data /models
COPY pyproject.toml uv.lock ./
RUN --mount=type=cache,target=/root/.cache/uv uv sync --locked --no-dev --no-install-project
COPY alembic.ini ./
COPY app app
COPY migrations migrations
COPY policies policies
COPY scripts scripts
USER kural
EXPOSE 8000
CMD ["uv", "run", "--no-sync", "python", "-m", "scripts.container_start"]
