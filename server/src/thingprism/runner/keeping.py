"""The way to a server that keeps the box of somebody's list (``integrations/sync``, ``modules/vault``).

It begins with the same kind of link as connecting a computer (``joining``), and everything after that is
said in the same way (``link.HttpLink``). But it is a connection of its own, with a token of its own: this
server keeps something for the computer and gets nothing to say on it.

A computer chooses its number itself. A server that gave out the numbers could give two of them the same.
"""

import base64
import uuid
from datetime import datetime

import httpx2
from pydantic import BaseModel, Field, ValidationError

from thingprism.integrations.sync.boxes import MAX_BOX

from . import joining, link

VERSION = 1
"""Of what is said here. Both sides refuse another one and say which of them to update."""
PLACE = "/api/vault-computer"
MAX_TEXT = (MAX_BOX + 2) // 3 * 4
"""A box in base64."""
MAX_LETTER = 4096
JUMP, HIGHEST = 100_000, 2**52
"""How far above the present number the next one may be. Usually it is one more; it is further when the
server was restored from an old backup and the computers go on from where they were. Without a limit one
computer could take the last number there is, and nobody could write any more."""
MOVED_ON, NOT_ALLOWED = "vault_moved_on", "vault_not_allowed"


class VaultLook(BaseModel):
    pairing: str = Field(max_length=64)
    """The fingerprint of the code in the link."""
    version: int = VERSION


class VaultJoin(VaultLook):
    computer_id: uuid.UUID


class VaultAbout(BaseModel):
    """What a person has to know before saying yes."""

    person: str
    """In whose name the box is kept there."""
    holds: bool
    """There is a box already."""
    asks_computer: bool
    """The link was made by one of the person's computers, which will hand over the key."""


class VaultToken(BaseModel):
    token: str = Field(repr=False)


class VaultRead(BaseModel):
    known: int = Field(ge=0)
    """The number of the box this computer has."""
    wait_seconds: float = Field(default=0, ge=0, le=25)


class VaultKept(BaseModel):
    number: int
    """0: there is none."""
    box: str | None = Field(default=None, repr=False)
    """``None``: it is the one that is known."""


class VaultWrite(BaseModel):
    after: int = Field(ge=0)
    """The number of the box this one was made from. If there is another one by now, it is not taken."""
    number: int = Field(ge=1, le=HIGHEST)
    box: str = Field(max_length=MAX_TEXT, pattern=r"^[A-Za-z0-9+/]+={0,2}$", repr=False)


class VaultInvite(BaseModel):
    """A link this computer has made. The server gets the code's fingerprint and the key for its first
    answer, and can work out nothing else from them."""

    pairing: str = Field(max_length=64)
    key: str = Field(max_length=64, repr=False)


class VaultInvited(BaseModel):
    id: uuid.UUID
    expires_at: datetime


class VaultLetter(BaseModel):
    """What the two computers say to each other, sealed with the code. ``None``: nothing new to say."""

    text: str | None = Field(default=None, max_length=MAX_LETTER, repr=False)


class VaultLetterTo(VaultLetter):
    id: uuid.UUID


class VaultAgain(BaseModel):
    """This computer needs another number: somebody may have copied it."""

    computer_id: uuid.UUID
    replaces: bool
    """The old one is not used any more."""


class VaultRemove(BaseModel):
    computer_id: uuid.UUID


class VaultLeave(BaseModel):
    erase: bool = False
    """The box as well, if this is the last computer."""


class KeepingLink(link.HttpLink):
    def __init__(
        self,
        server: str,
        token: str,
        computer_id: uuid.UUID,
        *,
        transport: httpx2.BaseTransport | None = None,
    ) -> None:
        openly = None if joining.encrypted(server) else computer_id
        super().__init__(server, token, device_id=openly, transport=transport, place=PLACE)

    def _say(self, path: str, data: BaseModel) -> bytes:
        return self._post(path, data.model_dump_json())

    def _hear[T: BaseModel](self, answer: type[T], path: str, data: BaseModel) -> T:
        try:
            return answer.model_validate_json(self._say(path, data))
        except ValidationError:
            raise _nonsense() from None

    def read(self, known: int, *, wait_seconds: float = 0) -> tuple[int, bytes | None]:
        kept = self._hear(VaultKept, "/read", VaultRead(known=known, wait_seconds=wait_seconds))
        try:
            return kept.number, None if kept.box is None else base64.b64decode(kept.box, validate=True)
        except ValueError:
            raise _nonsense() from None

    def write(self, after: int, number: int, box: bytes) -> None:
        """Raises ``LinkError`` with ``MOVED_ON`` when somebody was faster."""
        self._say("/write", VaultWrite(after=after, number=number, box=base64.b64encode(box).decode()))

    def invite(self, link: joining.JoinLink) -> VaultInvited:
        key = base64.b64encode(joining.answer_key(link.code)).decode()
        return self._hear(VaultInvited, "/invite", VaultInvite(pairing=joining.name_of(link.code), key=key))

    def ask_for_key(self, text: str | None) -> str | None:
        """The new computer: leaves its letter, and takes the answer if there is one."""
        return self._hear(VaultLetter, "/ask", VaultLetter(text=text)).text

    def hand_over(self, invitation: uuid.UUID, text: str | None) -> str | None:
        """The old one: takes the letter that came for its invitation, and leaves the answer."""
        return self._hear(VaultLetter, "/answer", VaultLetterTo(id=invitation, text=text)).text

    def again(self, computer_id: uuid.UUID, *, replaces: bool) -> str:
        return self._hear(VaultToken, "/again", VaultAgain(computer_id=computer_id, replaces=replaces)).token

    def remove(self, computer_id: uuid.UUID) -> None:
        self._say("/remove", VaultRemove(computer_id=computer_id))

    def go(self, *, erase: bool) -> None:
        self._say("/leave", VaultLeave(erase=erase))


def _nonsense() -> link.LinkError:
    return link.LinkError("the answer makes no sense", answered=True)


def look(found: joining.JoinLink, transport: httpx2.BaseTransport | None = None) -> VaultAbout:
    """Where a link leads. It can still be used afterwards. Raises ``joining.JoinRefused``."""
    asked = VaultLook(pairing=joining.name_of(found.code))
    said = link.say_first(found, "/look", asked.model_dump_json(), transport, place=PLACE)
    return VaultAbout.model_validate_json(said)


def join(
    found: joining.JoinLink, computer_id: uuid.UUID, transport: httpx2.BaseTransport | None = None
) -> str:
    """The token of this computer."""
    asked = VaultJoin(pairing=joining.name_of(found.code), computer_id=computer_id)
    said = link.say_first(found, "/join", asked.model_dump_json(), transport, place=PLACE)
    return VaultToken.model_validate_json(said).token
