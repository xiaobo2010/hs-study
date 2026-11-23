from __future__ import annotations

import base64
import binascii
import html as html_lib
import re
import xml.etree.ElementTree as ET
from html.parser import HTMLParser

ET.register_namespace("", "http://www.w3.org/2000/svg")
ET.register_namespace("xlink", "http://www.w3.org/1999/xlink")

MAX_HTML_CHARS = 8 * 1024 * 1024
MAX_SVG_CHARS = 512 * 1024
MAX_DATA_IMAGE_CHARS = 4 * 1024 * 1024

_ALLOWED_TAGS = frozenset(
    {
        "a",
        "b",
        "blockquote",
        "br",
        "caption",
        "code",
        "col",
        "colgroup",
        "dd",
        "details",
        "div",
        "dl",
        "dt",
        "em",
        "figcaption",
        "figure",
        "h1",
        "h2",
        "h3",
        "h4",
        "h5",
        "h6",
        "hr",
        "i",
        "img",
        "li",
        "mark",
        "ol",
        "p",
        "pre",
        "s",
        "small",
        "span",
        "strong",
        "sub",
        "summary",
        "sup",
        "table",
        "tbody",
        "td",
        "tfoot",
        "th",
        "thead",
        "tr",
        "u",
        "ul",
    }
)
_VOID_TAGS = frozenset(
    {
        "area",
        "base",
        "br",
        "col",
        "embed",
        "hr",
        "img",
        "input",
        "link",
        "meta",
        "param",
        "source",
        "track",
        "wbr",
    }
)
_SUPPRESS_TAGS = frozenset(
    {
        "applet",
        "audio",
        "base",
        "canvas",
        "embed",
        "form",
        "head",
        "iframe",
        "input",
        "link",
        "math",
        "meta",
        "noscript",
        "object",
        "script",
        "source",
        "style",
        "svg",
        "template",
        "title",
        "track",
        "video",
    }
)
_BLOCK_TAGS = frozenset(
    {
        "blockquote",
        "br",
        "dd",
        "div",
        "dl",
        "dt",
        "figcaption",
        "figure",
        "h1",
        "h2",
        "h3",
        "h4",
        "h5",
        "h6",
        "hr",
        "li",
        "ol",
        "p",
        "pre",
        "table",
        "tbody",
        "td",
        "tfoot",
        "th",
        "thead",
        "tr",
        "ul",
    }
)
_CLASS_RE = re.compile(r"^[A-Za-z0-9 _-]{0,120}$")
_DATA_IMAGE_RE = re.compile(
    r"^data:image/(?:png|jpe?g|gif|webp);base64,([A-Za-z0-9+/=\s]+)$", re.IGNORECASE
)
_SVG_TAGS = frozenset(
    {
        "a",
        "circle",
        "clipPath",
        "defs",
        "desc",
        "ellipse",
        "g",
        "image",
        "line",
        "linearGradient",
        "marker",
        "mask",
        "path",
        "pattern",
        "polygon",
        "polyline",
        "radialGradient",
        "rect",
        "stop",
        "svg",
        "text",
        "title",
        "tspan",
        "use",
    }
)
_SVG_URL_ATTRS = frozenset({"clip-path", "fill", "filter", "marker-end", "marker-mid", "marker-start", "mask", "stroke"})
_LOCAL_URL_RE = re.compile(r"^url\(\s*#[-A-Za-z0-9_:.]+\s*\)$")


class SanitizeError(Exception):
    pass


def _safe_attrs(tag: str, attrs: list[tuple[str, str | None]]) -> list[tuple[str, str]]:
    result: list[tuple[str, str]] = []
    for raw_name, raw_value in attrs:
        name = raw_name.lower()
        value = raw_value or ""
        if name in {"title", "class"}:
            if name == "class" and not _CLASS_RE.fullmatch(value):
                continue
            result.append((name, value[:200]))
        elif name in {"colspan", "rowspan"} and tag in {"td", "th"}:
            if value.isdigit() and 1 <= int(value) <= 20:
                result.append((name, value))
        elif name == "start" and tag == "ol":
            if value.isdigit() and 1 <= int(value) <= 100000:
                result.append((name, value))
        elif tag == "img" and name in {"src", "alt", "width", "height"}:
            if name == "src":
                match = _DATA_IMAGE_RE.fullmatch(value)
                if not match or len(value) > MAX_DATA_IMAGE_CHARS:
                    continue
                try:
                    base64.b64decode(match.group(1), validate=True)
                except (ValueError, binascii.Error):
                    continue
            elif name in {"width", "height"}:
                if not value.isdigit() or not 1 <= int(value) <= 4000:
                    continue
            else:
                value = value[:300]
            result.append((name, value))
        elif tag == "a" and name == "href":
            if value.startswith("#") and len(value) <= 300:
                result.append((name, value))
    return result


class _HtmlSanitizer(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self._stack: list[str] = []
        self._suppress: list[str] = []
        self._size = 0

    def _append(self, value: str) -> None:
        self._size += len(value)
        if self._size > MAX_HTML_CHARS:
            raise SanitizeError("html too large")
        self.parts.append(value)

    def _emit_start(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        safe = _safe_attrs(tag, attrs)
        rendered = "".join(
            f' {name}="{html_lib.escape(value, quote=True)}"' for name, value in safe
        )
        self._append(f"<{tag}{rendered}>")

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        tag = tag.lower()
        if tag == "body" and "head" in self._suppress:
            while self._suppress:
                current = self._suppress.pop()
                if current == "head":
                    break
        if tag in _SUPPRESS_TAGS:
            if tag not in _VOID_TAGS:
                self._suppress.append(tag)
            return
        if self._suppress or tag not in _ALLOWED_TAGS:
            return
        if tag == "img":
            safe = _safe_attrs(tag, attrs)
            if not any(name == "src" for name, _ in safe):
                alt = next((value for name, value in safe if name == "alt"), "")
                if alt:
                    self._append(html_lib.escape(alt))
                return
            self._emit_start(tag, attrs)
            return
        self._emit_start(tag, attrs)
        if tag not in _VOID_TAGS:
            self._stack.append(tag)

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        tag = tag.lower()
        if tag in _SUPPRESS_TAGS or tag not in _ALLOWED_TAGS:
            return
        if tag in _VOID_TAGS:
            self.handle_starttag(tag, attrs)
            return
        self.handle_starttag(tag, attrs)
        self.handle_endtag(tag)

    def handle_endtag(self, tag: str) -> None:
        tag = tag.lower()
        if self._suppress:
            if tag in self._suppress:
                while self._suppress:
                    current = self._suppress.pop()
                    if current == tag:
                        break
            return
        if tag in _VOID_TAGS:
            return
        if tag not in self._stack:
            return
        while self._stack:
            current = self._stack.pop()
            self._append(f"</{current}>")
            if current == tag:
                break

    def handle_data(self, data: str) -> None:
        if self._suppress:
            return
        self._append(html_lib.escape(data))

    def close(self) -> None:
        super().close()
        while self._stack:
            self._append(f"</{self._stack.pop()}>")


def sanitize_html(value: str) -> str:
    if not isinstance(value, str):
        raise SanitizeError("html must be text")
    if len(value) > MAX_HTML_CHARS:
        raise SanitizeError("html too large")
    parser = _HtmlSanitizer()
    try:
        parser.feed(value)
        parser.close()
    except SanitizeError:
        raise
    except Exception as exc:
        raise SanitizeError("html could not be sanitized") from exc
    return "".join(parser.parts)


class _TextExtractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self._suppress_stack: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        tag = tag.lower()
        if tag == "body" and "head" in self._suppress_stack:
            while self._suppress_stack:
                if self._suppress_stack.pop() == "head":
                    break
        if tag in _SUPPRESS_TAGS:
            if tag not in _VOID_TAGS:
                self._suppress_stack.append(tag)
            return
        if tag in _BLOCK_TAGS:
            self.parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        tag = tag.lower()
        if tag in _SUPPRESS_TAGS:
            if tag not in _VOID_TAGS and self._suppress_stack:
                while self._suppress_stack:
                    if self._suppress_stack.pop() == tag:
                        break
            return
        if tag in _BLOCK_TAGS:
            self.parts.append("\n")

    def handle_data(self, data: str) -> None:
        if not self._suppress_stack:
            self.parts.append(data)


def html_to_text(value: str) -> str:
    parser = _TextExtractor()
    try:
        parser.feed(value)
        parser.close()
    except Exception:
        pass
    text = "".join(parser.parts)
    lines = [line.strip() for line in text.replace("\r\n", "\n").replace("\r", "\n").split("\n")]
    return "\n".join(line for line in lines if line)


def page_html_from_image(number: int, alt: str, image: bytes) -> str:
    encoded = base64.b64encode(image).decode("ascii")
    return (
        '<figure class="courseware-page">'
        f'<img src="data:image/jpeg;base64,{encoded}" '
        f'alt="{html_lib.escape(alt, quote=True)}" width="1600">'
        "</figure>"
    )


def _local_name(name: str) -> str:
    return name.rsplit("}", 1)[-1]


def _safe_svg_attr(name: str, value: str, tag: str = "") -> bool:
    local = _local_name(name).lower()
    if local.startswith("on"):
        return False
    if local == "style":
        lowered = value.lower()
        return not any(
            marker in lowered
            for marker in ("url(", "javascript:", "expression", "@import", "behavior:")
        )
    if local in {"href", "src"}:
        if value.startswith("#"):
            return True
        if tag != "image" or local != "href":
            return False
        match = _DATA_IMAGE_RE.fullmatch(value)
        if not match or len(value) > MAX_DATA_IMAGE_CHARS:
            return False
        try:
            base64.b64decode(match.group(1), validate=True)
        except (ValueError, binascii.Error):
            return False
        return True
    if local in _SVG_URL_ATTRS:
        lowered = value.strip().lower()
        if lowered == "none":
            return True
        if lowered.startswith("url("):
            return bool(_LOCAL_URL_RE.fullmatch(lowered))
    return True


def _svg_image_href(element: ET.Element) -> str | None:
    for name, value in element.attrib.items():
        if _local_name(name).lower() == "href":
            return value
    return None


def _safe_svg_image(element: ET.Element) -> bool:
    href = _svg_image_href(element)
    return href is not None and _safe_svg_attr("href", href, "image")


def sanitize_svg(value: str) -> str:
    if not isinstance(value, str):
        raise SanitizeError("svg must be text")
    if len(value) > MAX_SVG_CHARS:
        raise SanitizeError("svg too large")
    lowered = value.lower()
    if "<!doctype" in lowered or "<!entity" in lowered or "<script" in lowered:
        raise SanitizeError("svg contains executable markup")
    try:
        root = ET.fromstring(value)
    except ET.ParseError as exc:
        raise SanitizeError("svg is not valid xml") from exc
    if _local_name(root.tag) != "svg":
        raise SanitizeError("svg root element is required")

    node_count = 0

    def clean(element: ET.Element) -> None:
        nonlocal node_count
        node_count += 1
        if node_count > 5000:
            raise SanitizeError("svg is too complex")
        tag = _local_name(element.tag)
        for name in list(element.attrib):
            if not _safe_svg_attr(name, element.attrib[name], tag):
                del element.attrib[name]
        for child in list(element):
            child_tag = _local_name(child.tag)
            if child_tag not in _SVG_TAGS:
                element.remove(child)
                continue
            if child_tag == "image" and not _safe_svg_image(child):
                element.remove(child)
                continue
            clean(child)

    clean(root)
    output = ET.tostring(root, encoding="unicode")
    if len(output) > MAX_SVG_CHARS:
        raise SanitizeError("svg too large")
    return output
