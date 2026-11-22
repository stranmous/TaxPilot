FROM python:3.12-slim

COPY --from=ghcr.io/astral-sh/uv:latest /uv /bin/uv

WORKDIR /app

ARG UV_DEFAULT_INDEX=https://pypi.org/simple

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_HTTP_TIMEOUT=60 \
    UV_PROJECT_ENVIRONMENT=/app/.venv \
    PATH="/app/.venv/bin:$PATH"

COPY backend/pyproject.toml backend/uv.lock ./
RUN --mount=type=cache,target=/root/.cache/uv \
    uv venv /app/.venv \
    && CV_VER=$(uv export --frozen --no-dev --no-hashes --no-emit-project --no-annotate | grep -E '^opencv-python==' | head -n1 | sed 's/^opencv-python==//') \
    && uv pip install --python /app/.venv/bin/python --no-deps --index-url "${UV_DEFAULT_INDEX}" "opencv-python-headless==${CV_VER}"

RUN --mount=type=cache,target=/root/.cache/uv \
    uv export --frozen --no-dev --no-hashes --no-emit-project --no-annotate \
    | grep -v -E '^opencv-python==' > /tmp/requirements.txt \
    && UV_CONCURRENT_DOWNLOADS=4 uv pip install --python /app/.venv/bin/python --no-deps --index-url "${UV_DEFAULT_INDEX}" -r /tmp/requirements.txt \
    && rm -f /tmp/requirements.txt \
    && python -c "import cv2, rapidocr_onnxruntime, pymupdf, sklearn, fastembed, reportlab; print('RUNTIME_IMPORTS_OK', cv2.__version__)"

COPY backend/alembic.ini ./alembic.ini
COPY backend/alembic ./alembic
COPY backend/app ./app
COPY backend/docker_entrypoint.py ./docker_entrypoint.py
COPY ml/eval_reports ./ml/eval_reports

RUN useradd --create-home --shell /bin/bash taxpilot \
    && mkdir -p /data/vault /data/exports /data/fastembed_cache \
    && chown -R taxpilot:taxpilot /app /data

USER taxpilot

EXPOSE 8000

HEALTHCHECK --interval=15s --timeout=5s --start-period=60s --retries=6 \
    CMD ["python", "-c", "import urllib.request, sys; r = urllib.request.urlopen('http://127.0.0.1:8000/api/v1/health', timeout=3); sys.exit(0 if r.status == 200 else 1)"]

CMD ["python", "docker_entrypoint.py"]
