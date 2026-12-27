"""Claude's chat site."""

from ..common.chat_site import APPLE, GOOGLE, chat_site

PROVIDER = chat_site(
    id="claude_web",
    name="Claude",
    vendor_id="anthropic",
    order=410,
    url="https://claude.ai/",
    hosts=("claude.ai", "claude.com"),
    sign_in_hosts=(*GOOGLE, *APPLE),
    signed_out=("claude.ai/login*", "claude.ai/magic-link*"),
)
