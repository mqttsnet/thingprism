"""A form with files (``multipart/form-data``), as speech is sent to be written down.

It is taken apart here and put together anew for the service. Passed on as it came, it would name the model
the application asked for and not the one that was chosen for it; and a form that two readers read in two
ways could get past what an application may ask for.
"""

from dataclasses import dataclass, field
from email.message import Message
from email.parser import BytesParser
from email.policy import HTTP

MOST_PARTS = 200
LONGEST_HEAD = 8 * 1024


@dataclass(frozen=True, slots=True)
class Part:
    name: str
    content: bytes = field(repr=False)
    file_name: str | None = None
    media_type: str | None = None


def read_form(raw: bytes, content_type: str) -> list[Part] | None:
    """``None`` when it is no such form, or not one that everybody reads in the same way."""
    about = Message()
    about["content-type"] = content_type
    boundary = about.get_boundary()
    if about.get_content_type() != "multipart/form-data" or not boundary:
        return None
    mark = b"--" + boundary.encode("latin-1", "replace")
    pieces = (b"\r\n" + raw).split(b"\r\n" + mark, MOST_PARTS + 1)
    if len(pieces) < 3 or len(pieces) > MOST_PARTS + 1 or not pieces[-1].startswith(b"--"):
        return None
    parts = [_part(piece) for piece in pieces[1:-1]]
    return None if None in parts else [part for part in parts if part is not None]


def _part(piece: bytes) -> Part | None:
    head, blank, content = piece.partition(b"\r\n\r\n")
    if not blank or not head.startswith(b"\r\n") or len(head) > LONGEST_HEAD:
        return None
    headers = BytesParser(policy=HTTP).parsebytes(head[2:] + b"\r\n\r\n", headersonly=True)
    placed = headers.get_all("content-disposition", [])
    if len(placed) != 1 or placed[0].content_disposition != "form-data":
        return None
    name = placed[0].params.get("name")
    if not name:
        return None
    typed = headers.get("content-type")
    file_name = placed[0].params.get("filename")
    return Part(
        name=str(name),
        content=content,
        file_name=str(file_name) if file_name is not None else None,
        media_type=str(typed) if typed is not None else None,
    )


def field_of(parts: list[Part], name: str) -> str | None:
    """The text of a field that has to be there once."""
    found = [part for part in parts if part.name == name]
    if len(found) != 1 or found[0].file_name is not None:
        return None
    return found[0].content.decode("utf-8", "replace").strip()
