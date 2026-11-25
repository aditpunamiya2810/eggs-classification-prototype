FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 \
    HOME=/tmp YOLO_CONFIG_DIR=/tmp/ultralytics MPLCONFIGDIR=/tmp/matplotlib \
    TORCH_HOME=/tmp/torch OMP_NUM_THREADS=2 MKL_NUM_THREADS=2 PORT=7860
RUN apt-get update && apt-get install -y --no-install-recommends libgl1 libglib2.0-0 ffmpeg && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY requirements.txt .
RUN pip install --index-url https://download.pytorch.org/whl/cpu torch==2.11.0 torchvision==0.26.0 && pip install -r requirements.txt
COPY eggscope ./eggscope
COPY models ./models
COPY scripts ./scripts
COPY run.py CAPTURE_SETUP.md ./
RUN python scripts/smoke_models.py && chmod -R a-w /app && useradd --uid 1000 --no-create-home appuser
USER 1000
EXPOSE 7860
HEALTHCHECK --interval=30s --timeout=5s --start-period=180s --retries=3 CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:7860/readyz',timeout=4)"
CMD ["python","run.py"]
