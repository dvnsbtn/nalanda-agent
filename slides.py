"""Turns a downloaded slide file into a PDF that can be sent to the model."""
import shutil
import subprocess
from pathlib import Path

import pymupdf

# The API accepts PDFs up to 32 MB per request; leave some room for the prompt.
MAX_PDF_BYTES = 25 * 1024 * 1024


def to_pdf(path: Path) -> Path:
    if path.suffix.lower() == ".pdf":
        return path

    soffice = shutil.which("soffice") or shutil.which("libreoffice")
    if not soffice:
        raise RuntimeError("PowerPoint files need LibreOffice: sudo apt install libreoffice-impress")

    subprocess.run(
        [soffice, "--headless", "--convert-to", "pdf", "--outdir", str(path.parent), str(path)],
        check=True, capture_output=True, timeout=300,
    )
    pdf = path.with_suffix(".pdf")
    if not pdf.exists():
        raise RuntimeError(f"LibreOffice could not convert {path.name}")
    return pdf


def shrink(pdf: Path, dpi: int = 110) -> Path:
    """Re-render every page as a JPEG. Loses selectable text but keeps big decks under the limit."""
    out = pdf.with_name(pdf.stem + ".small.pdf")
    src = pymupdf.open(pdf)
    dst = pymupdf.open()
    for page in src:
        pix = page.get_pixmap(dpi=dpi)
        new_page = dst.new_page(width=page.rect.width, height=page.rect.height)
        new_page.insert_image(new_page.rect, stream=pix.tobytes("jpeg", jpg_quality=70))
    dst.save(out, deflate=True)
    return out


def prepare(path: Path) -> tuple[Path, int]:
    """Returns a PDF ready for the model and its page count."""
    pdf = to_pdf(path)
    if pdf.stat().st_size > MAX_PDF_BYTES:
        pdf = shrink(pdf)
    if pdf.stat().st_size > MAX_PDF_BYTES:
        pdf = shrink(pdf, dpi=72)
    if pdf.stat().st_size > MAX_PDF_BYTES:
        raise RuntimeError(f"{path.name} is still too large after compression")
    with pymupdf.open(pdf) as doc:
        pages = doc.page_count
    return pdf, pages
