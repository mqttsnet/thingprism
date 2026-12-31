"""API-key verification for DeepSeek Harness; isolated in-app login uses ``LoginMethod.APP``."""

from collections.abc import Mapping

from ..base import SignInRequest, SignInRun
from ..common.key_check import KeySignIn

MODELS = "https://api.deepseek.com/v1/models"


class DeepSeekDshSignIn:
    exclusive = ""

    def start(self, request: SignInRequest) -> SignInRun:
        return KeySignIn(request, MODELS, _key_headers, "DeepSeek")


def _key_headers(key: str) -> Mapping[str, str]:
    return {"Authorization": f"Bearer {key}"}
