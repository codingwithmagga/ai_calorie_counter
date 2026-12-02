# Production image for the NutriLog backend. Build context: ../backend
#   docker build -f deploy/backend.Dockerfile -t nutrilog-backend backend
FROM ghcr.io/astral-sh/uv:0.13.9 AS uv

FROM python:3.12.16-slim-trixie AS build
COPY --from=uv /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never UV_NO_BUILD=1
WORKDIR /app
# Dependencies first, so this layer is cached until the lockfile changes.
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev --no-install-project
COPY app ./app
COPY migrations ./migrations
COPY alembic.ini ./

FROM python:3.12.16-slim-trixie
ENV PATH="/app/.venv/bin:$PATH" PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
RUN groupadd --system --gid 10001 app \
    && useradd --system --uid 10001 --gid app --no-create-home --shell /usr/sbin/nologin app
WORKDIR /app
COPY --from=build --chown=root:root /app /app
USER 10001:10001
EXPOSE 8000
# Listens on IPv6 only ("::" is IPv6-only in asyncio). The proxy network is
# dual-stack, so Caddy reaches it over IPv6; the database network stays IPv4.
# One worker is enough for a family and keeps memory low. Behind the reverse
# proxy only: forwarding headers are honoured solely for the addresses listed
# in FORWARDED_ALLOW_IPS (uvicorn reads it from the environment).
CMD ["uvicorn", "app.main:app", "--host", "::", "--port", "8000", "--workers", "1"]
HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
    CMD ["python", "-c", "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://[::1]:8000/health', timeout=4).status == 200 else 1)"]
