"""Model services: four protocols, each translated into the others, and what to know of a vendor.

- ``conversation``: a request and an answer independent of any protocol.
- ``chat``, ``responses``, ``messages``, ``generate``: the translators (OpenAI Chat Completions, OpenAI
  Responses, Anthropic Messages, Google's generateContent).
- ``upstream``: what a vendor's folder says about its service. Nothing here names a vendor.
- ``exchange``: one request to one account, streamed or whole.
- ``accounts``: is this key good, which models does it have.

Only this package talks to model services, and only with API keys.
"""

from .accounts import InvalidBaseURL, check_key, normalize_base_url
from .errors import RequestError, UpstreamFailure
from .exchange import Answer, MediaAnswer, Outcome, Target, count_tokens, send, send_endpoint
from .forms import Part, field_of, read_form
from .shapes import PROTOCOLS, Protocol
from .upstream import KINDS, Kind, Model, Upstream

__all__ = [
    "KINDS",
    "PROTOCOLS",
    "Answer",
    "InvalidBaseURL",
    "Kind",
    "MediaAnswer",
    "Model",
    "Outcome",
    "Part",
    "Protocol",
    "RequestError",
    "Target",
    "Upstream",
    "UpstreamFailure",
    "check_key",
    "count_tokens",
    "field_of",
    "normalize_base_url",
    "read_form",
    "send",
    "send_endpoint",
]
