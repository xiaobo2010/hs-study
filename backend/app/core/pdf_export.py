from __future__ import annotations

import hashlib
import io
from pathlib import Path

from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

from app.core.config import settings

DEFAULT_CJK_FONT = "/usr/share/fonts/truetype/arphic/uming.ttc"
PAGE_WIDTH = 595
PAGE_HEIGHT = 842
MARGIN = 72
BODY_SIZE = 12
BODY_LEADING = 18
TITLE_SIZE = 16
TITLE_LEADING = 24
FOOTER_SIZE = 9


class PdfFontUnavailable(Exception):
    pass


def _font_name(path: str) -> str:
    digest = hashlib.sha1(str(Path(path)).encode("utf-8")).hexdigest()[:10]
    return f"HsCjk{digest}"


def _resolve_font(path: str) -> str:
    if not path or not Path(path).is_file():
        raise PdfFontUnavailable(f"pdf_font_unavailable: {path or 'unset'}")
    name = _font_name(path)
    if name in pdfmetrics.getRegisteredFontNames():
        return name
    try:
        pdfmetrics.registerFont(TTFont(name, path, subfontIndex=0))
    except Exception as exc:
        raise PdfFontUnavailable(f"pdf_font_unavailable: {path}") from exc
    return name


def build_work_pdf(title: str, versions: list[tuple[int, str | None]]) -> bytes:
    font = _resolve_font(settings.pdf_cjk_font_path)
    buffer = io.BytesIO()
    pdf = canvas.Canvas(buffer, pagesize=(PAGE_WIDTH, PAGE_HEIGHT))
    pdf.setTitle(title)
    y = PAGE_HEIGHT - MARGIN

    def write_footer() -> None:
        pdf.setFont(font, FOOTER_SIZE)
        pdf.drawCentredString(PAGE_WIDTH / 2, MARGIN / 2, f"第 {pdf.getPageNumber()} 页")

    def new_page() -> None:
        nonlocal y
        write_footer()
        pdf.showPage()
        y = PAGE_HEIGHT - MARGIN

    def advance(leading: int, size: int, text: str) -> None:
        nonlocal y
        if y - leading < MARGIN:
            new_page()
        y -= leading
        if text:
            pdf.setFont(font, size)
            pdf.drawString(MARGIN, y, text)

    for line in title.splitlines() or [""]:
        advance(TITLE_LEADING, TITLE_SIZE, line)

    for version_no, text in versions:
        advance(BODY_LEADING, BODY_SIZE, "")
        advance(BODY_LEADING, BODY_SIZE, f"第 {version_no} 版")
        advance(BODY_LEADING, BODY_SIZE, "")
        for line in (text or "").splitlines() or [""]:
            advance(BODY_LEADING, BODY_SIZE, line)

    write_footer()
    pdf.save()
    return buffer.getvalue()
