FROM ghcr.io/astral-sh/uv:0.12.5 AS uv

FROM python:3.13-bookworm

LABEL org.opencontainers.image.source="https://github.com/sam-d-beamer/wordle-gwc"

ENV PATH="/app/.venv/bin:$PATH" \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_PYTHON_DOWNLOADS=never

WORKDIR /app

COPY pyproject.toml uv.lock ./
RUN --mount=from=uv,source=/uv,target=/bin/uv uv sync --locked --no-dev --no-cache
COPY main.py auth.py database.py games.py league_play.py league_scoring.py league_standings.py leagues.py player_profile.py wordle.py ./
COPY data ./data

USER 10001:10001
EXPOSE 8000
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000"]
