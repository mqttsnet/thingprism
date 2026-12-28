"""Accounts from text and back.

**In**: one account per line with an API key, its parts in any order and separated by spaces, commas,
tabs or ``|``; or a CSV with a header, such as our own export. What a part is shows from its shape: an
address, the name of a provider, something long without spaces is the key, the rest is the name.

**Out**: a CSV of the list without any secret: no keys, no one-time code secrets, no sign-ins.
"""

import csv
import io
import re
from collections.abc import Iterable, Iterator, Sequence
from dataclasses import dataclass, field
from datetime import date
from urllib.parse import urlsplit

from thingprism.core.reasons import reason, register_reasons
from thingprism.core.schemas import Reason
from thingprism.integrations.providers.base import LoginMethod, Provider, ProviderKind

COLUMNS = ("provider", "name", "email", "plan", "expires_on", "tags", "note", "base_url", "api_key")
_KEY = re.compile(r"[\w\-.:+/=]{16,}")
_SPLIT = re.compile(r"[,\t|;]|\s{1,}")
_FORMULA = ("=", "+", "-", "@", "\t", "\r")

register_reasons(
    {
        "import_no_key": "这一行没有 API Key",
        "import_unreadable": "从这一行起读不懂，请检查它是不是完整的 CSV",
        "import_unknown_provider": "看不出是哪一家，请在前面写上名字",
        "import_needs_sign_in": "这一家要登录，不能用文字导入",
        "import_twice": "这个 Key 已经在列表里了",
        "import_no_address": "这一家还需要填服务地址",
    }
)


@dataclass(slots=True)
class Row:
    line: int
    provider: Provider | None = None
    name: str = ""
    api_key: str = field(default="", repr=False)
    base_url: str | None = None
    tags: list[str] = field(default_factory=list)
    note: str = ""
    problem: Reason | None = None


def read(text: str, providers: Sequence[Provider]) -> list[Row]:
    lines = text.replace("\r\n", "\n").split("\n")
    header = [c.strip().lower() for c in lines[0].lstrip("\ufeff").split(",")]
    rows = _csv_rows(text, header, providers) if "api_key" in header else _free_rows(lines, providers)
    return [_checked(row) for row in rows]


def _csv_rows(text: str, header: list[str], providers: Sequence[Provider]) -> Iterator[Row]:
    reader = csv.DictReader(io.StringIO(text.lstrip("\ufeff")), fieldnames=header)
    next(reader)  # the header itself
    while True:
        try:
            cells = next(reader, None)
        except csv.Error:  # a cell without end, or a line break in the middle of one
            yield Row(line=reader.line_num + 1, problem=reason("import_unreadable"))
            return
        if cells is None:
            return
        cell = {k: (v or "").strip().removeprefix("'") for k, v in cells.items() if isinstance(k, str)}
        if not any(cell.values()):
            continue
        yield Row(
            line=reader.line_num,
            provider=_named(cell.get("provider", ""), providers) or _hosted(cell.get("base_url"), providers),
            name=cell.get("name", ""),
            api_key=cell.get("api_key", ""),
            base_url=cell.get("base_url") or None,
            tags=[t.strip() for t in cell.get("tags", "").split(";") if t.strip()],
            note=cell.get("note", ""),
        )


def _free_rows(lines: list[str], providers: Sequence[Provider]) -> Iterator[Row]:
    for number, line in enumerate(lines, 1):
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        row = Row(line=number)
        rest: list[str] = []
        for part in (p for p in _SPLIT.split(line.strip()) if p):
            if part.lower().startswith(("http://", "https://")) and row.base_url is None:
                row.base_url = part
            elif row.provider is None and (named := _named(part, providers)):
                row.provider = named
            elif not row.api_key and _KEY.fullmatch(part) and not part.isalpha():
                row.api_key = part
            else:
                rest.append(part)
        row.provider = row.provider or _hosted(row.base_url, providers)
        row.name = " ".join(rest)[:80]
        yield row


def _checked(row: Row) -> Row:
    if row.problem is not None:
        return row
    if row.provider is None:
        row.problem = reason("import_unknown_provider")
    elif LoginMethod.API_KEY not in row.provider.descriptor.login_methods or (
        row.provider.descriptor.kind != ProviderKind.API
    ):
        row.problem = reason("import_needs_sign_in")
    elif not row.api_key:
        row.problem = reason("import_no_key")
    elif row.provider.descriptor.needs_base_url and not row.base_url:
        row.problem = reason("import_no_address")
    return row


def _named(text: str, providers: Sequence[Provider]) -> Provider | None:
    wanted = text.strip().casefold()
    return next(
        (p for p in providers if wanted and wanted in (p.id.casefold(), p.descriptor.name.casefold())), None
    )


def _hosted(base_url: str | None, providers: Sequence[Provider]) -> Provider | None:
    """The provider the address belongs to. An address nobody claims is a service of the user's own: that
    is what the last provider in the list is for."""
    if not base_url:
        return None
    host = (urlsplit(base_url).hostname or "").lower()
    api = [p for p in providers if p.descriptor.kind == ProviderKind.API]
    general = [p for p in api if p.descriptor.needs_base_url]
    return next((p for p in api if host in p.hosts), general[-1] if general else None)


def write(rows: Iterable[dict[str, str | date | list[str] | None]]) -> str:
    """The export. The byte order mark lets spreadsheets read the Chinese; a leading apostrophe keeps
    them from running a cell as a formula."""
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\r\n")
    writer.writerow(COLUMNS)
    for row in rows:
        writer.writerow([_cell(row.get(c)) for c in COLUMNS])
    return "\ufeff" + out.getvalue()


def _cell(value: str | date | list[str] | None) -> str:
    text = ";".join(value) if isinstance(value, list) else "" if value is None else str(value)
    return f"'{text}" if text.startswith(_FORMULA) else text
