FROM python:3.11-slim

# Tesseract for OCR (DocSend pages are always images).
# pytesseract shells out to the `tesseract` CLI, so the binary is all we need.
RUN apt-get update && apt-get install -y --no-install-recommends \
    tesseract-ocr \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY main.py docsend_client.py ./

# Railway/most PaaS inject the listen port via $PORT; default to 8000 locally.
# Shell form (not exec/JSON) so ${PORT} is expanded at runtime.
CMD uvicorn main:app --host 0.0.0.0 --port ${PORT:-8000}