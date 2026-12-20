# MortgageMate in one container: the React site is built first, then the Python server serves it.
#
#   docker build -t mortgagemate .
#   docker run -p 8000:8000 -e MORTGAGEMATE_ADMIN_EMAIL=you@example.com -e MORTGAGEMATE_ADMIN_PASSWORD=... mortgagemate
#
# Nothing secret is baked into the image: every password and key arrives as an environment variable at run time.

# ---- stage 1: build the website ------------------------------------------------------------------
FROM node:22-slim AS web
WORKDIR /web
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

# ---- stage 2: the server -------------------------------------------------------------------------
FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PIP_NO_CACHE_DIR=1

# The OCR program that reads scanned documents (a normal Linux package).
RUN apt-get update && apt-get install -y --no-install-recommends tesseract-ocr \
    && rm -rf /var/lib/apt/lists/*

# A normal user instead of root: if the server were ever broken into, it could do less.
RUN useradd --create-home --uid 10001 mortgagemate
WORKDIR /srv

COPY requirements.txt .
RUN pip install -r requirements.txt

COPY alembic.ini ./
COPY alembic ./alembic
COPY app ./app
COPY data ./data
COPY --from=web /web/dist ./frontend/dist
RUN chown -R mortgagemate:mortgagemate /srv
USER mortgagemate

EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=40s \
    CMD python -c "import os,urllib.request; urllib.request.urlopen('http://127.0.0.1:%s/health' % os.environ.get('PORT','8000'), timeout=4)"

# 1) bring the database up to date (safe to repeat), 2) start the server. Hosts tell us the port in $PORT.
# --proxy-headers: the host's front door speaks HTTPS and passes the request on to us.
CMD ["sh", "-c", "alembic upgrade head && exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000} --proxy-headers --forwarded-allow-ips='*'"]
