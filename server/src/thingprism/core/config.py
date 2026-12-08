"""Runtime settings, read from ``THINGPRISM_*`` environment variables."""

from functools import cached_property
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="THINGPRISM_", env_file=".env", extra="ignore")

    data_dir: Path = Path("./.data")
    """Root for the SQLite database, blobs, browser environments and backups."""

    database_url: str | None = None
    """SQLAlchemy URL. Defaults to SQLite inside ``data_dir``; use ``postgresql+psycopg://`` for team mode."""

    host: str = "127.0.0.1"
    port: int = 8736

    web_dist: Path | None = None
    """Built SPA (``apps/web/dist``). When set and present, the API also serves the web app."""

    cookie_secure: bool = False
    """Mark session cookies ``Secure``. Enable when serving over HTTPS."""

    session_days: int = 30

    setup_token: str | None = None
    """Token required to create the first admin. Generated into ``data_dir/setup-token`` when unset."""

    max_upload_mb: int = 512
    """Largest single asset upload, in MiB."""

    auto_migrate: bool = True
    """Apply pending migrations (with a SQLite backup first) when the server starts."""

    commit: str = "unknown"
    """Git commit baked into the image at build time."""

    @cached_property
    def resolved_database_url(self) -> str:
        if self.database_url:
            return self.database_url
        return f"sqlite:///{(self.data_dir / 'thingprism.db').resolve()}"

    @property
    def is_sqlite(self) -> bool:
        return self.resolved_database_url.startswith("sqlite")

    def ensure_data_dir(self) -> None:
        self.data_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
