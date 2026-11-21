from __future__ import annotations

import pytest

from app.core import pdf_export
from app.core.pdf_export import PdfFontUnavailable, build_work_pdf


def _page_count(data: bytes) -> int:
    return data.count(b"/Type /Page") - data.count(b"/Type /Pages")


def test_build_basic_pdf() -> None:
    data = build_work_pdf(
        "我的习作",
        [
            (
                1,
                "第一段中文内容，拾级而上。\n"
                "Second line in English 12345.\n"
                "\n"
                "第三段混排：文言文曰「学而时习之」，符号（）、——、……正常。",
            )
        ],
    )
    assert data.startswith(b"%PDF-")
    assert b"/Font" in data
    assert b"UMing" in data
    assert len(data) > 1000


def test_build_paginates_long_text() -> None:
    text = "\n".join(f"第 {index} 行：长风破浪会有时，直挂云帆济沧海。" for index in range(1, 121))
    data = build_work_pdf("长文", [(1, text)])
    assert data.count(b"/Type /Page") >= 3
    assert _page_count(data) >= 2


def test_build_empty_versions_is_single_page() -> None:
    data = build_work_pdf("空作品", [])
    assert data.startswith(b"%PDF-")
    assert _page_count(data) == 1


def test_build_empty_text_version() -> None:
    data = build_work_pdf("空正文", [(1, None), (2, "")])
    assert data.startswith(b"%PDF-")
    assert _page_count(data) >= 1


def test_font_missing_raises(monkeypatch: pytest.MonkeyPatch, tmp_path) -> None:
    missing = tmp_path / "missing.ttc"
    monkeypatch.setattr(pdf_export.settings, "pdf_cjk_font_path", str(missing))
    with pytest.raises(PdfFontUnavailable):
        build_work_pdf("标题", [(1, "正文")])


def test_repeated_build_reuses_registered_font() -> None:
    first = build_work_pdf("重复一", [(1, "正文一")])
    second = build_work_pdf("重复二", [(1, "正文二")])
    assert first.startswith(b"%PDF-")
    assert second.startswith(b"%PDF-")
