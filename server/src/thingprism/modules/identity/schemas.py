import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from thingprism.integrations.oauth import OAuthProvider


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    email: str
    display_name: str


class LoginIn(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=1, max_length=256)


class NewUser(BaseModel):
    email: str = Field(min_length=3, max_length=254, pattern=r"^[^@\s]+@[^@\s]+$")
    display_name: str = Field(min_length=1, max_length=80)
    password: str = Field(min_length=10, max_length=256)


class OAuthProviderOut(BaseModel):
    """A sign-in provider the deployment has configured."""

    id: OAuthProvider
    name: str


class OAuthStartIn(BaseModel):
    redirect: str | None = Field(default=None, max_length=2048)
    """Path to open afterwards, e.g. ``/w/<id>/works``. Anything but a path on this site is ignored."""
    link: bool = False
    """Bind the account to the signed-in user instead of signing in."""


class OAuthStartOut(BaseModel):
    url: str
    """The provider's page; the browser goes there next."""


class IdentityOut(BaseModel):
    """A Google or GitHub account linked to the current user."""

    model_config = ConfigDict(from_attributes=True)

    provider: OAuthProvider
    label: str
    created_at: datetime
    last_used_at: datetime | None
