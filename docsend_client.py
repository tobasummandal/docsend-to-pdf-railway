# docsend_client.py
# Vendored, dependency-light replacement for the `docsend` PyPI package.
#
# Why vendored:
#   * docsend==0.2.0 hard-pins `pillow<6.0`, which cannot coexist with the
#     modern pillow that pymupdf/pymupdf4llm require -> install is impossible.
#   * It also drags in requests-html (pyppeteer/chromium/old websockets), none
#     of which we need.
#   * Its DocSend.__init__ builds `self.url` from the raw constructor arg, so
#     passing a full view URL double-prefixes it (.../view/https://.../view/id).
#
# This rewrite uses only `requests` + `lxml` + `PIL`, accepts either a full
# DocSend URL or a bare doc id, and keeps the same public surface
# (fetch_meta / authorize / fetch_images / save_pdf) used by main.py.

from concurrent.futures import ThreadPoolExecutor
from io import BytesIO

import requests
from lxml import html as lxml_html
from PIL import Image

_UA = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36"
)


class DocSendError(RuntimeError):
    """Raised for DocSend-specific failures (auth required, gated, etc.)."""


class DocSend:
    def __init__(self, doc_id_or_url, timeout=30):
        # Accept "https://docsend.com/view/<id>" or a bare "<id>".
        self.doc_id = doc_id_or_url.rstrip("/").rpartition("/")[-1]
        self.url = f"https://docsend.com/view/{self.doc_id}"
        self.timeout = timeout
        self.s = requests.Session()
        self.s.headers.update({"User-Agent": _UA})
        self.auth_token = None
        self.pages = 0
        self.images = []

    def fetch_meta(self):
        r = self.s.get(self.url, timeout=self.timeout)
        if r.status_code == 404:
            raise DocSendError(f"Document not found (404): {self.url}")
        r.raise_for_status()
        doc = lxml_html.fromstring(r.text)

        tokens = doc.xpath('//input[@name="authenticity_token"]/@value')
        self.auth_token = tokens[0] if tokens else None

        thumbs = doc.xpath(
            '//*[contains(@class,"document-thumb-container")]/@data-page-num'
        )
        if not thumbs:
            raise DocSendError(
                "Could not read page count - the link may be invalid, expired, "
                "or a Spaces/data-room link rather than a single document."
            )
        self.pages = int(thumbs[-1])

    def authorize(self, email, passcode=None):
        form = {
            "utf8": "✓",
            "_method": "patch",
            "authenticity_token": self.auth_token,
            "link_auth_form[email]": email,
            "link_auth_form[passcode]": passcode,
            "commit": "Continue",
        }
        f = self.s.post(self.url, data=form, timeout=self.timeout)
        f.raise_for_status()

    def fetch_images(self):
        if self.pages < 1:
            raise DocSendError("No pages to fetch; call fetch_meta() first.")
        # One worker per page (the original behaviour), capped so a huge deck
        # doesn't spawn an unbounded pool.
        workers = min(self.pages, 16)
        with ThreadPoolExecutor(workers) as pool:
            self.images = list(pool.map(self._fetch_image, range(1, self.pages + 1)))

    def _fetch_image(self, page):
        meta = self.s.get(f"{self.url}/page_data/{page}", timeout=self.timeout)
        meta.raise_for_status()
        try:
            image_url = meta.json()["imageUrl"]
        except (ValueError, KeyError) as e:
            raise DocSendError(
                f"Page {page} did not return image data - authorization likely "
                f"failed (wrong/again email or passcode required)."
            ) from e

        data = self.s.get(image_url, timeout=self.timeout)
        data.raise_for_status()
        rgba = Image.open(BytesIO(data.content))
        rgb = Image.new("RGB", rgba.size, (255, 255, 255))
        rgb.paste(rgba)
        return rgb

    def save_pdf(self, name):
        if not self.images:
            raise DocSendError("No images fetched; call fetch_images() first.")
        self.images[0].save(
            name,
            format="PDF",
            append_images=self.images[1:],
            save_all=True,
        )
