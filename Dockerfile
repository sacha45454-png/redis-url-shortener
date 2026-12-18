FROM python:3.11-slim-bookworm

COPY --from=ghcr.io/astral-sh/uv:0.14.0 /uv /uvx /bin/

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    PYTHONUNBUFFERED=1

WORKDIR /app

COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev

COPY url_shortener ./url_shortener

EXPOSE 8080

CMD [".venv/bin/uvicorn", "url_shortener.app:app", "--host", "0.0.0.0", "--port", "8080"]
