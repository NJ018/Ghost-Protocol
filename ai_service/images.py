"""Turn an upload into the JPEG we send to the model (design section 8.1).

Groq takes images, not PDFs: a PDF becomes a JPEG of its first page. Any image is
scaled so its longest side is at most 2,000 pixels, to keep the request small.
The file type comes from the file's first bytes, never from its name.
"""

import io

import pypdfium2 as pdfium
from PIL import Image, ImageOps

MAX_SIDE = 2000
JPEG_QUALITY = 85
PDF_RENDER_SCALE = 2.5  # about 180 dpi, enough for small print on an invoice

# Refuse images that would take a lot of memory to open (a "decompression bomb").
# 40 megapixels is far more than any phone photo or scan of an A4 page needs.
Image.MAX_IMAGE_PIXELS = 40_000_000


class UnsupportedFile(ValueError):
    """Not a JPG, PNG or PDF we can read."""


def sniff(data: bytes) -> str | None:
    """'jpg', 'png' or 'pdf' from the file's first bytes, or None."""
    if data.startswith(b"\xff\xd8\xff"):
        return "jpg"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if data.startswith(b"%PDF-"):
        return "pdf"
    return None


def _first_pdf_page(data: bytes) -> Image.Image:
    try:
        pdf = pdfium.PdfDocument(data)
    except pdfium.PdfiumError as exc:  # damaged, or needs a password
        raise UnsupportedFile("This PDF can't be opened") from exc
    try:
        if len(pdf) == 0:
            raise UnsupportedFile("This PDF has no pages")
        page = pdf[0]
        width, height = page.get_size()  # in points, 1/72 inch
        scale = min(PDF_RENDER_SCALE, MAX_SIDE / max(width, height))
        return page.render(scale=scale).to_pil()
    finally:
        pdf.close()


def to_model_jpeg(data: bytes) -> bytes:
    """JPEG bytes, longest side at most 2,000 pixels, upright, RGB."""
    kind = sniff(data)
    if kind is None:
        raise UnsupportedFile("Only JPG, PNG or PDF files can be read")
    try:
        if kind == "pdf":
            image = _first_pdf_page(data)
        else:
            image = Image.open(io.BytesIO(data))
            image = ImageOps.exif_transpose(image)  # phone photos store rotation separately
        image = image.convert("RGB")
        image.thumbnail((MAX_SIDE, MAX_SIDE))
    except UnsupportedFile:
        raise
    except (OSError, ValueError, Image.DecompressionBombError) as exc:
        raise UnsupportedFile("This file can't be read as an image") from exc

    out = io.BytesIO()
    image.save(out, format="JPEG", quality=JPEG_QUALITY)
    return out.getvalue()
