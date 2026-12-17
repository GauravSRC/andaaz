# Optionally override this empty stage with the four verified local model files.
FROM scratch AS prepared
FROM python:3.12-slim-bookworm@sha256:44cf1793efa7c7a476bb0f2cff81443f4a072c90c1cb127e2924933daa3e8c64
ENV HOME=/tmp XDG_CACHE_HOME=/tmp/cache PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 \
    WHISPER_ROOT=/opt/whisper-small HF_HUB_OFFLINE=1 \
    OMP_NUM_THREADS=2 OPENBLAS_NUM_THREADS=1
WORKDIR /var/task
RUN apt-get update && apt-get install -y --no-install-recommends \
    ffmpeg libgomp1 ca-certificates && rm -rf /var/lib/apt/lists/*
COPY media-requirements.txt .
RUN python -m pip install --no-cache-dir -r media-requirements.txt
COPY backend/pipeline/weights.py /tmp/weights.py
RUN --mount=from=prepared,target=/tmp/prepared \
    python /tmp/weights.py /tmp/prepared && chmod -R a+rX /opt/whisper-small && rm /tmp/weights.py
COPY backend/ backend/
ENTRYPOINT ["python", "-m", "awslambdaric"]
CMD ["backend.worker.handler"]
