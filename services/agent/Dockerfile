FROM python:3.12-slim

WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PORT=8000

# fonts-dejavu-core is required by Role C flat-lay Pillow rendering for Vietnamese diacritics.
# Heavy `ml` (torch/rembg/CLIP) and `crawler` (Playwright/Chromium) extras stay in GitHub Actions only.
RUN apt-get update && apt-get install -y --no-install-recommends fonts-dejavu-core \
    && rm -rf /var/lib/apt/lists/* \
    && pip install --no-cache-dir uv

COPY services/agent/pyproject.toml ./pyproject.toml
RUN uv pip install --system --no-cache ".[cloud]"

COPY services/agent/app ./app
COPY eval ./eval
COPY contracts ./contracts

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
  CMD python -c "import os, urllib.request; urllib.request.urlopen(f'http://127.0.0.1:{os.environ.get(\"PORT\", \"8000\")}/health')" || exit 1

# Auto-use 2 workers only when JOB_STORE=upstash (or explicit WEB_CONCURRENCY) so in-memory render jobs never 404.
CMD ["sh", "-c", "WORKERS=${WEB_CONCURRENCY:-$([ \"${JOB_STORE}\" = \"upstash\" ] && echo 2 || echo 1)}; exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000} --workers ${WORKERS}"]
