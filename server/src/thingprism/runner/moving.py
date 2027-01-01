"""An account's sign-in on its way to another computer of the same person.

A sign-in lives in one place. Two computers with the same one renew it in turns and sign each other out.
So it is moved, never copied, and at no moment can two programs use it::

    pack    the files are set aside inside the account's own directory. From here on the official program
            finds no sign-in there, and nothing can renew it any more. They leave this computer only sealed,
            for a key that neither this computer nor the server has
    drop    it works over there: what was set aside is deleted
    back    it did not go anywhere: the files return to where they were
    key     the other computer makes a key for what is about to come
    unpack  there: the files are written, and the official program says who is signed in

The files are taken as they are; nothing here reads what is in them, and nothing of them is logged. This
is the one exception to the rule that a sign-in stays where it was made, for its owner's own computers. A
provider that has not said which files its sign-in is made of (``Provider.movable``) cannot be moved.

Setting aside happens on the disk, so it survives a restart: until ``drop`` or ``back`` arrives, the
account says that it is being moved.
"""

import base64
import binascii
import json
import os
import time
import uuid
from pathlib import Path

from pydantic import BaseModel, Field, ValidationError

from thingprism.core.redact import hiding
from thingprism.core.trace import trace
from thingprism.integrations.bundle import BundleError, seal, unseal
from thingprism.integrations.providers.base import Movable, Provider, ToolFailed
from thingprism.integrations.providers.common import who
from thingprism.integrations.providers.common.files import write_atomic
from thingprism.integrations.providers.common.links import OWN, is_link

from .instances.profiles import SET_ASIDE, being_moved
from .instances.supervisor import Supervisor
from .protocol import Command, ToolSpec
from .reasons import reason
from .sealing import NotForUs, Offers
from .signing import Reply

MAX_FILE = 1024 * 1024
"""A sign-in is a few kilobytes. Anything larger is not one."""
WAIT_FOR_CALLS = 60.0


class PackSpec(BaseModel):
    provider: str
    account_id: uuid.UUID
    existing: bool = False
    public: str = ""
    """For ``pack``: whom it is sealed for, 32 bytes in base64."""


class KeySpec(BaseModel):
    numbers: list[uuid.UUID] = Field(max_length=500)


class UnpackSpec(ToolSpec):
    number: uuid.UUID
    """Which of the keys this computer gave out (``sign_in_key``)."""
    key: str = Field(repr=False)
    """The private half the sign-in was sealed for, which came inside the file; itself sealed for the key
    with this number."""
    sealed: str = Field(repr=False)


class _Packed(BaseModel):
    """What is inside the seal. Written by another computer, so nothing in it is believed."""

    version: int = 1
    provider: str
    person: str | None = Field(default=None, max_length=64)
    """Who was signed in, as noted at the sign-in: the fingerprint, which says more than an address."""
    files: dict[str, str] = Field(max_length=16, repr=False)


def about(provider: str, account_id: uuid.UUID) -> str:
    """What a key is sealed for: this sign-in, on its way into this account, and nothing else."""
    return f"sign-in:{provider}:{account_id}"


class Moves:
    def __init__(self, supervisor: Supervisor) -> None:
        self._supervisor = supervisor
        self._preparer = supervisor.preparer
        self._profiles = supervisor.preparer.profiles
        self._offers = Offers()

    # ------------------------------------------------------------ on the computer it leaves

    def pack(self, command: Command, reply: Reply) -> None:
        spec = PackSpec.model_validate(command.payload)
        provider, movable = self._movable(spec.provider)
        refs = {"account_id": spec.account_id}
        with trace("account.pack", "取出这个账号的登录", trace_id=command.trace_id,
                   workspace_id=command.workspace_id, refs=refs) as t:  # fmt: skip
            if spec.existing:
                raise ToolFailed(reason("move_original", tool=provider.descriptor.name))
            home = self._home(spec.account_id)
            t.step("aside", "先收起来，这台电脑不再用它")
            files = self._set_aside(home, movable)
            t.step("seal", "加密")
            person = self._profiles.known_identity(home)
            packed = _Packed(provider=provider.id, person=person.key if person else None, files=files)
            sealed = base64.b64encode(seal(_key(spec.public), packed.model_dump_json().encode())).decode()
        reply({"ok": True, "sealed": sealed})

    def _set_aside(self, home: Path, movable: Movable) -> dict[str, str]:
        """Take the files away from the official program and return them. Repeating it changes nothing."""
        aside = home / OWN / SET_ASIDE
        began = not aside.is_dir()
        if began:
            if self._supervisor.in_use(home):
                raise ToolFailed(reason("account_in_use"))
            if not any(_present(home / name) for name in movable.files):
                raise ToolFailed(reason("sign_in_missing"))
            # Made first: from now on nobody asks the official program about this account (``being_moved``).
            aside.mkdir(mode=0o700)
        try:
            self._wait_for_calls(home)
            if self._supervisor.in_use(home):
                raise ToolFailed(reason("account_in_use"))
            for name in movable.files:
                if _present(home / name):
                    os.replace(home / name, aside / name)
            found = {n: _read(aside / n) for n in movable.files if _present(aside / n)}
            if not found:
                raise ToolFailed(reason("sign_in_missing"))
            return found
        except BaseException:
            if began:
                self._put_back(home, movable)
            raise

    def _wait_for_calls(self, home: Path) -> None:
        """A quota that is being read right now may renew the sign-in: that has to be over first."""
        deadline = time.monotonic() + WAIT_FOR_CALLS
        while self._preparer.is_asking(home):
            if time.monotonic() > deadline:
                raise ToolFailed(reason("account_in_use"))
            time.sleep(0.05)

    def drop(self, command: Command, reply: Reply) -> None:
        spec = PackSpec.model_validate(command.payload)
        _, movable = self._movable(spec.provider)
        home = self._profiles.find("account", str(spec.account_id))
        with trace("account.drop", "删除这台电脑上的登录", trace_id=command.trace_id,
                   workspace_id=command.workspace_id, refs={"account_id": spec.account_id}):  # fmt: skip
            if home is not None and being_moved(home):
                for name in movable.files:
                    (home / OWN / SET_ASIDE / name).unlink(missing_ok=True)
                (home / OWN / SET_ASIDE).rmdir()
                self._profiles.forget_identity(home)
        reply({"ok": True})

    def back(self, command: Command, reply: Reply) -> None:
        spec = PackSpec.model_validate(command.payload)
        _, movable = self._movable(spec.provider)
        home = self._profiles.find("account", str(spec.account_id))
        with trace("account.put_back", "把登录放回原处", trace_id=command.trace_id,
                   workspace_id=command.workspace_id, refs={"account_id": spec.account_id}):  # fmt: skip
            if home is not None and being_moved(home):
                self._put_back(home, movable)
        reply({"ok": True})

    @staticmethod
    def _put_back(home: Path, movable: Movable) -> None:
        aside = home / OWN / SET_ASIDE
        for name in movable.files:
            # One that is there again was made by signing in anew, and is the better one.
            if _present(aside / name) and not _present(home / name):
                os.replace(aside / name, home / name)
            (aside / name).unlink(missing_ok=True)
        aside.rmdir()

    # ------------------------------------------------------------ on the computer it comes to

    def key(self, command: Command, reply: Reply) -> None:
        """A key for each sign-in that is about to come. Whoever carries them can seal for this computer,
        and nobody else can open it."""
        numbers = KeySpec.model_validate(command.payload).numbers
        reply(
            {"ok": True, "keys": {str(n): base64.b64encode(self._offers.offer(n)).decode() for n in numbers}}
        )

    def unpack(self, command: Command, reply: Reply) -> None:
        spec = UnpackSpec.model_validate(command.payload)
        provider, movable = self._movable(spec.account.provider)
        refs = {"account_id": spec.account.id}
        with (
            trace("account.unpack", "放好搬来的登录", trace_id=command.trace_id,
                  workspace_id=command.workspace_id, refs=refs) as t,
            hiding(spec.account.api_key),
        ):  # fmt: skip
            t.step("unseal", "解密")
            person, files = _open(spec, self._offers, provider, movable)
            home = self._profiles.get("account", str(spec.account.id), provider.id)
            if self._supervisor.in_use(home):
                raise ToolFailed(reason("account_in_use"))
            if any(_present(home / name) for name in movable.files):
                raise ToolFailed(reason("move_signed_in_here"))
            t.step("write", "写进这个账号自己的文件夹")
            try:
                for name, data in files.items():
                    write_atomic(home / name, data, mode=0o600)
                t.step("who_now", "问官方程序现在登录的是谁")
                with self._preparer.calling(spec, in_use=self._supervisor.in_use) as call:
                    assert provider.isolation is not None  # noqa: S101 - _movable checked it
                    identity = provider.isolation.identity(call)
                if identity is None:
                    raise ToolFailed(reason("move_not_accepted", tool=provider.descriptor.name))
                if person and identity.key and not who.same(identity.key, person):
                    raise ToolFailed(reason("move_other_person"))
            except BaseException:
                for name in files:
                    (home / name).unlink(missing_ok=True)
                raise
            self._profiles.remember_identity(home, identity)
        reply({"ok": True, "identity": identity.model_dump(mode="json")})

    # ------------------------------------------------------------ both

    def _movable(self, provider_id: str) -> tuple[Provider, Movable]:
        provider = self._preparer.provider(provider_id)
        if provider.movable is None:
            raise ToolFailed(reason("move_not_offered", tool=provider.descriptor.name))
        return provider, provider.movable

    def _home(self, account_id: uuid.UUID) -> Path:
        home = self._profiles.find("account", str(account_id))
        if home is None:
            raise ToolFailed(reason("sign_in_missing"))
        return home


def _present(path: Path) -> bool:
    return path.is_file() and not is_link(path)


def _read(path: Path) -> str:
    if path.stat().st_size > MAX_FILE:
        raise ToolFailed(reason("move_too_large"))
    return base64.b64encode(path.read_bytes()).decode()


def _key(text: str) -> bytes:
    key = base64.b64decode(text, validate=True)
    if len(key) != 32:
        raise ValueError("a key of another length")
    return key


def _open(
    spec: UnpackSpec, offers: Offers, provider: Provider, movable: Movable
) -> tuple[str | None, dict[str, bytes]]:
    """Who was signed in, and the files, by the names this version knows: another name could write
    anywhere."""
    try:
        key = base64.b64decode(spec.key, validate=True)
        private = offers.open(spec.number, key, about(provider.id, spec.account.id))
        text = unseal(private, base64.b64decode(spec.sealed, validate=True))
        packed = _Packed.model_validate(json.loads(text))
        files = {name: base64.b64decode(data, validate=True) for name, data in packed.files.items()}
    except (BundleError, NotForUs, ValidationError, binascii.Error, ValueError):
        raise ToolFailed(reason("move_unreadable")) from None
    known = packed.version == 1 and packed.provider == provider.id and files.keys() <= set(movable.files)
    if not known or not files or any(len(data) > MAX_FILE for data in files.values()):
        raise ToolFailed(reason("move_unreadable"))
    return packed.person, files
