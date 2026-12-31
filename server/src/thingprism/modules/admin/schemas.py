from datetime import datetime

from pydantic import BaseModel, Field

from thingprism.modules.identity.schemas import (
    NewPerson,
    OAuthProviderOut,
    PlatformRole,
    RegistrationSettings,
    UserSummary,
)
from thingprism.modules.vault.schemas import VaultStorage
from thingprism.modules.workspace.schemas import WorkspaceOut


class NewUserIn(NewPerson):
    password: str | None = Field(default=None, min_length=10, max_length=256)
    """Super admins only, since whoever knows it can sign in as this person. Without one the person gets a
    link by mail and chooses it themselves."""
    platform_role: PlatformRole = PlatformRole.USER
    """Super admins only may give another role."""


class PasswordLinkSent(BaseModel):
    expires_at: datetime


class AdminUser(UserSummary):
    workspaces: list[WorkspaceOut]
    """Workspaces the user belongs to, with their role there."""


class AdminUserPage(BaseModel):
    items: list[AdminUser]
    total: int
    pending: int
    """Sign-ups waiting for approval, whatever the filter."""


class SystemOut(BaseModel):
    """Installation-wide sign-in settings. Mail and providers come from the deployment's environment."""

    registration: RegistrationSettings
    mail_configured: bool
    """``THINGPRISM_SMTP_HOST`` is set; email verification needs it."""
    mail_sender: str | None
    providers: list[OAuthProviderOut]
    """Sign-in providers enabled with ``THINGPRISM_GOOGLE_*`` / ``THINGPRISM_GITHUB_*``."""
    public_url: str | None
    sync: VaultStorage
    """What people's computers keep here, locked."""


class MailTestOut(BaseModel):
    to: str
