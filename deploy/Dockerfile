FROM node:22-alpine AS frontend
WORKDIR /build
COPY frontend/package*.json ./
RUN npm ci
COPY frontend/ ./
RUN npm test && npm run build

FROM python:3.12-slim AS model
WORKDIR /model
RUN python - <<'PY'
from hashlib import sha256
from pathlib import Path
from urllib.request import urlopen

root = ("https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2/resolve/"
        "1110a243fdf4706b3f48f1d95db1a4f5529b4d41")
files = {
    "tokenizer.json": "be50c3628f2bf5bb5e3a7f17b1f74611b2561a3a27eeab05e5aa30f411572037",
    "onnx/model.onnx": "6fd5d72fe4589f189f8ebc006442dbb529bb7ce38f8082112682524616046452",
}
for name, expected in files.items():
    with urlopen(f"{root}/{name}", timeout=120) as response:
        contents = response.read()
    if sha256(contents).hexdigest() != expected:
        raise RuntimeError(f"Checksum mismatch for {name}")
    Path(Path(name).name).write_bytes(contents)
PY

FROM python:3.12-slim
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 \
    PUBLIC_DEMO=true COOKIE_SECURE=true SESSION_TTL_HOURS=24 LLM_PROVIDERS=none MIN_SIMILARITY=0.40 \
    MAX_UPLOAD_MB=2 OCR_DPI=150 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 \
    ONNX_MODEL_DIR=/app/model FRONTEND_DIST=/app/dist
COPY deploy/requirements.txt ./requirements.txt
RUN apt-get update \
    && apt-get install -y --no-install-recommends tesseract-ocr tesseract-ocr-eng \
    && rm -rf /var/lib/apt/lists/* \
    && pip install --no-cache-dir -r requirements.txt
COPY --chown=10001:10001 --from=model /model ./model
COPY --chown=10001:10001 --from=frontend /build/dist ./dist
COPY --chown=10001:10001 backend/app ./app
USER 10001
EXPOSE 10000
CMD ["sh", "-c", "exec uvicorn app.main:app --host 0.0.0.0 --port \"${PORT:-10000}\" --limit-concurrency 24"]
