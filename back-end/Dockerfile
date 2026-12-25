# Connecttr API (FastAPI). Built for linux/arm64 on AWS Fargate; runs anywhere.
FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
WORKDIR /app

COPY requirements.txt .
RUN pip install -r requirements.txt

COPY app ./app
RUN useradd --system --uid 10001 api && chown -R api /app
USER api

EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=4)"
# --proxy-headers: behind CloudFront + the load balancer, trust X-Forwarded-Proto/For
# Only trust X-Forwarded-For from the proxy in front (Caddy / the load balancer):
# trusting every sender lets clients pick their own IP and dodge rate limits.
# FORWARDED_ALLOW_IPS is read by uvicorn itself; default = private networks.
ENV FORWARDED_ALLOW_IPS="127.0.0.1,10.0.0.0/8,172.16.0.0/12,192.168.0.0/16"
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers"]
