"""Muse, Meta's chat site."""

from ..common.chat_site import chat_site
from .quota import NEAR, parse_quota

PROVIDER = chat_site(
    id="muse",
    name="Muse",
    vendor_id="meta",
    order=405,
    url="https://muse.ai/",
    hosts=("muse.ai",),
    sign_in_hosts=("auth.meta.com", "accountscenter.meta.com", "www.facebook.com", "www.instagram.com"),
    signed_out=("muse.ai/login*",),
    quota_near=NEAR,
    parse_quota=parse_quota,
)
