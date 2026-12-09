from pydantic import BaseModel

from thingprism.modules.identity.schemas import NewUser, OAuthProviderOut, RegistrationSettings


class NewUserIn(NewUser):
    is_superadmin: bool = False


class SystemOut(BaseModel):
    """Installation-wide sign-in settings. Mail and providers come from the deployment's environment."""

    registration: RegistrationSettings
    mail_configured: bool
    """``THINGPRISM_SMTP_HOST`` is set; registration needs it to send codes."""
    mail_sender: str | None
    providers: list[OAuthProviderOut]
    """Sign-in providers enabled with ``THINGPRISM_GOOGLE_*`` / ``THINGPRISM_GITHUB_*``."""
    public_url: str | None


class MailTestOut(BaseModel):
    to: str
