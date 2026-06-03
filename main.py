# main.py
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, HttpUrl
from docsend_client import DocSend, DocSendError
import pytesseract

app = FastAPI()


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

@app.post("/scrape", response_model=ScrapeResponse)
def scrape(req: ScrapeRequest):
    url = str(req.url)

    # Reject known-unsupported link shapes early
    if "docsend.com" not in url and "docsend.dropbox.com" not in url:
        raise HTTPException(400, "Custom subdomain DocSend links not supported in v1")
    if "/s/" in url or "/spaces/" in url:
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
        raise HTTPException(422, f"DocSend access failed: {e}")
    except Exception as e:
        raise HTTPException(500, f"Scrape failed: {e}")