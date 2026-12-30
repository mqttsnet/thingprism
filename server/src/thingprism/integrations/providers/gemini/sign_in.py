"""API-key verification for Gemini CLI; Google OAuth per account uses ``LoginMethod.APP``."""

from collections.abc import Mapping

from ..base import SignInRequest, SignInRun
from ..common.key_check import KeySignIn

MODELS = "https://generativelanguage.googleapis.com/v1beta/models"


class GeminiSignIn:
    exclusive = ""

    def start(self, request: SignInRequest) -> SignInRun:
        return KeySignIn(request, MODELS, _key_headers, "Google")


def _key_headers(key: str) -> Mapping[str, str]:
    return {"x-goog-api-key": key}
