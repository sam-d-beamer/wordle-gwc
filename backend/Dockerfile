FROM ghcr.io/astral-sh/uv:0.12.5 AS uv

FROM python:3.13-slim-bookworm

LABEL org.opencontainers.image.source="https://github.com/sam-d-beamer/wordle-gwc"

ENV PATH="/app/.venv/bin:$PATH" \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_PYTHON_DOWNLOADS=never

# The slim image keeps cold starts quick (a ~300 MB pull instead of 1.6 GB). The SQL driver bundled with
# mssql-python needs these system libraries.
RUN apt-get update     && apt-get install --yes --no-install-recommends libltdl7 libkrb5-3 libgssapi-krb5-2     && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY pyproject.toml uv.lock ./
RUN --mount=from=uv,source=/uv,target=/bin/uv uv sync --locked --no-dev --no-cache
# Every top-level module, so a new one can't be left out of the image.
COPY *.py ./
COPY data ./data

USER 10001:10001
EXPOSE 8000
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000"]
