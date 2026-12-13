FROM node:22-bookworm-slim AS webapp
WORKDIR /build
COPY webapp/package.json webapp/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY webapp/ ./
ARG NUTRIUM_RELEASE=unversioned
ENV VITE_NUTRIUM_RELEASE=$NUTRIUM_RELEASE
RUN npm run build

FROM ghcr.io/astral-sh/uv:0.13.10 AS uv
FROM python:3.13-slim-bookworm
ARG NUTRIUM_RELEASE=unversioned
LABEL org.opencontainers.image.revision=$NUTRIUM_RELEASE
ENV NUTRIUM_RELEASE=$NUTRIUM_RELEASE
COPY --from=uv /uv /usr/local/bin/uv
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 MPLCONFIGDIR=/tmp/matplotlib
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg && rm -rf /var/lib/apt/lists/*
COPY pyproject.toml uv.lock .python-version ./
RUN uv sync --locked --no-dev --no-install-project
COPY nutrium ./nutrium
COPY --from=webapp /build/dist ./webapp/dist
COPY migrations ./migrations
COPY alembic.ini ./
RUN useradd --no-create-home --uid 10001 nutrium
USER 10001
ENV PATH="/app/.venv/bin:${PATH}"
CMD ["python", "-m", "nutrium.telegram"]
