"""What is running, written down, so that it is found again after ThingPrism restarts."""

import contextlib
import threading
import uuid
from datetime import datetime
from pathlib import Path

from pydantic import BaseModel, ValidationError

from thingprism.integrations.providers.base import Activity, OpenMode
from thingprism.integrations.providers.common.files import write_atomic

from ..protocol import LaunchSpec, RunState
from .process import ProcessId
from .relays import RelayId


class Record(BaseModel):
    """One open window. Holds no secret: the proxy's password and the API key are left out."""

    instance_id: uuid.UUID
    run_id: uuid.UUID
    account_id: uuid.UUID
    provider: str
    open_mode: OpenMode
    program: str
    home: str
    """The account's directory, or the tool's original one."""
    managed: bool
    """Whether ``home`` is an account's directory of ours."""
    share: list[str]
    user_data: str | None = None
    original_space: bool = False
    working_dir: str
    process: ProcessId
    relay: RelayId | None = None
    screen: bool = False
    """It runs in a terminal of ours and can be seen and used from elsewhere (``runner.screens``)."""
    started_at: datetime
    resumed: str | None = None
    conversation_id: str | None = None
    activity: Activity = Activity.UNKNOWN
    verified: bool = False
    signing_in: bool = False
    """A new space whose sign-in is still going on. Meanwhile no other window of the app is opened."""
    trace_id: str | None = None
    spec: LaunchSpec
    """How it was started, without secrets."""

    def state(self, kind: str = "running", **more: object) -> RunState:
        return RunState.model_validate(
            {
                "instance_id": self.instance_id,
                "run_id": self.run_id,
                "account_id": self.account_id,
                "state": kind,
                "pid": self.process.pid,
                "process_started_at": self.process.started,
                "started_at": self.started_at,
                "working_dir": self.working_dir,
                "screen": self.screen,
                "conversation_id": self.conversation_id,
                "activity": self.activity,
                "verified": self.verified,
            }
            | more
        )


def without_secrets(spec: LaunchSpec) -> LaunchSpec:
    account = spec.account.model_copy(update={"api_key": None})
    service = spec.service.model_copy(update={"api_key": ""}) if spec.service is not None else None
    return spec.model_copy(update={"account": account, "proxy": None, "service": service})


class Records:
    """The records of all open windows: in memory, and one file each in ``run/``."""

    def __init__(self, folder: Path) -> None:
        self._folder = folder
        self._lock = threading.Lock()
        self._records: dict[uuid.UUID, Record] = {}
        for path in sorted(folder.glob("*.run.json")):
            with contextlib.suppress(OSError, ValidationError):
                record = Record.model_validate_json(path.read_bytes())
                self._records[record.instance_id] = record

    def _path(self, instance_id: uuid.UUID) -> Path:
        return self._folder / f"{instance_id}.run.json"

    def get(self, instance_id: uuid.UUID) -> Record | None:
        with self._lock:
            return self._records.get(instance_id)

    def all(self) -> list[Record]:
        with self._lock:
            return list(self._records.values())

    def put(self, record: Record) -> None:
        with self._lock:
            self._records[record.instance_id] = record
            write_atomic(self._path(record.instance_id), record.model_dump_json().encode(), mode=0o600)

    def drop(self, record: Record) -> None:
        """Forget a window, unless another start has taken its place."""
        with self._lock:
            current = self._records.get(record.instance_id)
            if current is not None and current.run_id == record.run_id:
                del self._records[record.instance_id]
                self._path(record.instance_id).unlink(missing_ok=True)
