from pydantic import BaseModel

from thingprism.modules.identity.schemas import (
    NewUser,
    OAuthProviderOut,
    PlatformRole,
    RegistrationSettings,
    UserSummary,
)
from thingprism.modules.workspace.schemas import WorkspaceOut


class NewUserIn(NewUser):
    platform_role: PlatformRole = PlatformRole.USER
    """Super admins only may give another role."""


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


class MailTestOut(BaseModel):
    to: str
