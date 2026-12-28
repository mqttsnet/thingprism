"""Perplexity: answers from the web."""

from ..common.chat_site import APPLE, GOOGLE, chat_site

PROVIDER = chat_site(
    id="perplexity",
    name="Perplexity",
    vendor_id="perplexity",
    order=450,
    url="https://www.perplexity.ai/",
    hosts=("perplexity.ai",),
    sign_in_hosts=(*GOOGLE, *APPLE),
)
