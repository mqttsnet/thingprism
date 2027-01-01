"""Keeps the vendors' model lists up to date, in the background and when a page asks for them."""

import asyncio
import logging
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta

from sqlalchemy.orm import Session, sessionmaker

from thingprism.core.crypto import SecretBox
from thingprism.core.db import utcnow
from thingprism.core.errors import AppError
from thingprism.integrations.llm import Model, UpstreamFailure
from thingprism.integrations.llm.exchange import list_models
from thingprism.modules.workspace import service as workspace
from thingprism.modules.workspace.schemas import Feature

from . import apps, catalog, records, routing
from .serving import Gateway

log = logging.getLogger("thingprism.gateway")

EVERY = 300.0
START_DELAY = 30.0
PRUNE_EVERY = timedelta(hours=1)


class ModelLists:
    def __init__(
        self,
        factory: sessionmaker[Session],
        box: SecretBox,
        gateway: Gateway,
        *,
        every: float = EVERY,
        start_delay: float = START_DELAY,
    ) -> None:
        self._factory = factory
        self._box = box
        self._gateway = gateway
        self._every = every
        self._start_delay = start_delay
        self._stop = threading.Event()
        self._busy = threading.Lock()
        self._pruned = utcnow() - PRUNE_EVERY
        self._since = utcnow()

    def start(self) -> None:
        self._stop.clear()
        threading.Thread(target=self._loop, name="gateway-models", daemon=True).start()

    def stop(self) -> None:
        self._stop.set()

    def refresh_soon(self, workspace_id: uuid.UUID) -> None:
        """Read what is missing or old, without keeping the page waiting."""
        threading.Thread(
            target=self.refresh, args=(workspace_id,), name="gateway-models", daemon=True
        ).start()

    def refresh(self, workspace_id: uuid.UUID) -> None:
        if not self._busy.acquire(blocking=False):
            return  # it is being done
        try:
            with self._factory() as session:
                due = catalog.outdated(session, utcnow(), workspace_id, since=self._since)
            if due:
                with ThreadPoolExecutor(4, thread_name_prefix="gateway-models") as pool:
                    list(pool.map(lambda account_id: self._one(workspace_id, account_id), due))
        except Exception:
            log.exception("the model lists could not be read")
        finally:
            self._busy.release()

    def refresh_now(self, workspace_id: uuid.UUID) -> int:
        """Immediately refresh model catalogs for every API key account in ``workspace_id``."""
        with self._busy:
            with self._factory() as session:
                due = catalog.all_api_account_ids(session, workspace_id)
            if due:
                with ThreadPoolExecutor(4, thread_name_prefix="gateway-models") as pool:
                    list(pool.map(lambda account_id: self._one(workspace_id, account_id), due))
            return len(due)

    def _one(self, workspace_id: uuid.UUID, account_id: uuid.UUID) -> None:
        found = self._ask(workspace_id, account_id)
        with self._factory.begin() as session:
            catalog.store_list(session, workspace_id, account_id, found)

    def _ask(self, workspace_id: uuid.UUID, account_id: uuid.UUID) -> list[Model] | UpstreamFailure:
        try:
            with self._factory() as session:
                route = routing.target_of(session, self._box, workspace_id, account_id)
            data = asyncio.run(self._list(route))
        except UpstreamFailure as exc:
            return exc
        except AppError:  # its key or its proxy cannot be used now
            return UpstreamFailure("proxy_down")
        vendor = route.target.vendor
        return vendor.read_models(data) + vendor.read_others(data)

    async def _list(self, route: routing.Route) -> object:
        async with self._gateway.new_client(route.proxy) as client:
            return await list_models(client, route.target)

    def _loop(self) -> None:
        delay = self._start_delay
        while not self._stop.wait(delay):
            delay = self._every
            try:
                self.round()
            except Exception:
                log.exception("a round of the gateway's housekeeping failed")

    def round(self) -> None:
        """Nobody has asked for this, so it asks a vendor for nothing but its list of models. An account that
        rests is left alone until its time is over: whether it answers again only a question to a model would
        tell, which costs tokens. People can try it (``Gateway.try_out``) or end the rest themselves."""
        with self._factory() as session:
            places = [
                id for id in workspace.workspace_ids(session)
                if workspace.has_feature(session, id, Feature.GATEWAY)
            ]  # fmt: skip
        for place in places:
            self.refresh(place)
        now = utcnow()
        if now - self._pruned > PRUNE_EVERY:
            self._pruned = now
            with self._factory.begin() as session:
                records.forget_old(session, now)
                apps.forget_revoked(session, now)
