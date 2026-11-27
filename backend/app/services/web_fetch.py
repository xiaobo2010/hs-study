from __future__ import annotations

import asyncio
import hashlib
import ipaddress
import json
import re
import socket
import tempfile
import time
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from html.parser import HTMLParser
from pathlib import Path
from typing import Awaitable, Callable
from urllib.parse import urljoin, urlsplit

import httpx

from app.services import courseware
from app.services.web_search import WebSearchError, check_search_rate, validate_public_url

MAX_BYTES = 8 * 1024 * 1024
MAX_REDIRECTS = 3
FETCH_BUDGET_S = 12.0
CONNECT_TIMEOUT_S = 4.0
FETCH_CONCURRENCY = 4
MAX_LINKS = 30
MAX_TEXT_CHARS = 80_000
MAX_PDF_TEXT = 80_000
MAX_PDF_PAGES = 40
PDF_BUDGET_S = 12.0
MAX_PDF_OUTPUT_BYTES = 2 * 1024 * 1024
_TITLE_MAX = 200
_FILENAME_MAX = 80
_TRUNCATION_MARKER = "\n\n[truncated]"
_ACCEPT = "text/html,application/xhtml+xml,text/plain,text/markdown,application/json,application/pdf,image/png,image/jpeg,image/webp;q=0.8"
_USER_AGENT = "Mozilla/5.0 (compatible; hs-study-fetch/0.2; +https://hs-study.local)"
_PAGES_RE = re.compile(r"^Pages:\s+(\d+)\s*$", re.MULTILINE)
_ALLOWED = frozenset(
    {
        "text/html",
        "text/plain",
        "text/markdown",
        "application/json",
        "text/x-latex",
        "application/pdf",
        "image/png",
        "image/jpeg",
        "image/webp",
    }
)
ALLOWED_MIMES = _ALLOWED
_MIME_ALIASES = {
    "text/x-markdown": "text/markdown",
    "application/x-markdown": "text/markdown",
    "application/x-tex": "text/x-latex",
    "application/x-latex": "text/x-latex",
    "text/x-tex": "text/x-latex",
    "text/latex": "text/x-latex",
    "image/jpg": "image/jpeg",
    "image/pjpeg": "image/jpeg",
    "text/json": "application/json",
}
_EXTENSIONS = {
    "text/html": ".html",
    "text/plain": ".txt",
    "text/markdown": ".md",
    "application/json": ".json",
    "text/x-latex": ".tex",
    "application/pdf": ".pdf",
    "image/png": ".png",
    "image/jpeg": ".jpg",
    "image/webp": ".webp",
}
_TEXT_SUFFIXES = {
    ".html": "text/html",
    ".htm": "text/html",
    ".txt": "text/plain",
    ".md": "text/markdown",
    ".markdown": "text/markdown",
    ".json": "application/json",
    ".tex": "text/x-latex",
    ".latex": "text/x-latex",
}
_SKIP_TAGS = frozenset({"script", "style", "noscript", "iframe", "template", "svg"})
_BLOCK_TAGS = frozenset(
    {
        "p", "div", "li", "tr", "td", "th", "h1", "h2", "h3", "h4", "h5", "h6",
        "section", "article", "header", "footer", "br", "blockquote", "pre",
        "table", "ul", "ol", "dd", "dt", "main", "aside", "figure", "figcaption",
    }
)
_LINK_TAGS = frozenset({"a", "area", "img", "source"})
_SAFE_NAME = re.compile(r"[^0-9A-Za-z\u4e00-\u9fff._-]+")

_MESSAGES = {
    "WEB_FETCH_BAD_URL": "invalid url",
    "WEB_FETCH_BLOCKED": "address is not public",
    "WEB_FETCH_DNS_FAILED": "host could not be resolved",
    "WEB_FETCH_UNSUPPORTED_TYPE": "unsupported content type",
    "WEB_FETCH_MIME_MISMATCH": "content does not match its type",
    "WEB_FETCH_ENCODING": "unsupported content encoding",
    "WEB_FETCH_TOO_LARGE": "content is too large",
    "WEB_FETCH_TIMEOUT": "fetch timed out",
    "WEB_FETCH_UNREACHABLE": "fetch failed",
    "WEB_FETCH_HTTP_ERROR": "upstream rejected the request",
    "WEB_FETCH_REDIRECT": "redirect is not allowed",
    "WEB_FETCH_EMPTY": "empty response",
    "WEB_FETCH_RATE_LIMITED": "rate limited",
    "WEB_FETCH_TOO_MANY_REDIRECTS": "too many redirects",
    "WEB_CAPTURE_NOT_FOUND": "capture not found",
    "WEB_CAPTURE_EMPTY": "empty upload",
    "WEB_CAPTURE_UNSUPPORTED": "unsupported upload type",
    "WEB_CAPTURE_TOO_LARGE": "upload is too large",
    "WEB_CAPTURE_QUOTA": "storage quota exceeded",
    "WEB_CAPTURE_CORRUPT": "capture data is corrupt",
}


class WebFetchError(Exception):
    def __init__(self, code: str, status_code: int = 422, message: str | None = None):
        message = message or _MESSAGES.get(code, "fetch failed")
        super().__init__(message)
        self.code = code
        self.status_code = status_code
        self.message = message[:40]


@dataclass
class FetchedDocument:
    requested_url: str | None
    url: str | None
    title: str
    mime: str
    content: bytes
    text: str
    links: list[dict]
    sha256: str
    fetched_at: str
    truncated: bool
    extraction_status: str
    warnings: list[str]
    filename: str


Resolver = Callable[[str, int], Awaitable[list[str]]]

_resolver: Resolver | None = None
_transport: httpx.AsyncBaseTransport | None = None
_gate_state: tuple[asyncio.AbstractEventLoop, asyncio.Semaphore] | None = None


def set_resolver(resolver: Resolver | None) -> None:
    global _resolver
    _resolver = resolver


def reset_resolver() -> None:
    set_resolver(None)


def set_http_transport(transport: httpx.AsyncBaseTransport | None) -> None:
    global _transport
    _transport = transport


def reset_http_transport() -> None:
    set_http_transport(None)


def _gate() -> asyncio.Semaphore:
    global _gate_state
    loop = asyncio.get_running_loop()
    if _gate_state is None or _gate_state[0] is not loop:
        _gate_state = (loop, asyncio.Semaphore(FETCH_CONCURRENCY))
    return _gate_state[1]


async def _default_resolver(host: str, port: int) -> list[str]:
    loop = asyncio.get_running_loop()
    try:
        records = await loop.getaddrinfo(
            host, port, family=socket.AF_UNSPEC, type=socket.SOCK_STREAM
        )
    except (socket.gaierror, UnicodeError, OSError):
        return []
    addresses: list[str] = []
    for family, _, _, _, sockaddr in records:
        if family == socket.AF_INET and sockaddr:
            value = sockaddr[0]
        elif family == socket.AF_INET6 and sockaddr:
            value = sockaddr[0].split("%", 1)[0]
        else:
            continue
        if value not in addresses:
            addresses.append(value)
    return addresses


async def _resolve(host: str, port: int) -> list[str]:
    resolver = _resolver or _default_resolver
    try:
        values = await resolver(host, port)
    except Exception:
        return []
    if not isinstance(values, (list, tuple)):
        return []
    return [value for value in values if isinstance(value, str)]


def _ip_allowed(ip: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    return bool(
        ip.is_global
        and not ip.is_private
        and not ip.is_loopback
        and not ip.is_link_local
        and not ip.is_multicast
        and not ip.is_reserved
        and not ip.is_unspecified
    )


def _validate_address(value: str) -> ipaddress.IPv4Address | ipaddress.IPv6Address:
    if not value or "%" in value or not re.fullmatch(r"[0-9A-Fa-f:.]+", value):
        raise WebFetchError("WEB_FETCH_BLOCKED", 422)
    try:
        ip = ipaddress.ip_address(value)
    except ValueError:
        raise WebFetchError("WEB_FETCH_BLOCKED", 422) from None
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        mapped = ip.ipv4_mapped
        if not _ip_allowed(mapped):
            raise WebFetchError("WEB_FETCH_BLOCKED", 422)
        return ip
    if not _ip_allowed(ip):
        raise WebFetchError("WEB_FETCH_BLOCKED", 422)
    return ip


async def _resolve_public(host: str, port: int, deadline: float) -> ipaddress.IPv4Address | ipaddress.IPv6Address:
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise WebFetchError("WEB_FETCH_TIMEOUT", 504)
    try:
        async with asyncio.timeout(remaining):
            values = await _resolve(host, port)
    except TimeoutError:
        raise WebFetchError("WEB_FETCH_TIMEOUT", 504) from None
    if not values:
        raise WebFetchError("WEB_FETCH_DNS_FAILED", 502)
    return _validate_all(values)


def _validate_all(values: list[str]) -> ipaddress.IPv4Address | ipaddress.IPv6Address:
    first = None
    for value in values:
        ip = _validate_address(value)
        if first is None:
            first = ip
    if first is None:
        raise WebFetchError("WEB_FETCH_DNS_FAILED", 502)
    return first


def _validate(url: str) -> str:
    try:
        return validate_public_url(url)
    except WebSearchError:
        raise WebFetchError("WEB_FETCH_BAD_URL", 422) from None


def _pinned_url(parts, ip) -> str:
    scheme = parts.scheme.lower()
    host_literal = f"[{ip}]" if ip.version == 6 else str(ip)
    default_port = 443 if scheme == "https" else 80
    port = parts.port or default_port
    path = parts.path or "/"
    query = f"?{parts.query}" if parts.query else ""
    return f"{scheme}://{host_literal}:{port}{path}{query}"


def _host_header(parts) -> str:
    host = (parts.hostname or "").lower()
    scheme = parts.scheme.lower()
    default_port = 443 if scheme == "https" else 80
    port = parts.port or default_port
    if port != default_port:
        return f"{host}:{port}"
    return host


def _timeout(remaining: float) -> httpx.Timeout:
    budget = max(0.05, remaining)
    return httpx.Timeout(budget, connect=min(CONNECT_TIMEOUT_S, budget))


def _read_content_length(response: httpx.Response) -> int | None:
    raw = response.headers.get("content-length")
    if not raw:
        return None
    try:
        value = int(raw.strip())
    except ValueError:
        return None
    return value if value >= 0 else None


def _check_redirect(current: str, location: str) -> str:
    try:
        target = urljoin(current, location.strip())
    except ValueError:
        raise WebFetchError("WEB_FETCH_REDIRECT", 422) from None
    target = _validate(target)
    if urlsplit(current).scheme.lower() == "https" and urlsplit(target).scheme.lower() == "http":
        raise WebFetchError("WEB_FETCH_REDIRECT", 422)
    return target


async def _fetch_bounded(url: str, *, max_bytes: int, budget: float) -> tuple[bytes, str, str]:
    deadline = time.monotonic() + budget
    current = _validate(url)
    redirects = 0
    visited = {current}
    while True:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise WebFetchError("WEB_FETCH_TIMEOUT", 504)
        parts = urlsplit(current)
        host = (parts.hostname or "").lower()
        scheme = parts.scheme.lower()
        port = parts.port or (443 if scheme == "https" else 80)
        ip = await _resolve_public(host, port, deadline)
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise WebFetchError("WEB_FETCH_TIMEOUT", 504)
        pinned = _pinned_url(parts, ip)
        headers = {
            "Host": _host_header(parts),
            "Accept": _ACCEPT,
            "Accept-Encoding": "identity",
            "User-Agent": _USER_AGENT,
            "Connection": "close",
        }
        extensions = {"sni_hostname": host} if scheme == "https" else {}
        try:
            async with httpx.AsyncClient(
                transport=_transport,
                timeout=_timeout(remaining),
                follow_redirects=False,
                trust_env=False,
                verify=True,
            ) as client:
                request = client.build_request(
                    "GET", pinned, headers=headers, extensions=extensions
                )
                response = await client.send(request, stream=True)
                try:
                    status = response.status_code
                    if status in (301, 302, 303, 307, 308):
                        redirects += 1
                        if redirects > MAX_REDIRECTS:
                            raise WebFetchError("WEB_FETCH_TOO_MANY_REDIRECTS", 422)
                        location = response.headers.get("location")
                        if not location:
                            raise WebFetchError("WEB_FETCH_REDIRECT", 422)
                        target = _check_redirect(current, location)
                        if target in visited:
                            raise WebFetchError("WEB_FETCH_TOO_MANY_REDIRECTS", 422)
                        visited.add(target)
                        current = target
                        continue
                    if status != 200:
                        raise WebFetchError("WEB_FETCH_HTTP_ERROR", 502)
                    encoding = (response.headers.get("content-encoding") or "").strip().lower()
                    if encoding and encoding != "identity":
                        raise WebFetchError("WEB_FETCH_ENCODING", 422)
                    content_length = _read_content_length(response)
                    if content_length is not None and content_length > max_bytes:
                        raise WebFetchError("WEB_FETCH_TOO_LARGE", 413)
                    content_type = response.headers.get("content-type", "")
                    chunks: list[bytes] = []
                    total = 0
                    async for chunk in response.aiter_bytes():
                        total += len(chunk)
                        if total > max_bytes:
                            raise WebFetchError("WEB_FETCH_TOO_LARGE", 413)
                        if time.monotonic() > deadline:
                            raise WebFetchError("WEB_FETCH_TIMEOUT", 504)
                        chunks.append(chunk)
                    body = b"".join(chunks)
                    if not body:
                        raise WebFetchError("WEB_FETCH_EMPTY", 502)
                    return body, content_type, current
                finally:
                    await response.aclose()
        except WebFetchError:
            raise
        except (TimeoutError, httpx.TimeoutException):
            raise WebFetchError("WEB_FETCH_TIMEOUT", 504) from None
        except httpx.HTTPError:
            raise WebFetchError("WEB_FETCH_UNREACHABLE", 502) from None


def _canonical_mime(raw: str | None) -> str | None:
    if not raw:
        return None
    value = raw.split(";", 1)[0].strip().lower()
    value = _MIME_ALIASES.get(value, value)
    return value if value in _ALLOWED else None


def _magic_mime(content: bytes) -> str | None:
    if content.startswith(b"%PDF-"):
        return "application/pdf"
    if content.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if content.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if len(content) >= 12 and content[:4] == b"RIFF" and content[8:12] == b"WEBP":
        return "image/webp"
    return None


def _decode_text(content: bytes) -> str | None:
    for encoding in ("utf-8-sig", "gb18030"):
        try:
            return content.decode(encoding)
        except UnicodeDecodeError:
            continue
    return None


def _printable(text: str) -> bool:
    if not text:
        return False
    sample = text[:4096]
    if "\x00" in sample:
        return False
    printable = sum(1 for char in sample if char.isprintable() or char in "\n\r\t")
    return printable / len(sample) >= 0.95


def _looks_html(content: bytes) -> bool:
    head = content[:2048].lstrip().lower()
    return head.startswith(b"<!doctype html") or head.startswith(b"<html") or (
        b"<html" in head and (b"<head" in head or b"<body" in head)
    )


def _looks_json(content: bytes) -> bool:
    decoded = _decode_text(content)
    if decoded is None:
        return False
    stripped = decoded.lstrip()
    if not stripped or stripped[0] not in "{[":
        return False
    try:
        json.loads(stripped)
    except (ValueError, RecursionError):
        return False
    return True


def _sniff_mime(content: bytes) -> str | None:
    magic = _magic_mime(content)
    if magic is not None:
        return magic
    sample = content[:2048].lower()
    if b"<svg" in sample:
        return "image/svg+xml"
    if _looks_html(content):
        return "text/html"
    if _looks_json(content):
        return "application/json"
    decoded = _decode_text(content)
    if decoded is not None and _printable(decoded):
        return "text/plain"
    return None


def _resolve_mime(content: bytes, provided: str | None) -> str:
    magic = _magic_mime(content)
    hinted = _canonical_mime(provided)
    if magic is not None:
        if hinted in {"application/pdf", "image/png", "image/jpeg", "image/webp"} and hinted != magic:
            raise WebFetchError("WEB_FETCH_MIME_MISMATCH", 422)
        return magic
    if hinted in {"application/pdf", "image/png", "image/jpeg", "image/webp"}:
        raise WebFetchError("WEB_FETCH_MIME_MISMATCH", 422)
    if hinted is not None:
        return hinted
    sniffed = _sniff_mime(content)
    if sniffed is None or sniffed == "image/svg+xml":
        raise WebFetchError("WEB_FETCH_UNSUPPORTED_TYPE", 422)
    return sniffed


def resolve_upload_mime(content: bytes, mime: str | None, filename: str | None = None) -> str:
    if not content:
        raise WebFetchError("WEB_FETCH_EMPTY", 422)
    declared_raw = (mime or "").split(";", 1)[0].strip().lower()
    if declared_raw == "image/svg+xml":
        raise WebFetchError("WEB_FETCH_UNSUPPORTED_TYPE", 422)
    magic = _magic_mime(content)
    if magic is not None:
        return magic
    if _canonical_mime(mime) is not None:
        return _canonical_mime(mime)
    decoded = _decode_text(content)
    printable = decoded is not None and _printable(decoded)
    suffix = Path(filename or "").suffix.lower()
    if printable and suffix in _TEXT_SUFFIXES:
        return _TEXT_SUFFIXES[suffix]
    sniffed = _sniff_mime(content)
    if sniffed is None or sniffed == "image/svg+xml":
        raise WebFetchError("WEB_FETCH_UNSUPPORTED_TYPE", 422)
    return sniffed


class _Extractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self._skip = 0
        self._in_title = False
        self._title: list[str] = []
        self._parts: list[str] = []
        self._links: list[dict] = []
        self._open_link: dict | None = None

    def handle_starttag(self, tag: str, attrs) -> None:
        name = tag.lower()
        if self._skip:
            if name in _SKIP_TAGS:
                self._skip += 1
            return
        attributes = {key.lower(): value for key, value in attrs if value is not None}
        if name in _SKIP_TAGS:
            self._skip += 1
            return
        if name == "title":
            self._in_title = True
        if name in _BLOCK_TAGS:
            self._parts.append("\n")
        if name in _LINK_TAGS and len(self._links) < MAX_LINKS:
            raw = attributes.get("href") or attributes.get("src")
            if raw:
                entry = {
                    "url": raw.strip(),
                    "title": (attributes.get("title") or attributes.get("alt") or "").strip()[:200],
                }
                self._links.append(entry)
                if name == "a":
                    self._open_link = entry

    def handle_endtag(self, tag: str) -> None:
        name = tag.lower()
        if name in _SKIP_TAGS:
            if self._skip:
                self._skip -= 1
            return
        if self._skip:
            return
        if name == "title":
            self._in_title = False
        if name in _BLOCK_TAGS:
            self._parts.append("\n")
        if name == "a":
            self._open_link = None

    def handle_data(self, data: str) -> None:
        if self._skip:
            return
        if self._in_title:
            self._title.append(data)
            return
        self._parts.append(data)
        if self._open_link is not None and not self._open_link["title"]:
            collected = f"{self._open_link['title']}{data}".strip()
            if collected:
                self._open_link["title"] = collected[:200]

    @property
    def title(self) -> str:
        return _clean_title(" ".join(self._title))

    @property
    def text(self) -> str:
        return _normalize_text("".join(self._parts))

    @property
    def links(self) -> list[dict]:
        return self._links


def _normalize_text(raw: str) -> str:
    value = raw.replace("\x00", "").replace("\r\n", "\n").replace("\r", "\n")
    lines = [" ".join(line.split()) for line in value.split("\n")]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()


def _clean_title(raw: str) -> str:
    value = " ".join((raw or "").replace("\x00", " ").split())
    return value[:_TITLE_MAX]


def _clip(value: str, limit: int) -> tuple[str, bool]:
    if len(value) <= limit:
        return value, False
    keep = max(0, limit - len(_TRUNCATION_MARKER))
    return value[:keep] + _TRUNCATION_MARKER, True


def _links_from_html(extractor: _Extractor, base_url: str | None) -> list[dict]:
    links: list[dict] = []
    seen: set[str] = set()
    for entry in extractor.links:
        raw = entry["url"]
        try:
            candidate = urljoin(base_url, raw) if base_url else raw
            candidate = validate_public_url(candidate)
        except (WebSearchError, ValueError):
            continue
        if candidate in seen:
            continue
        seen.add(candidate)
        links.append({"url": candidate, "title": _clean_title(entry["title"])})
        if len(links) >= MAX_LINKS:
            break
    return links


def _safe_filename(title: str, mime: str, url: str | None) -> str:
    candidate = ""
    if url:
        try:
            name = Path(urlsplit(url).path).name
        except ValueError:
            name = ""
        candidate = name
    if not candidate:
        candidate = title
    stem = _SAFE_NAME.sub("-", candidate).strip(".-_ ")
    for known in _EXTENSIONS.values():
        if stem.lower().endswith(known):
            stem = stem[: -len(known)]
            break
    stem = stem.strip(".-_ ")[:_FILENAME_MAX] or "capture"
    return f"{stem}{_EXTENSIONS.get(mime, '.bin')}"


def _html_document(content: bytes, url: str | None) -> tuple[str, str, list[dict], bool]:
    decoded = _decode_text(content)
    if decoded is None:
        raise WebFetchError("WEB_FETCH_UNSUPPORTED_TYPE", 422)
    extractor = _Extractor()
    try:
        extractor.feed(decoded)
        extractor.close()
    except Exception:
        raise WebFetchError("WEB_FETCH_UNSUPPORTED_TYPE", 422) from None
    text, truncated = _clip(extractor.text, MAX_TEXT_CHARS)
    return extractor.title, text, _links_from_html(extractor, url), truncated


def _plain_document(content: bytes, mime: str, url: str | None) -> tuple[str, str, list[dict], bool]:
    decoded = _decode_text(content)
    if decoded is None:
        raise WebFetchError("WEB_FETCH_UNSUPPORTED_TYPE", 422)
    if mime == "application/json":
        stripped = decoded.lstrip()
        if stripped and stripped[0] in "{[":
            try:
                decoded = json.dumps(json.loads(stripped), ensure_ascii=False, indent=2)
            except (ValueError, RecursionError):
                pass
    value = decoded.replace("\x00", "").replace("\r\n", "\n").replace("\r", "\n")
    text, truncated = _clip(value.strip(), MAX_TEXT_CHARS)
    title = ""
    for line in text.splitlines():
        cleaned = " ".join(line.lstrip("#").split())
        if cleaned:
            title = cleaned
            break
    return title, text, [], truncated


def _pdf_warning(exc: courseware.CoursewareError) -> str:
    return {
        "courseware_converter_unavailable": "pdf_converter_unavailable",
        "courseware_sandbox_unavailable": "pdf_sandbox_unavailable",
        "courseware_timeout": "pdf_timeout",
    }.get(exc.code, "pdf_extract_failed")


def _extract_pdf(content: bytes, budget: float | None = None) -> tuple[str, str, str, list[str], bool]:
    try:
        pdfinfo = courseware._required_tool("pdfinfo")
        pdftotext = courseware._required_tool("pdftotext")
    except courseware.CoursewareError:
        return "", "unavailable", "", ["pdf_converter_unavailable"], False
    if not courseware.sandbox_available():
        return "", "unavailable", "", ["pdf_sandbox_unavailable"], False
    allowance = PDF_BUDGET_S if budget is None else max(0.1, min(PDF_BUDGET_S, budget))
    deadline = time.monotonic() + allowance
    temp_base = Path("/tmp/opencode")
    try:
        temp_base.mkdir(parents=True, exist_ok=True)
    except OSError:
        temp_base = Path(tempfile.gettempdir())
    try:
        root = Path(tempfile.mkdtemp(prefix="hs-webfetch-", dir=temp_base))
    except OSError:
        return "", "unavailable", "", ["pdf_extract_failed"], False
    try:
        (root / "home").mkdir()
        (root / "tmp").mkdir()
        source = root / "source.pdf"
        source.write_bytes(content)
        info = courseware._run([pdfinfo, str(source)], deadline, root)
        if info.returncode != 0:
            return "", "unavailable", "", ["pdf_inspect_failed"], False
        match = _PAGES_RE.search(info.stdout.decode("utf-8", "replace"))
        if match is None:
            return "", "unavailable", "", ["pdf_inspect_failed"], False
        page_count = int(match.group(1))
        if page_count <= 0:
            return "", "unavailable", "", ["pdf_inspect_failed"], False
        pages = min(page_count, MAX_PDF_PAGES)
        output = root / "out.txt"
        result = courseware._run(
            [
                pdftotext,
                "-f",
                "1",
                "-l",
                str(pages),
                "-layout",
                "-enc",
                "UTF-8",
                str(source),
                str(output),
            ],
            deadline,
            root,
        )
        if result.returncode != 0 or not output.is_file():
            return "", "unavailable", "", ["pdf_extract_failed"], False
        try:
            output_size = output.stat().st_size
            with output.open("rb") as handle:
                raw = handle.read(MAX_PDF_OUTPUT_BYTES)
        except OSError:
            return "", "unavailable", "", ["pdf_extract_failed"], False
        text = raw.decode("utf-8", "replace").replace("\x00", "").replace("\f", "").strip()
        warnings: list[str] = []
        if page_count > MAX_PDF_PAGES:
            warnings.append("pdf_page_limit")
        text, clipped = _clip(text, MAX_PDF_TEXT)
        over_output = output_size > MAX_PDF_OUTPUT_BYTES
        truncated = clipped or page_count > MAX_PDF_PAGES or over_output
        if clipped:
            warnings.append("pdf_text_truncated")
        if over_output:
            warnings.append("pdf_output_limit")
        if not text:
            return "", "needs_ocr", "", ["pdf_no_text_layer"], truncated
        title = ""
        for line in text.splitlines():
            cleaned = " ".join(line.split())
            if cleaned:
                title = cleaned
                break
        return title, "ready", text, warnings, truncated
    except courseware.CoursewareError as exc:
        return "", "unavailable", "", [_pdf_warning(exc)], False
    except OSError:
        return "", "unavailable", "", ["pdf_extract_failed"], False
    finally:
        import shutil

        shutil.rmtree(root, ignore_errors=True)


def _analyze(
    content: bytes,
    mime: str,
    filename: str | None,
    url: str | None,
    budget: float | None = None,
) -> tuple[str, str, list[dict], str, list[str], bool, str]:
    if mime == "text/html":
        title, text, links, truncated = _html_document(content, url)
        warnings = ["text_truncated"] if truncated else []
        status = "ready" if text else "unavailable"
        if not text:
            warnings.append("no_text_content")
        return title, text, links, status, warnings, truncated, "ready"
    if mime in {"text/plain", "text/markdown", "application/json", "text/x-latex"}:
        title, text, links, truncated = _plain_document(content, mime, url)
        warnings = ["text_truncated"] if truncated else []
        status = "ready" if text else "unavailable"
        if not text:
            warnings.append("no_text_content")
        return title, text, links, status, warnings, truncated, "ready"
    if mime == "application/pdf":
        title, status, text, warnings, truncated = _extract_pdf(content, budget)
        return title, text, [], status, warnings, truncated, "ready"
    if mime in {"image/png", "image/jpeg", "image/webp"}:
        return "", "", [], "needs_ocr", ["image_ocr_required"], False, "ready"
    raise WebFetchError("WEB_FETCH_UNSUPPORTED_TYPE", 422)


def extract_document(
    content: bytes,
    mime: str,
    filename: str | None = None,
    url: str | None = None,
    *,
    budget: float | None = None,
) -> FetchedDocument:
    if not content:
        raise WebFetchError("WEB_FETCH_EMPTY", 422)
    resolved_mime = _resolve_mime(content, mime)
    title, text, links, status, warnings, truncated, _ = _analyze(
        content, resolved_mime, filename, url, budget
    )
    if not title:
        fallback = ""
        if filename:
            fallback = Path(filename).stem
        elif url:
            try:
                fallback = Path(urlsplit(url).path).name
            except ValueError:
                fallback = ""
        title = _clean_title(fallback) or "web capture"
    return FetchedDocument(
        requested_url=url,
        url=url,
        title=title,
        mime=resolved_mime,
        content=content,
        text=text,
        links=links,
        sha256=hashlib.sha256(content).hexdigest(),
        fetched_at=datetime.now(timezone.utc).isoformat(),
        truncated=truncated,
        extraction_status=status,
        warnings=warnings,
        filename=_safe_filename(filename or title, resolved_mime, url),
    )


async def parse_document(
    content: bytes,
    mime: str,
    filename: str | None = None,
    url: str | None = None,
    *,
    budget: float | None = None,
) -> FetchedDocument:
    return await asyncio.to_thread(
        extract_document, content, mime, filename, url, budget=budget
    )


async def parse_upload(
    content: bytes, mime: str, filename: str | None = None
) -> FetchedDocument:
    deadline = time.monotonic() + FETCH_BUDGET_S
    try:
        async with asyncio.timeout(FETCH_BUDGET_S):
            async with _gate():
                remaining = max(0.1, deadline - time.monotonic())
                return await parse_document(
                    content, mime, filename=filename, url=None, budget=remaining
                )
    except TimeoutError:
        raise WebFetchError("WEB_FETCH_TIMEOUT", 504) from None


async def fetch_document(
    url: str, *, user_id: int | None = None, max_bytes: int | None = None
) -> FetchedDocument:
    requested = _validate(url)
    limit = MAX_BYTES if max_bytes is None else max(1, min(int(max_bytes), MAX_BYTES))
    if user_id is not None and not await check_search_rate(user_id):
        raise WebFetchError("WEB_FETCH_RATE_LIMITED", 429)
    deadline = time.monotonic() + FETCH_BUDGET_S
    try:
        async with asyncio.timeout(FETCH_BUDGET_S):
            async with _gate():
                content, content_type, final_url = await _fetch_bounded(
                    requested,
                    max_bytes=limit,
                    budget=max(0.1, deadline - time.monotonic()),
                )
                mime = _resolve_mime(content, content_type)
                if mime == "image/svg+xml":
                    raise WebFetchError("WEB_FETCH_UNSUPPORTED_TYPE", 422)
                remaining = max(0.1, deadline - time.monotonic())
                guess = _safe_filename("", mime, final_url)
                document = await parse_document(
                    content, mime, filename=guess, url=final_url, budget=remaining
                )
    except TimeoutError:
        raise WebFetchError("WEB_FETCH_TIMEOUT", 504) from None
    return replace(document, requested_url=requested, url=final_url)
