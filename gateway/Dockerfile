FROM python:3.12-slim@sha256:2f17fc044b579bab302c2e8054d3a686e2cb9a83de48e70534b94cd8ebbe06a9
ENV PIP_NO_CACHE_DIR=1 PYTHONUNBUFFERED=1 TOKENIZERS_PARALLELISM=false HF_HUB_DISABLE_PROGRESS_BARS=1
COPY requirements.lock /tmp/requirements.lock
RUN pip install --no-deps torch==2.14.0+cpu --index-url https://download.pytorch.org/whl/cpu \
    && grep -v '^torch==' /tmp/requirements.lock > /tmp/requirements.txt \
    && pip install --no-deps -r /tmp/requirements.txt \
    && pip check
WORKDIR /srv
COPY app /srv/app
EXPOSE 8000
CMD ["python", "-m", "app.main"]
