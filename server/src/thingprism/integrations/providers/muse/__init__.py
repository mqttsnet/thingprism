"""Muse, Meta's chat site."""

from ..common.chat_site import APPLE, GOOGLE, chat_site
from .quota import NEAR, parse_quota

PROVIDER = chat_site(
    id="muse",
    name="Muse",
    vendor_id="meta",
    order=405,
    url="https://muse.ai/",
    hosts=("muse.ai", "meta.ai"),
    sign_in_hosts=(
        "auth.meta.com",
        "accounts.meta.com",
        "accountscenter.meta.com",
        "facebook.com",
        "instagram.com",
        *GOOGLE,
        *APPLE,
    ),
    signed_out=("muse.ai/login*", "muse.ai/auth*", "muse.ai/signin*", "muse.ai/sign-in*", "meta.ai/login*"),
    quota_near=NEAR,
    parse_quota=parse_quota,
)
