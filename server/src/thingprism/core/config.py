"""Runtime settings, read from ``THINGPRISM_*`` environment variables."""

import logging
import os
import secrets
import time
from functools import cached_property
from pathlib import Path
from typing import Literal, Self
from urllib.parse import urlsplit

from pydantic import Field, SecretStr, ValidationInfo, field_validator, model_validator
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

    forwarded_allow_ips: str = "127.0.0.1"
    """Proxies whose ``X-Forwarded-For`` and ``X-Forwarded-Proto`` are believed (comma-separated
    addresses or networks, ``*`` for any). Behind nginx on the Docker host, set the Docker network
    here; otherwise the security log records the proxy's address and per-address sign-in limits
    count every visitor as one."""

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

    scheduler_lease_seconds: float = Field(default=30, ge=1)
    """Team mode with several API processes: the background work (mail, AI tasks, the sweeper,
    official publishing, this server's runner) runs in the one holding the scheduler lease, which
    renews it every sixth of this time; the others look as often. When the holder stops cleanly,
    another takes over at its next look; when it crashes, once this long has passed since its last
    renewal."""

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

    deployment: Literal["docker", "desktop", "source"] = "source"
    """How this server was installed, which decides how an update is applied. The published Docker
    image sets ``docker`` and the desktop app ``desktop``; a source checkout, run directly or built
    into an image with ``make image``, is ``source`` (updated with ``make update``)."""

    update_check: bool = True
    """Look for new ThingPrism releases. Super admins choose how often in 设置 → 关于与诊断;
    ``false`` turns checking off for everyone, the 检查更新 button included, so the server never
    contacts GitHub (for networks without internet access)."""

    update_url: str = "https://api.github.com/repos/mqttsnet/thingprism/releases"
    """Releases API the update check reads. A mirror that returns the same JSON can be set here."""

    secret_key: SecretStr | None = None
    """Encrypts stored credentials such as model API keys. At least 16 characters; keep it stable."""

    secret_key_file: Path | None = None
    """File holding the secret key (e.g. a Docker secret). Used when ``secret_key`` is unset."""

    public_url: str | None = None
    """Address people open ThingPrism at, e.g. ``https://thingprism.example.com``. Sign-in with
    Google or GitHub returns to ``<public_url>/api/auth/oauth/<provider>/callback``. Unset, the
    address is taken from each request, which is wrong behind a proxy that terminates HTTPS."""

    google_client_id: str | None = None
    google_client_secret: SecretStr | None = None
    """An OAuth client of type "Web application" from the Google Cloud console. Both set: the
    login page offers "使用 Google 登录"."""

    github_client_id: str | None = None
    github_client_secret: SecretStr | None = None
    """A GitHub OAuth app (or GitHub App). Both set: the login page offers "使用 GitHub 登录"."""

    github_url: str | None = None
    """GitHub Enterprise Server address, e.g. ``https://github.example.com``. Unset: github.com."""

    smtp_host: str | None = None
    """Mail server for verification codes. Unset: registration by email cannot be turned on."""
    smtp_port: int = 587
    smtp_security: Literal["starttls", "ssl", "none"] = "starttls"
    """``starttls`` (usually port 587), ``ssl`` (implicit TLS, usually 465), or ``none`` for a
    relay on the local network."""
    smtp_username: str | None = None
    smtp_password: SecretStr | None = None
    mail_from: str | None = None
    """Sender, e.g. ``ThingPrism <noreply@example.com>``. Defaults to ``smtp_username``."""

    @field_validator(
        "secret_key",
        "secret_key_file",
        "public_url",
        "google_client_id",
        "google_client_secret",
        "github_client_id",
        "github_client_secret",
        "github_url",
        "smtp_host",
        "smtp_username",
        "smtp_password",
        "mail_from",
        mode="before",
    )
    @classmethod
    def _empty_is_unset(cls, value: object) -> object:
        # Compose files pass ``${THINGPRISM_SECRET_KEY:-}``: an empty variable means "not set".
        return None if isinstance(value, str) and not value.strip() else value

    @field_validator("public_url", "github_url")
    @classmethod
    def _base_address(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip().rstrip("/")
        parts = urlsplit(value)
        if parts.scheme not in {"http", "https"} or not parts.netloc or parts.query or parts.fragment:
            raise ValueError("must be an http(s) address such as https://thingprism.example.com")
        return value

    @field_validator("smtp_port", "smtp_security", mode="before")
    @classmethod
    def _empty_is_default(cls, value: object, info: ValidationInfo) -> object:
        if isinstance(value, str) and not value.strip():
            return cls.model_fields[info.field_name or ""].default
        return value

    @model_validator(mode="after")
    def _mail_sender(self) -> Self:
        if self.smtp_host and not (self.mail_from or self.smtp_username):
            raise ValueError(
                "Set THINGPRISM_MAIL_FROM (or THINGPRISM_SMTP_USERNAME) when THINGPRISM_SMTP_HOST is set"
            )
        return self

    @model_validator(mode="after")
    def _oauth_pairs(self) -> Self:
        for name in ("google", "github"):
            has_id = getattr(self, f"{name}_client_id") is not None
            has_secret = getattr(self, f"{name}_client_secret") is not None
            if has_id != has_secret:
                upper = name.upper()
                raise ValueError(
                    f"Set both THINGPRISM_{upper}_CLIENT_ID and THINGPRISM_{upper}_CLIENT_SECRET, or neither"
                )
        return self

    @cached_property
    def resolved_database_url(self) -> str:
        if self.database_url:
            return self.database_url
        return f"sqlite:///{(self.data_dir / 'thingprism.db').resolve()}"

    @property
    def is_sqlite(self) -> bool:
        return self.resolved_database_url.startswith("sqlite")

    @property
    def build(self) -> str:
        """Version and commit, recorded with the migrations this build applies."""
        from thingprism import __version__

        return f"{__version__}, commit {self.commit}"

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
                try:
                    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
                except FileExistsError:
                    pass  # a replica starting at the same time on the same volume made it
                else:
                    with os.fdopen(fd, "w") as out:
                        out.write(secrets.token_urlsafe(48) + "\n")
                    log.warning("Generated a secret key in %s. Back it up with the data volume.", path)
            value = path.read_text().strip()
            for _ in range(20):  # still being written by that replica
                if value:
                    break
                time.sleep(0.1)
                value = path.read_text().strip()
            source = str(path)
        if len(value) < MIN_SECRET_LENGTH:
            raise ValueError(f"The secret key from {source} must be at least {MIN_SECRET_LENGTH} characters")
        return value.encode()
