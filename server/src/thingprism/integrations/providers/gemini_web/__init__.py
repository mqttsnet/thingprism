"""Gemini, Google's chat site."""

from ..common.chat_site import GOOGLE, chat_site

PROVIDER = chat_site(
    id="gemini_web",
    name="Gemini",
    vendor_id="google",
    order=420,
    url="https://gemini.google.com/app",
    hosts=("gemini.google.com",),
    sign_in_hosts=GOOGLE,
)
