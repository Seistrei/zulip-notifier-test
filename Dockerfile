FROM python:3.12-slim AS base
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /app
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY bot/ ./bot/
RUN useradd --create-home --uid 1000 appuser \
    && mkdir -p /data \
    && chown -R appuser:appuser /data

FROM base AS test
COPY requirements-dev.txt ./
RUN pip install --no-cache-dir -r requirements-dev.txt
COPY conftest.py ./
COPY tests/ ./tests/
USER appuser
CMD ["pytest", "-q", "-p", "no:cacheprovider"]

# Last stage = what a plain `docker build` / the bot service produces.
FROM base AS runtime
USER appuser
CMD ["python", "-m", "bot.main"]
