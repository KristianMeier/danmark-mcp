# Hostet danmark-mcp: streamable HTTP på port 8000.
#   docker build -t danmark-mcp .
#   docker run -p 8000:8000 danmark-mcp
# Med Redis som delt cache: se deploy/docker-compose.yml.

FROM ghcr.io/astral-sh/uv:python3.12-bookworm-slim AS build
WORKDIR /app
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
COPY pyproject.toml uv.lock README.md LICENSE ./
RUN uv sync --locked --no-dev --no-install-project
COPY src ./src
RUN uv sync --locked --no-dev --no-editable

# Kun til tests (docker compose run --rm test). Projektmappen ligger i /projekt, og koden læses derfra,
# så en rettelse kan testes uden at bygge igen. Der efterlades ingen __pycache__ eller .pytest_cache.
FROM build AS test
RUN uv sync --locked --no-install-project
ENV PATH="/app/.venv/bin:$PATH" PYTHONPATH=/projekt/src PYTHONDONTWRITEBYTECODE=1
WORKDIR /projekt
CMD ["pytest", "-q", "-p", "no:cacheprovider"]

FROM python:3.12-slim-bookworm
RUN useradd --create-home --uid 1000 app && mkdir -p /data/cache /data/historik && chown -R app /data
COPY --from=build /app/.venv /app/.venv
ENV PATH="/app/.venv/bin:$PATH" \
    PYTHONUNBUFFERED=1 \
    DANMARK_MCP_CACHE_DIR=/data/cache
USER app
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=3)"]
CMD ["danmark-mcp", "--transport", "streamable-http", "--host", "0.0.0.0", "--port", "8000"]
