# CPU-only inference image for the EthioCKD clinical API.
#
# The bundle is built and verified inside the image, so the container cannot
# start with an absent or tampered model. The source revision is passed as a
# build arg because the build context has no .git directory; without it the
# manifest would identify the artifacts but not the code (ADR 0005).
FROM python:3.11-slim

ARG SOURCE_COMMIT=unknown
ARG SOURCE_BRANCH=unknown

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    SOURCE_COMMIT=${SOURCE_COMMIT} \
    SOURCE_BRANCH=${SOURCE_BRANCH} \
    HOME=/tmp \
    MPLCONFIGDIR=/tmp/matplotlib \
    NUMBA_CACHE_DIR=/tmp/numba \
    CKD_CORS_ALLOW_ORIGINS="" \
    CKD_MAX_BATCH_BYTES=5000000 \
    CKD_MAX_BATCH_ROWS=5000

WORKDIR /app

# Runtime user first, so ownership can be fixed in one layer.
RUN addgroup --system app && adduser --system --ingroup app --home /app app

COPY requirements.txt requirements-api.txt ./
RUN python -m pip install --upgrade pip \
    && python -m pip install -r requirements-api.txt

COPY . .

# Train, verify every hash against the manifest, and smoke-test an explained
# prediction. A failure here fails the image build.
RUN python scripts/bootstrap_artifacts.py \
    && chown -R app:app /app

USER app

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=10s --start-period=40s --retries=3 \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health/live', timeout=3)"]

# Our middleware emits structured access logs; uvicorn's duplicate line is off.
CMD ["uvicorn", "api.main:app", "--host", "0.0.0.0", "--port", "8000", "--no-access-log"]
