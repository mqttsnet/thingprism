"""Grok's chat site."""

from ..common.chat_site import APPLE, GOOGLE, chat_site

PROVIDER = chat_site(
    id="grok_web",
    name="Grok",
    vendor_id="xai",
    order=430,
    url="https://grok.com/",
    hosts=("grok.com",),
    # As xAI names them in its documentation, with the services it lets people sign in with.
    sign_in_hosts=("accounts.x.ai", "auth.x.ai", "accounts.spacex.ai", "x.com", *GOOGLE, *APPLE),
    signed_out=("grok.com/sign-in*",),
)
