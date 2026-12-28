"""GitHub Copilot's chat page."""

from ..common.chat_site import chat_site

PROVIDER = chat_site(
    id="copilot_web",
    name="Copilot",
    vendor_id="github",
    order=440,
    url="https://github.com/copilot",
    hosts=("github.com", "githubcopilot.com"),
    signed_out=("github.com/login*", "github.com/session*"),
)
