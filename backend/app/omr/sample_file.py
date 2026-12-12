from __future__ import annotations

from io import BytesIO
from pathlib import Path

from PIL import Image


def pdf_page_images(data: bytes, *, dpi: int = 200):
    """Yield one detached PNG per page and close PDF resources reliably."""
    import pypdfium2 as pdfium
    pdf=pdfium.PdfDocument(data)
    try:
        if len(pdf)<1:raise ValueError("PDF has no pages")
        for index in range(len(pdf)):
            page=pdf[index]
            try:
                bitmap=page.render(scale=dpi/72)
                try:
                    output=BytesIO()
                    bitmap.to_pil().convert("RGB").save(output,format="PNG")
                    png=output.getvalue()
                finally:bitmap.close()
            finally:page.close()
            yield png
    finally:pdf.close()


def sample_to_image_bytes(filename: str, data: bytes) -> tuple[bytes, str]:
    suffix = Path(filename or "").suffix.lower()
    if suffix in {".jpg", ".jpeg", ".png", ".webp", ".tif", ".tiff", ".bmp"}:
        Image.open(BytesIO(data)).verify()
        return data, suffix or ".png"
    if suffix == ".pdf":
        pages=pdf_page_images(data,dpi=144)
        try:return next(pages),".png"
        finally:pages.close()
    raise ValueError("Upload a PDF or JPG/PNG sample of the OMR sheet")
