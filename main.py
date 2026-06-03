# main.py
import logging
import os
import secrets
from urllib.parse import urlparse

from fastapi import Depends, FastAPI, Header, HTTPException
from pydantic import BaseModel, HttpUrl
from docsend_client import DocSend, DocSendError
import pytesseract

logger = logging.getLogger("docsend")

app = FastAPI()

# Auth: callers must send `X-API-Key: <API_KEY>`. We fail CLOSED — if API_KEY is
# unset or left at a placeholder, every protected request is refused (503) so a
# misconfigured deploy can never be silently wide open.
API_KEY = os.environ.get("API_KEY", "")
_PLACEHOLDER_KEYS = {"", "change-me", "changeme", "placeholder", "your-key-here"}


def require_api_key(x_api_key: str | None = Header(default=None)):
    if API_KEY in _PLACEHOLDER_KEYS:
        raise HTTPException(503, "Server auth not configured")
    # Constant-time compare to avoid leaking the key via response timing.
    if x_api_key is None or not secrets.compare_digest(x_api_key, API_KEY):
        raise HTTPException(401, "Invalid or missing API key")

# Exact hostnames we accept. We match parsed.hostname, not a substring of the
# raw URL, so "https://docsend.com.evil.com/..." or ".../path/docsend.com" can't
# slip through. (Defense in depth: docsend_client also rebuilds the fetch URL as
# https://docsend.com/view/<slug>, ignoring the inbound host entirely.)
ALLOWED_HOSTS = {"docsend.com", "www.docsend.com", "docsend.dropbox.com"}


@app.get("/health")
def health():
    return {"ok": True}

class ScrapeRequest(BaseModel):
    url: HttpUrl
    email: str = "tobasum@g2cventures.com"
    passcode: str | None = None

class ScrapeResponse(BaseModel):
    status: str
    num_pages: int
    extracted_text_markdown: str
    error: str | None = None

@app.post("/scrape", response_model=ScrapeResponse, dependencies=[Depends(require_api_key)])
def scrape(req: ScrapeRequest):
    url = str(req.url)
    parsed = urlparse(url)

    # Reject known-unsupported link shapes early.
    if parsed.scheme not in {"http", "https"}:
        raise HTTPException(400, "URL must be http(s)")
    if (parsed.hostname or "").lower() not in ALLOWED_HOSTS:
        raise HTTPException(400, "Custom subdomain DocSend links not supported in v1")
    if "/s/" in parsed.path or "/spaces/" in parsed.path:
        raise HTTPException(400, "DocSend Spaces / data rooms not supported")

    try:
        ds = DocSend(url)  # accepts the full view URL or a bare doc id
        ds.fetch_meta()
        ds.authorize(req.email, req.passcode)
        ds.fetch_images()

        # DocSend pages are images, so OCR is the only way to get text.
        # We OCR each page image directly with Tesseract (no PDF text layer
        # exists, which is why pymupdf-style extraction returns nothing here).
        page_blocks = []
        for i, img in enumerate(ds.images, start=1):
            text = pytesseract.image_to_string(img).strip()
            page_blocks.append(f"## Page {i}\n\n{text}")
        md = "\n\n---\n\n".join(page_blocks)

        return ScrapeResponse(
            status="ok",
            num_pages=ds.pages,
            extracted_text_markdown=md,
        )
    except DocSendError as e:
        # Auth/gating/invalid-link problems are the caller's fault, not ours.
        # These messages are author-controlled, so they're safe to surface.
        raise HTTPException(422, f"DocSend access failed: {e}")
    except Exception:
        # Don't leak internal exception detail (stack/paths/lib internals) to
        # the caller; log it server-side and return a generic message.
        logger.exception("Scrape failed for url=%s", url)
        raise HTTPException(500, "Scrape failed")