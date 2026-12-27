"""ChatGPT, OpenAI's chat site."""

from ..common.chat_site import APPLE, GOOGLE, MICROSOFT, chat_site

PROVIDER = chat_site(
    id="chatgpt",
    name="ChatGPT",
    vendor_id="openai",
    order=400,
    url="https://chatgpt.com/",
    hosts=("chatgpt.com", "chat.openai.com", "oaiusercontent.com"),
    sign_in_hosts=("auth.openai.com", "auth0.openai.com", *GOOGLE, *APPLE, *MICROSOFT),
    signed_out=("chatgpt.com/auth/*",),
)
