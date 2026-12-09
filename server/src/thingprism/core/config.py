"""Runtime settings, read from ``THINGPRISM_*`` environment variables."""

import logging
import os
import secrets
from functools import cached_property
from pathlib import Path

from pydantic import SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

log = logging.getLogger("thingprism")
MIN_SECRET_LENGTH = 16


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

    embedded_runner: bool = True
    """Run a runner inside the server process, so a personal install publishes without extra setup."""

    runner_max_browsers: int = 3
    """Browser environments a runner keeps open at the same time."""

    notify_delay_seconds: float = 120
    """How long a member's notifications wait before going out together in one mail."""

    login_check_lead_hours: float = 2
    """Check the login of accounts with a post scheduled within this many hours, so an expired login
    shows while there is time to log in again. Accounts checked or logged in within 6 hours are
    skipped. 0 turns the checks off."""

    proxy_check_url: str = "https://ipinfo.io/json"
    """IP information service used to check proxy exits (JSON with ``ip``, ``city``, ``region``,
    ``country``)."""

    platform_origins: str | None = None
    """Testing only: JSON object mapping platform IDs to the origin of a stand-in site
    (``tools/mock-platforms``). Never set this in production."""
    official_origins: str | None = None
    """Testing only: JSON object mapping official-API platform IDs (``instagram``, ``x``, …) to the
    base URL of a stand-in API (``tools/mock-platforms``). Never set this in production."""

    secret_key: SecretStr | None = None
    """Encrypts stored credentials such as model API keys. At least 16 characters; keep it stable."""

    secret_key_file: Path | None = None
    """File holding the secret key (e.g. a Docker secret). Used when ``secret_key`` is unset."""

    @field_validator("secret_key", "secret_key_file", mode="before")
    @classmethod
    def _empty_is_unset(cls, value: object) -> object:
        # Compose files pass ``${THINGPRISM_SECRET_KEY:-}``: an empty variable means "not set".
        return None if isinstance(value, str) and not value.strip() else value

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

    def load_secret_key(self) -> bytes:
        """The secret key: ``THINGPRISM_SECRET_KEY``, else ``THINGPRISM_SECRET_KEY_FILE``.

        Without either, a key is generated once into ``data_dir/secret-key`` (mode 0600). That is
        convenient for a personal install but keeps the key next to the data; containers should
        inject it from the environment or a mounted secret file.
        """
        if self.secret_key is not None:
            value = self.secret_key.get_secret_value().strip()
            source = "THINGPRISM_SECRET_KEY"
        elif self.secret_key_file is not None:
            value = self.secret_key_file.read_text().strip()
            source = str(self.secret_key_file)
        else:
            path = self.data_dir / "secret-key"
            if not path.exists():
                fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
                with os.fdopen(fd, "w") as out:
                    out.write(secrets.token_urlsafe(48) + "\n")
                log.warning("Generated a secret key in %s. Back it up with the data volume.", path)
            value = path.read_text().strip()
            source = str(path)
        if len(value) < MIN_SECRET_LENGTH:
            raise ValueError(f"The secret key from {source} must be at least {MIN_SECRET_LENGTH} characters")
        return value.encode()
