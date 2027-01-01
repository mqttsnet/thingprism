"""Routes of the box: the page's under ``/api/vault``, for whoever is signed in here, and the computers'
under ``/api/vault-computer``, each with the token it was given when it joined."""

import asyncio
import time
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Annotated

from fastapi import APIRouter, Depends, Header, Request, status
from fastapi.concurrency import run_in_threadpool
from sqlalchemy.orm import Session, sessionmaker

from thingprism.core.crypto import SecretBox
from thingprism.core.db import DB
from thingprism.core.errors import ERROR_RESPONSES, NotFound, TooManyRequests
from thingprism.core.ratelimit import RateLimit
from thingprism.core.security import current_client
from thingprism.core.site import address_of
from thingprism.modules.identity.service import CurrentUser, SuperAdmin
from thingprism.runner import keeping
from thingprism.runner.joining import Sealed

from . import service
from .models import SyncComputer
from .schemas import VaultAllowed, VaultLink, VaultLinkState, VaultOut, VaultStorage

BELL_SECONDS = 0.2

router = APIRouter(prefix="/api/vault", tags=["vault"], responses=ERROR_RESPONSES)
computers = APIRouter(prefix=keeping.PLACE, tags=["vault-computer"], responses=ERROR_RESPONSES)


def _box(request: Request) -> SecretBox:
    return request.app.state.secret_box


Box = Annotated[SecretBox, Depends(_box)]


# ------------------------------------------------------------------ the page


@router.get("", operation_id="getVault")
def get_vault(user: CurrentUser, session: DB) -> VaultOut:
    return service.own(session, user)


@router.post("/links", operation_id="beginVaultLink", status_code=status.HTTP_201_CREATED)
def begin_link(user: CurrentUser, session: DB, box: Box, request: Request) -> VaultLink:
    """For the first computer, or one that has the recovery code. It is shown now and never again."""
    return service.begin_link(session, user, box, address_of(request.app.state.settings, request))


@router.get("/links/{link_id}", operation_id="readVaultLink")
def read_link(link_id: uuid.UUID, user: CurrentUser, session: DB) -> VaultLinkState:
    return service.link_state(session, user, link_id)


@router.delete("", operation_id="eraseVault", status_code=status.HTTP_204_NO_CONTENT)
def erase_vault(user: CurrentUser, session: DB) -> None:
    """The box and the way to it. The lists on the computers stay as they are."""
    service.erase(session, user)


@router.put("/allowed", operation_id="allowSync")
def allow_sync(body: VaultAllowed, actor: SuperAdmin, session: DB) -> VaultStorage:
    """Whether this server keeps boxes. Switched off, those that are here stay, and nobody can fetch them."""
    service.allow(session, actor, body.allowed)
    return service.storage(session)


# ------------------------------------------------------------------ the computers


def current_computer(
    request: Request, session: DB, authorization: Annotated[str, Header()] = ""
) -> SyncComputer:
    sealed: uuid.UUID | None = getattr(request.state, "sealed_device", None)
    if sealed is not None:  # its messages have proven who it is
        found = service.by_number(session, sealed)
    else:
        scheme, _, token = authorization.partition(" ")
        found = service.by_token(session, token.strip()) if scheme.lower() == "bearer" else None
    if found is None:
        raise service.stranger()
    return found


Computer = Annotated[SyncComputer, Depends(current_computer)]


@computers.post("/look", operation_id="vaultLook")
def look(session: DB, box: Box, request: Request, data: keeping.VaultLook) -> Sealed:
    """Where a link leads. It can still be used afterwards."""
    with _counted(request):
        return service.look(session, box, data)


@computers.post("/join", operation_id="vaultJoin")
def join(session: DB, box: Box, request: Request, data: keeping.VaultJoin) -> Sealed:
    with _counted(request):
        return service.join(session, box, data)


@computers.post("/read", operation_id="vaultRead")
async def read(
    data: keeping.VaultRead, request: Request, authorization: Annotated[str, Header()] = ""
) -> keeping.VaultKept:
    """Long poll: returns as soon as there is another box, or after ``wait_seconds``. Waiting holds neither
    a thread nor a database connection."""
    factory: sessionmaker[Session] = request.app.state.session_factory

    def once() -> tuple[uuid.UUID, keeping.VaultKept]:
        with factory.begin() as session:
            computer = current_computer(request, session, authorization)
            return computer.user_id, service.read(session, computer, data.known)

    deadline = time.monotonic() + data.wait_seconds
    user_id, kept = await run_in_threadpool(once)
    while kept.number in (0, data.known) and time.monotonic() < deadline:
        rung = service.bell.count(user_id)
        user_id, kept = await run_in_threadpool(once)  # it may have come between the look and the count
        while kept.number in (0, data.known) and service.bell.count(user_id) == rung:
            if time.monotonic() >= deadline:
                return kept
            await asyncio.sleep(BELL_SECONDS)
    return kept


@computers.post("/write", operation_id="vaultWrite", status_code=status.HTTP_204_NO_CONTENT)
def write(computer: Computer, session: DB, request: Request, data: keeping.VaultWrite) -> None:
    taken: RateLimit = request.app.state.vault_writes
    tried: RateLimit = request.app.state.vault_tries
    who = str(computer.id)
    if wait := max(taken.wait(who), tried.wait(who)):
        raise TooManyRequests(
            "改得太频繁了，过一会儿再同步", code="vault_busy", details={"retry_after": wait}
        )
    tried.hit(who)
    service.write(session, computer, data)
    taken.hit(who)


@computers.post("/invite", operation_id="vaultInvite")
def invite(computer: Computer, session: DB, box: Box, data: keeping.VaultInvite) -> keeping.VaultInvited:
    return service.invite(session, box, computer, data)


@computers.post("/ask", operation_id="vaultAsk")
def ask(computer: Computer, session: DB, data: keeping.VaultLetter) -> keeping.VaultLetter:
    return keeping.VaultLetter(text=service.ask(session, computer, data.text))


@computers.post("/answer", operation_id="vaultAnswer")
def answer(computer: Computer, session: DB, data: keeping.VaultLetterTo) -> keeping.VaultLetter:
    return keeping.VaultLetter(text=service.answer(session, computer, data))


@computers.post("/again", operation_id="vaultAgain")
def again(computer: Computer, session: DB, box: Box, data: keeping.VaultAgain) -> keeping.VaultToken:
    return service.again(session, box, computer, data)


@computers.post("/remove", operation_id="vaultRemove", status_code=status.HTTP_204_NO_CONTENT)
def remove(computer: Computer, session: DB, data: keeping.VaultRemove) -> None:
    service.remove(session, computer, data.computer_id)


@computers.post("/leave", operation_id="vaultLeave", status_code=status.HTTP_204_NO_CONTENT)
def leave(computer: Computer, session: DB, data: keeping.VaultLeave) -> None:
    service.leave(session, computer, erase=data.erase)


@contextmanager
def _counted(request: Request) -> Iterator[None]:
    """Ten wrong codes per address, then a break. A code is long enough by itself; this keeps it quiet."""
    wrong: RateLimit = request.app.state.join_limit
    who = current_client().ip or ""
    if wait := wrong.wait(who):
        raise TooManyRequests("试得太多了，过几分钟再试", details={"retry_after": wait})
    try:
        yield
    except NotFound:
        wrong.hit(who)
        raise
