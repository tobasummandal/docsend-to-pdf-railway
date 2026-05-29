FROM python:3.11-slim

RUN apt-get update && apt-get install -y \
    chromium chromium-driver \
    && rm -rf /var/lib/apt/lists/*

RUN pip install docsend-to-pdf flask gunicorn

ENV CHROME_BIN=/usr/bin/chromium

WORKDIR /app
COPY app.py .

CMD gunicorn --bind 0.0.0.0:$PORT --timeout 300 app:app