from __future__ import annotations

import io
import json
import re
import shutil
import subprocess
import tempfile
import time
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

from app.services.courseware_html import (
    SanitizeError,
    font_families_from_html,
    html_headings,
    html_to_text,
    page_html_from_image,
    sanitize_font_family,
    sanitize_html,
)

MAX_COURSEWARE_PAGES = 80
MAX_CONVERTED_BYTES = 48 * 1024 * 1024
MAX_RENDERED_PAGE_BYTES = 4 * 1024 * 1024
MAX_FONT_FAMILIES = 12
MAX_FONT_NAME_CHARS = 80
MAX_FONT_XML_BYTES = 2 * 1024 * 1024
CONVERSION_TIMEOUT_S = 90.0
COMMAND_TIMEOUT_S = 60.0

MAX_ZIP_ENTRIES = 2000
MAX_ZIP_UNCOMPRESSED_BYTES = 256 * 1024 * 1024
MAX_ZIP_ENTRY_BYTES = 64 * 1024 * 1024
MAX_RELS_BYTES = 8 * 1024 * 1024
SANDBOX_MEMORY_BYTES = 2 * 1024 * 1024 * 1024
SANDBOX_CPU_SECONDS = int(CONVERSION_TIMEOUT_S)
SANDBOX_PROCESSES = 1024
SANDBOX_OPEN_FILES = 256
SANDBOX_FILE_BYTES = MAX_CONVERTED_BYTES + 8 * 1024 * 1024
SANDBOX_TMP_BYTES = 64 * 1024 * 1024

_HTML_SUFFIXES = {".html", ".htm"}
_PPT_SUFFIXES = {".ppt", ".pptx"}
_UNSAFE_ZIP_SUFFIXES = (".bin", ".dll", ".exe", ".js", ".vbs", ".ps1", ".scr", ".com")
_PRINTER_SETTINGS_RE = re.compile(r"^ppt/printersettings/printersettings[0-9]+\.bin$")
_LEGACY_MACRO_MARKERS = (b"vba", b"_vba_project", b"macros", b"objectpool")
_LEGACY_EXTERNAL_MARKERS = (b"http://", b"https://", b"ftp://", b"file://", b"mailto:")
_PAGES_RE = re.compile(r"^Pages:\s+(\d+)\s*$", re.MULTILINE)
_TITLE_MAX = 120


class CoursewareError(Exception):
    def __init__(self, code: str, message: str, status_code: int = 422):
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code


def _page_title(text: str, fallback: str) -> str:
    for line in text.splitlines():
        value = line.strip()
        if value:
            return value[:_TITLE_MAX]
    return fallback[:_TITLE_MAX]


def _decode_html(content: bytes) -> str:
    for encoding in ("utf-8-sig", "utf-16", "gb18030", "latin-1"):
        try:
            return content.decode(encoding)
        except UnicodeDecodeError:
            continue
    raise CoursewareError("courseware_decode_failed", "html encoding is not supported")


def _html_courseware(content: bytes, title: str) -> dict:
    decoded = _decode_html(content)
    try:
        sanitized = sanitize_html(decoded)
    except SanitizeError as exc:
        raise CoursewareError("courseware_html_unsafe", "html could not be sanitized") from exc
    text = html_to_text(sanitized)
    page = {
        "number": 1,
        "title": _page_title(text, title),
        "text": text,
        "html": sanitized,
        "headings": html_headings(sanitized),
        "fontFamilies": font_families_from_html(decoded),
    }
    converted_bytes = len(json.dumps([page], ensure_ascii=False).encode("utf-8"))
    if converted_bytes > MAX_CONVERTED_BYTES:
        raise CoursewareError("courseware_output_too_large", "converted courseware is too large", 413)
    return {
        "source_type": "html",
        "pages": [page],
        "page_count": 1,
        "converted_bytes": converted_bytes,
    }


def _local_name(name: str) -> str:
    return name.rsplit("}", 1)[-1]


def _legacy_marker(content: bytes, marker: bytes) -> bool:
    lowered = content.lower()
    return marker in lowered or marker.decode("ascii").encode("utf-16-le") in lowered


def validate_legacy_ppt(content: bytes) -> None:
    for marker in _LEGACY_MACRO_MARKERS:
        if _legacy_marker(content, marker):
            raise CoursewareError(
                "courseware_unsafe_archive",
                "legacy ppt contains macro or embedded object markers",
            )
    for marker in _LEGACY_EXTERNAL_MARKERS:
        if _legacy_marker(content, marker):
            raise CoursewareError(
                "courseware_external_resource",
                "legacy ppt references external content",
            )


def _validate_relationships(raw: bytes) -> None:
    lowered = raw.lower()
    if b"<!doctype" in lowered or b"<!entity" in lowered:
        raise CoursewareError("courseware_unsafe_archive", "pptx relationship contains a dtd")
    try:
        root = ET.fromstring(raw)
    except ET.ParseError as exc:
        raise CoursewareError("courseware_invalid_archive", "pptx relationship is invalid") from exc
    for element in root.iter():
        if _local_name(element.tag) != "Relationship":
            continue
        target_mode = ""
        target = ""
        for name, value in element.attrib.items():
            local = _local_name(name).lower()
            if local == "targetmode":
                target_mode = value.strip().lower()
            elif local == "target":
                target = value.strip()
        if target_mode == "external":
            raise CoursewareError("courseware_external_resource", "pptx references external content")
        lowered_target = target.lower()
        if not lowered_target:
            continue
        if "\\" in lowered_target or lowered_target.startswith("//"):
            raise CoursewareError("courseware_external_resource", "pptx references external content")
        if re.match(r"^[a-z][a-z0-9+.-]*:", lowered_target):
            raise CoursewareError("courseware_external_resource", "pptx references external content")


def validate_pptx(content: bytes) -> None:
    try:
        archive = zipfile.ZipFile(io.BytesIO(content))
    except zipfile.BadZipFile as exc:
        raise CoursewareError("courseware_invalid_archive", "pptx archive is invalid") from exc
    try:
        entries = archive.infolist()
        if len(entries) > MAX_ZIP_ENTRIES:
            raise CoursewareError("courseware_archive_too_large", "pptx contains too many entries", 413)
        total = sum(entry.file_size for entry in entries)
        if total > MAX_ZIP_UNCOMPRESSED_BYTES:
            raise CoursewareError("courseware_archive_too_large", "pptx expands beyond the allowed size", 413)
        names = {entry.filename.replace("\\", "/") for entry in entries}
        lower_names = {name.lower() for name in names}
        if not {"[content_types].xml", "ppt/presentation.xml"}.issubset(lower_names):
            raise CoursewareError("courseware_invalid_archive", "pptx structure is invalid")
        for entry in entries:
            name = entry.filename.replace("\\", "/")
            lower = name.lower()
            if name.startswith("/") or ".." in name.split("/"):
                raise CoursewareError("courseware_invalid_archive", "pptx contains unsafe paths")
            if entry.flag_bits & 0x1:
                raise CoursewareError("courseware_encrypted_archive", "encrypted pptx is not supported")
            if entry.file_size > MAX_ZIP_ENTRY_BYTES:
                raise CoursewareError("courseware_archive_too_large", "pptx entry is too large", 413)
            if entry.file_size > 1024 * 1024 and (
                entry.compress_size == 0 or entry.file_size / max(entry.compress_size, 1) > 200
            ):
                raise CoursewareError("courseware_archive_bomb", "pptx compression ratio is unsafe", 413)
            if "vbaproject" in lower or "/embeddings/" in lower:
                raise CoursewareError("courseware_unsafe_archive", "pptx contains macros or embedded objects")
            if lower.endswith(_UNSAFE_ZIP_SUFFIXES) and not _PRINTER_SETTINGS_RE.fullmatch(lower):
                raise CoursewareError("courseware_unsafe_archive", "pptx contains unsafe binary parts")
            if lower.endswith(".rels"):
                raw = archive.read(entry)
                if len(raw) > MAX_RELS_BYTES:
                    raise CoursewareError("courseware_archive_too_large", "pptx relationship is too large", 413)
                _validate_relationships(raw)
    finally:
        archive.close()


def _safe_font_name(value: object) -> str | None:
    if not isinstance(value, str):
        return None
    safe = sanitize_font_family(value)
    if not safe:
        return None
    name = safe
    if len(name) >= 2 and name[0] == name[-1] and name[0] in {"'", '"'}:
        name = name[1:-1]
    name = " ".join(name.split())[:MAX_FONT_NAME_CHARS]
    return name or None


def pptx_font_families(content: bytes) -> list[str]:
    families: list[str] = []
    try:
        archive = zipfile.ZipFile(io.BytesIO(content))
    except zipfile.BadZipFile:
        return families
    try:
        for entry in archive.infolist():
            lower = entry.filename.replace("\\", "/").lower()
            if not (
                lower.startswith("ppt/theme/")
                or (lower.startswith("ppt/slides/") and lower.endswith(".xml"))
            ):
                continue
            if entry.file_size <= 0 or entry.file_size > MAX_FONT_XML_BYTES:
                continue
            raw = archive.read(entry)
            lowered = raw.lower()
            if b"<!doctype" in lowered or b"<!entity" in lowered:
                continue
            try:
                root = ET.fromstring(raw)
            except ET.ParseError:
                continue
            for element in root.iter():
                for name, value in element.attrib.items():
                    if _local_name(name).lower() != "typeface":
                        continue
                    family = _safe_font_name(value)
                    if family and family not in families:
                        families.append(family)
                        if len(families) >= MAX_FONT_FAMILIES:
                            return families
    except (OSError, KeyError, zipfile.BadZipFile, RuntimeError):
        return families
    finally:
        archive.close()
    return families


def _profile_dir(root: Path) -> Path:
    profile = root / "profile"
    (profile / "user").mkdir(parents=True, exist_ok=True)
    (profile / "user" / "registrymodifications.xcu").write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<oor:items xmlns:oor="http://openoffice.org/2001/registry" '
        'xmlns:xs="http://www.w3.org/2001/XMLSchema" '
        'xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">\n'
        '<item oor:path="/org.openoffice.Office.Common/Security/Scripting">'
        '<prop oor:name="MacroSecurityLevel" oor:op="fuse"><value>3</value></prop></item>\n'
        '<item oor:path="/org.openoffice.Office.Common/Security/Scripting">'
        '<prop oor:name="DisableMacroExecution" oor:op="fuse"><value>true</value></prop></item>\n'
        '<item oor:path="/org.openoffice.Office.Common/Load">'
        '<prop oor:name="LinkUpdateMode" oor:op="fuse"><value>1</value></prop></item>\n'
        "</oor:items>\n",
        encoding="utf-8",
    )
    return profile


_sandbox_state: bool | None = None


def _sandbox_binaries() -> tuple[str, str]:
    bwrap = shutil.which("bwrap")
    prlimit = shutil.which("prlimit")
    if not bwrap or not prlimit:
        raise CoursewareError(
            "courseware_sandbox_unavailable",
            "bubblewrap and prlimit are required for courseware conversion",
            503,
        )
    return bwrap, prlimit


def _sandbox_args(bwrap: str) -> list[str]:
    return [
        bwrap,
        "--die-with-parent",
        "--unshare-user",
        "--unshare-net",
        "--unshare-pid",
        "--unshare-ipc",
        "--unshare-uts",
        "--cap-drop",
        "ALL",
        "--clearenv",
        "--ro-bind",
        "/usr",
        "/usr",
        "--ro-bind-try",
        "/bin",
        "/bin",
        "--ro-bind-try",
        "/lib",
        "/lib",
        "--ro-bind-try",
        "/lib64",
        "/lib64",
        "--ro-bind-try",
        "/sbin",
        "/sbin",
        "--ro-bind-try",
        "/etc/fonts",
        "/etc/fonts",
        "--ro-bind-try",
        "/etc/ld.so.cache",
        "/etc/ld.so.cache",
        "--ro-bind-try",
        "/etc/ld.so.conf",
        "/etc/ld.so.conf",
        "--ro-bind-try",
        "/etc/ld.so.conf.d",
        "/etc/ld.so.conf.d",
        "--ro-bind-try",
        "/etc/mime.types",
        "/etc/mime.types",
        "--ro-bind-try",
        "/etc/localtime",
        "/etc/localtime",
        "--ro-bind-try",
        "/etc/libreoffice",
        "/etc/libreoffice",
        "--ro-bind-try",
        "/etc/xdg",
        "/etc/xdg",
        "--proc",
        "/proc",
        "--dev",
        "/dev",
        "--size",
        str(SANDBOX_TMP_BYTES),
        "--tmpfs",
        "/tmp",
        "--dir",
        "/work",
        "--setenv",
        "HOME",
        "/work/home",
        "--setenv",
        "TMPDIR",
        "/work/tmp",
        "--setenv",
        "PATH",
        "/usr/bin:/bin",
        "--setenv",
        "LANG",
        "C.UTF-8",
        "--setenv",
        "LC_ALL",
        "C.UTF-8",
        "--setenv",
        "SAL_USE_VCLPLUGIN",
        "svp",
        "--setenv",
        "FONTCONFIG_PATH",
        "/etc/fonts",
        "--setenv",
        "FONTCONFIG_FILE",
        "/etc/fonts/fonts.conf",
        "--setenv",
        "XDG_CACHE_HOME",
        "/work/home/.cache",
        "--setenv",
        "XDG_CONFIG_HOME",
        "/work/home/.config",
        "--setenv",
        "XDG_DATA_HOME",
        "/work/home/.local/share",
    ]


def _probe_sandbox(bwrap: str, prlimit: str) -> bool:
    command = [
        prlimit,
        f"--fsize={SANDBOX_FILE_BYTES}",
        f"--cpu={SANDBOX_CPU_SECONDS}",
        f"--as={SANDBOX_MEMORY_BYTES}",
        f"--nproc={SANDBOX_PROCESSES}",
        f"--nofile={SANDBOX_OPEN_FILES}",
        "--",
        *_sandbox_args(bwrap),
        "/bin/true",
    ]
    try:
        result = subprocess.run(
            command,
            capture_output=True,
            timeout=10,
            check=False,
            env={"PATH": "/usr/bin:/bin", "LANG": "C.UTF-8", "LC_ALL": "C.UTF-8"},
        )
    except (OSError, subprocess.TimeoutExpired):
        return False
    return result.returncode == 0


def sandbox_available() -> bool:
    global _sandbox_state
    if _sandbox_state is None:
        try:
            bwrap, prlimit = _sandbox_binaries()
            _sandbox_state = _probe_sandbox(bwrap, prlimit)
        except CoursewareError:
            _sandbox_state = False
    return _sandbox_state


def _sandbox_path(value: str, root: Path) -> str:
    try:
        relative = Path(value).resolve().relative_to(root.resolve())
    except (ValueError, OSError):
        return value
    if not relative.parts:
        return "/work"
    return "/work/" + "/".join(relative.parts)


def _sandboxed_command(
    command: list[str], root: Path, bwrap: str, prlimit: str
) -> list[str]:
    inside = [_sandbox_path(argument, root) for argument in command]
    return [
        prlimit,
        f"--fsize={SANDBOX_FILE_BYTES}",
        f"--cpu={SANDBOX_CPU_SECONDS}",
        f"--as={SANDBOX_MEMORY_BYTES}",
        f"--nproc={SANDBOX_PROCESSES}",
        f"--nofile={SANDBOX_OPEN_FILES}",
        "--",
        *_sandbox_args(bwrap),
        "--bind",
        str(root),
        "/work",
        "--chdir",
        "/work",
        *inside,
    ]


def _run(command: list[str], deadline: float, root: Path) -> subprocess.CompletedProcess[bytes]:
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise CoursewareError("courseware_timeout", "courseware conversion timed out", 504)
    bwrap, prlimit = _sandbox_binaries()
    if not sandbox_available():
        raise CoursewareError(
            "courseware_sandbox_unavailable",
            "courseware conversion sandbox is unavailable",
            503,
        )
    try:
        result = subprocess.run(
            _sandboxed_command(command, root, bwrap, prlimit),
            capture_output=True,
            timeout=min(remaining, COMMAND_TIMEOUT_S),
            check=False,
            env={"PATH": "/usr/bin:/bin", "LANG": "C.UTF-8", "LC_ALL": "C.UTF-8"},
        )
    except subprocess.TimeoutExpired as exc:
        raise CoursewareError("courseware_timeout", "courseware conversion timed out", 504) from exc
    except OSError as exc:
        raise CoursewareError(
            "courseware_sandbox_unavailable", "courseware conversion sandbox is unavailable", 503
        ) from exc
    stderr = (result.stderr or b"").lstrip()
    if result.returncode != 0 and (b"bwrap:" in stderr or stderr.startswith(b"prlimit:")):
        raise CoursewareError(
            "courseware_sandbox_unavailable", "courseware conversion sandbox is unavailable", 503
        )
    return result


def _required_tool(name: str) -> str:
    found = shutil.which(name)
    if not found:
        raise CoursewareError(
            "courseware_converter_unavailable", f"{name} is not available", 503
        )
    return found


def _convert_ppt(
    content: bytes,
    suffix: str,
    original_name: str,
    font_families: list[str] | None = None,
) -> dict:
    soffice = shutil.which("soffice") or shutil.which("libreoffice")
    if not soffice:
        raise CoursewareError(
            "courseware_converter_unavailable", "libreoffice is not available", 503
        )
    pdfinfo = _required_tool("pdfinfo")
    pdftotext = _required_tool("pdftotext")
    pdftoppm = _required_tool("pdftoppm")
    if not sandbox_available():
        raise CoursewareError(
            "courseware_sandbox_unavailable",
            "courseware conversion sandbox is unavailable",
            503,
        )
    deadline = time.monotonic() + CONVERSION_TIMEOUT_S
    temp_base = Path("/tmp/opencode")
    try:
        temp_base.mkdir(parents=True, exist_ok=True)
    except OSError:
        temp_base = Path(tempfile.gettempdir())
    root = Path(tempfile.mkdtemp(prefix="hs-courseware-", dir=temp_base))
    try:
        home = root / "home"
        home.mkdir()
        (root / "tmp").mkdir()
        profile = _profile_dir(root)
        source = root / f"source{suffix}"
        source.write_bytes(content)
        output = root / "out"
        output.mkdir()
        _run(
            [
                soffice,
                "--headless",
                "--safe-mode",
                "-env:UserInstallation=file:///work/profile",
                "--nologo",
                "--nodefault",
                "--nolockcheck",
                "--norestore",
                "--nofirststartwizard",
                "--convert-to",
                "pdf:impress_pdf_Export",
                "--outdir",
                str(output),
                str(source),
            ],
            deadline,
            root,
        )
        pdf = output / f"{source.stem}.pdf"
        if not pdf.is_file():
            raise CoursewareError("courseware_conversion_failed", "courseware conversion failed")
        info = _run([pdfinfo, str(pdf)], deadline, root)
        if info.returncode != 0:
            raise CoursewareError("courseware_conversion_failed", "pdf inspection failed")
        match = _PAGES_RE.search(info.stdout.decode("utf-8", "replace"))
        if match is None:
            raise CoursewareError("courseware_conversion_failed", "pdf page count is unavailable")
        page_count = int(match.group(1))
        if page_count <= 0:
            raise CoursewareError("courseware_conversion_failed", "courseware has no pages")
        if page_count > MAX_COURSEWARE_PAGES:
            raise CoursewareError(
                "courseware_too_many_pages",
                f"courseware exceeds {MAX_COURSEWARE_PAGES} pages",
                413,
            )
        pages: list[dict] = []
        converted_bytes = 0
        for number in range(1, page_count + 1):
            text_result = _run(
                [
                    pdftotext,
                    "-f",
                    str(number),
                    "-l",
                    str(number),
                    "-layout",
                    "-enc",
                    "UTF-8",
                    str(pdf),
                    "-",
                ],
                deadline,
                root,
            )
            text = text_result.stdout.decode("utf-8", "replace").replace("\f", "").strip()
            if text_result.returncode != 0:
                raise CoursewareError("courseware_conversion_failed", "page text extraction failed")
            prefix = output / f"page-{number}"
            render = _run(
                [
                    pdftoppm,
                    "-f",
                    str(number),
                    "-l",
                    str(number),
                    "-singlefile",
                    "-jpeg",
                    "-jpegopt",
                    "quality=80",
                    "-scale-to",
                    "1600",
                    str(pdf),
                    str(prefix),
                ],
                deadline,
                root,
            )
            image_path = Path(f"{prefix}.jpg")
            if render.returncode != 0 or not image_path.is_file():
                raise CoursewareError("courseware_conversion_failed", "page rendering failed")
            image = image_path.read_bytes()
            if len(image) > MAX_RENDERED_PAGE_BYTES:
                raise CoursewareError("courseware_output_too_large", "rendered page is too large", 413)
            title = _page_title(text, f"第 {number} 页")
            page = {
                "number": number,
                "title": title,
                "text": text,
                "html": page_html_from_image(number, title, image),
                "headings": [],
                "fontFamilies": list(font_families or []),
            }
            converted_bytes += len(json.dumps(page, ensure_ascii=False).encode("utf-8"))
            if converted_bytes > MAX_CONVERTED_BYTES:
                raise CoursewareError(
                    "courseware_output_too_large", "converted courseware is too large", 413
                )
            pages.append(page)
        return {
            "source_type": suffix.lstrip("."),
            "pages": pages,
            "page_count": len(pages),
            "converted_bytes": converted_bytes,
            "original_name": original_name,
        }
    finally:
        shutil.rmtree(root, ignore_errors=True)


def convert_courseware(filename: str | None, content: bytes, title: str) -> dict:
    if not content:
        raise CoursewareError("courseware_empty_file", "uploaded file is empty")
    name = (filename or "").strip() or "courseware"
    suffix = Path(name).suffix.lower()
    if suffix in _HTML_SUFFIXES:
        return _html_courseware(content, title)
    if suffix in _PPT_SUFFIXES:
        if suffix == ".pptx":
            validate_pptx(content)
            fonts = pptx_font_families(content)
        else:
            validate_legacy_ppt(content)
            fonts = []
        return _convert_ppt(content, suffix, name[:255], fonts)
    raise CoursewareError(
        "courseware_unsupported_type", "only html, ppt and pptx are supported", 400
    )
