"""Plain text from files and pages: TXT, Markdown, HTML, PDF (pypdf) and DOCX (python-docx)."""

import io
import zipfile
from html.parser import HTMLParser
from typing import Literal

Kind = Literal["text", "markdown", "html", "pdf", "docx"]
MAX_CHARS = 200_000
MAX_PDF_PAGES = 500
_EXTENSIONS: dict[str, Kind] = {
    ".txt": "text",
    ".text": "text",
    ".md": "markdown",
    ".markdown": "markdown",
    ".html": "html",
    ".htm": "html",
    ".pdf": "pdf",
    ".docx": "docx",
}
_MEDIA_TYPES: dict[str, Kind] = {
    "text/plain": "text",
    "text/markdown": "markdown",
    "text/x-markdown": "markdown",
    "text/html": "html",
    "application/xhtml+xml": "html",
    "application/pdf": "pdf",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document": "docx",
}
MEDIA_TYPE: dict[Kind, str] = {
    "text": "text/plain",
    "markdown": "text/markdown",
    "html": "text/html",
    "pdf": "application/pdf",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
}


class ExtractError(Exception):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


class Extracted:
    __slots__ = ("kind", "text", "title", "truncated")

    def __init__(self, kind: Kind, text: str, title: str = "") -> None:
        text = _tidy(text)
        self.kind = kind
        self.truncated = len(text) > MAX_CHARS
        self.text = text[:MAX_CHARS]
        self.title = " ".join(title.split())[:300]


def kind_of_file(filename: str, head: bytes) -> Kind | None:
    """Decide by content first (PDF and DOCX have signatures), then by extension."""
    if head.startswith(b"%PDF-"):
        return "pdf"
    suffix = "." + filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    if head.startswith(b"PK\x03\x04"):
        return "docx" if suffix == ".docx" else None
    kind = _EXTENSIONS.get(suffix)
    return kind if kind in {"text", "markdown", "html"} else None


def kind_of_media_type(media_type: str) -> Kind | None:
    return _MEDIA_TYPES.get(media_type)


def extract(data: bytes, kind: Kind) -> Extracted:
    if kind == "pdf":
        return _pdf(data)
    if kind == "docx":
        return _docx(data)
    text = decode(data)
    if kind == "html":
        title, body = html_text(text)
        return Extracted(kind, body, title)
    return Extracted(kind, text)


def decode(data: bytes) -> str:
    if b"\x00" in data[:4096]:
        raise ExtractError("binary", "文件不是文本格式")
    for encoding in ("utf-8-sig", "gb18030"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    raise ExtractError("encoding", "无法识别文件的文字编码，请另存为 UTF-8 后再上传")


def html_text(html: str) -> tuple[str, str]:
    parser = _HTMLText()
    parser.feed(html)
    parser.close()
    return parser.title, parser.text()


def _pdf(data: bytes) -> Extracted:
    from pypdf import PdfReader
    from pypdf.errors import PdfReadError

    try:
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted:
            raise ExtractError("encrypted", "PDF 有密码保护，请先解除后再上传")
        pages: list[str] = []
        total = 0
        for page in reader.pages[:MAX_PDF_PAGES]:
            text = page.extract_text() or ""
            pages.append(text)
            total += len(text)
            if total > MAX_CHARS:
                break
        title = str((reader.metadata or {}).get("/Title") or "")
    except ExtractError:
        raise
    except (PdfReadError, ValueError, KeyError, TypeError, OSError):
        raise ExtractError("unreadable", "PDF 文件已损坏或格式不受支持") from None
    text = "\n\n".join(pages)
    if not text.strip():
        raise ExtractError("no_text", "PDF 中没有可提取的文字，可能是扫描件")
    return Extracted("pdf", text, title)


def _docx(data: bytes) -> Extracted:
    from docx import Document
    from docx.opc.exceptions import PackageNotFoundError

    try:
        document = Document(io.BytesIO(data))
    except (PackageNotFoundError, zipfile.BadZipFile, KeyError, ValueError):
        raise ExtractError("unreadable", "DOCX 文件已损坏或格式不受支持") from None
    blocks = [p.text for p in document.paragraphs]
    for table in document.tables:
        for row in table.rows:
            blocks.append(" | ".join(cell.text.strip() for cell in row.cells))
    text = "\n".join(blocks)
    if not text.strip():
        raise ExtractError("no_text", "文档中没有文字")
    return Extracted("docx", text, document.core_properties.title or "")


def _tidy(text: str) -> str:
    lines = [" ".join(line.split()) for line in text.replace("\r\n", "\n").replace("\r", "\n").split("\n")]
    out: list[str] = []
    for line in lines:
        if line or (out and out[-1]):
            out.append(line)
    return "\n".join(out).strip()


class _HTMLText(HTMLParser):
    _SKIP = frozenset({"script", "style", "noscript", "template", "svg", "nav", "footer", "form", "iframe"})
    _BLOCK = frozenset(
        {"p", "div", "br", "li", "h1", "h2", "h3", "h4", "h5", "h6", "tr", "section", "article", "blockquote"}
    )

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.title = ""
        self._parts: list[str] = []
        self._skip = 0
        self._in_title = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in self._SKIP:
            self._skip += 1
        elif tag == "title":
            self._in_title = True
        elif tag in self._BLOCK:
            self._parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in self._SKIP and self._skip:
            self._skip -= 1
        elif tag == "title":
            self._in_title = False
        elif tag in self._BLOCK:
            self._parts.append("\n")

    def handle_data(self, data: str) -> None:
        if self._in_title:
            self.title += data
        elif not self._skip:
            self._parts.append(data)

    def text(self) -> str:
        return "".join(self._parts)
