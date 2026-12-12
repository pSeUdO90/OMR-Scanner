"""PDF output at the OMR sheet's physical print size."""

from __future__ import annotations

from collections.abc import Iterable
from io import BytesIO

import cv2
import numpy as np
from PIL import Image

MM_PER_INCH = 25.4


def sheet_bgr_to_a4_pdf(bgr: np.ndarray, *, dpi: int = 200, width_mm: float = 210, height_mm: float = 297) -> bytes:
    """Wrap one image in a PDF page, defaulting to A4 dimensions."""
    return sheets_bgr_to_pdf([bgr], dpi=dpi, width_mm=width_mm, height_mm=height_mm)


def sheets_bgr_to_pdf(pages: Iterable[np.ndarray], *, dpi: int = 200, width_mm: float = 210, height_mm: float = 297) -> bytes:
    """One sheet per PDF page at the layout's exact physical dimensions."""
    width_px = max(1, round(width_mm / MM_PER_INCH * dpi))
    height_px = max(1, round(height_mm / MM_PER_INCH * dpi))
    encoded = []
    for bgr in pages:
        rgb = cv2.cvtColor(bgr, cv2.COLOR_GRAY2RGB if bgr.ndim == 2 else cv2.COLOR_BGR2RGB)
        image = Image.fromarray(rgb)
        if image.size != (width_px, height_px):
            image = image.resize((width_px, height_px), Image.Resampling.LANCZOS)
        with BytesIO() as jpeg:
            image.save(jpeg, format="JPEG", quality=92, dpi=(dpi, dpi), optimize=True)
            encoded.append(jpeg.getvalue())
    if not encoded:
        raise ValueError("Include at least one sheet in the PDF")
    return _jpeg_pdf_pages(encoded, width_px, height_px, width_mm * 72 / MM_PER_INCH, height_mm * 72 / MM_PER_INCH)


def _pdf_string(header: bytes, objects: list[bytes]) -> bytes:
    out = bytearray(header)
    if not header.endswith(b"\n"):
        out.extend(b"\n")
    offsets = []
    for chunk in objects:
        offsets.append(len(out))
        out.extend(chunk)
        if not chunk.endswith(b"\n"):
            out.extend(b"\n")
    xref_start = len(out)
    count = len(offsets)
    out.extend(f"xref\n0 {count + 1}\n0000000000 65535 f \n".encode())
    for offset in offsets:
        out.extend(f"{offset:010d} 00000 n \n".encode())
    out.extend(
        f"trailer\n<< /Size {count + 1} /Root 1 0 R >>\nstartxref\n{xref_start}\n%%EOF\n".encode()
    )
    return bytes(out)


def _jpeg_pdf_pages(pages: list[bytes], width_px: int, height_px: int, page_width_pt: float, page_height_pt: float) -> bytes:
    contents = f"q {page_width_pt:.4f} 0 0 {page_height_pt:.4f} 0 0 cm /Im1 Do Q\n".encode()
    kids = " ".join(f"{3 + i * 3} 0 R" for i in range(len(pages)))
    objects = [
        b"1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n",
        f"2 0 obj << /Type /Pages /Kids [{kids}] /Count {len(pages)} >> endobj\n".encode(),
    ]
    for index, jpeg in enumerate(pages):
        page_id = 3 + index * 3
        content_id, image_id = page_id + 1, page_id + 2
        objects.extend([
            (
                f"{page_id} 0 obj << /Type /Page /Parent 2 0 R "
                f"/MediaBox [0 0 {page_width_pt:.4f} {page_height_pt:.4f}] "
                f"/Resources << /XObject << /Im1 {image_id} 0 R >> >> /Contents {content_id} 0 R >> endobj\n"
            ).encode(),
            f"{content_id} 0 obj << /Length {len(contents)} >> stream\n".encode() + contents + b"endstream endobj\n",
            (
                f"{image_id} 0 obj << /Type /XObject /Subtype /Image /Width {width_px} "
                f"/Height {height_px} /ColorSpace /DeviceRGB /BitsPerComponent 8 "
                f"/Filter /DCTDecode /Length {len(jpeg)} >> stream\n"
            ).encode() + jpeg + b"\nendstream endobj\n",
        ])
    return _pdf_string(b"%PDF-1.4\n", objects)
