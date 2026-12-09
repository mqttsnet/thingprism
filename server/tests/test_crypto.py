import os
from pathlib import Path

import pytest
from pydantic import SecretStr

from thingprism.core.config import Settings
from thingprism.core.crypto import SecretBox, SecretUnreadable, key_hint


def test_sealed_values_open_only_with_the_same_key_and_context() -> None:
    box = SecretBox(b"one secret key for the tests")
    token = box.seal("sk-synthetic-7890", context="ai_provider:a")

    assert "sk-live" not in token
    assert box.open(token, context="ai_provider:a") == "sk-synthetic-7890"
    assert box.seal("same", context="x") != box.seal("same", context="x")  # fresh data key and nonce

    with pytest.raises(SecretUnreadable):
        box.open(token, context="ai_provider:b")  # copied to another row
    with pytest.raises(SecretUnreadable):
        SecretBox(b"another secret key, rotated").open(token, context="ai_provider:a")
    tampered = token[:-6] + ("A" if token[-6] != "A" else "B") + token[-5:]
    with pytest.raises(SecretUnreadable):
        box.open(tampered, context="ai_provider:a")
    with pytest.raises(SecretUnreadable):
        box.open("not a token", context="ai_provider:a")


def test_key_hint_shows_only_the_end() -> None:
    assert key_hint("sk-abcdefgh1234") == "…1234"
    assert key_hint("short") == "…"


def test_secret_key_from_environment_file_or_generated(tmp_path: Path) -> None:
    assert Settings(data_dir=tmp_path, secret_key=SecretStr(" env-secret-key-1234 ")).load_secret_key() == (
        b"env-secret-key-1234"
    )

    secret_file = tmp_path / "secret"
    secret_file.write_text("file-secret-key-5678\n")
    assert (
        Settings(data_dir=tmp_path, secret_key_file=secret_file).load_secret_key() == b"file-secret-key-5678"
    )

    generated = Settings(data_dir=tmp_path).load_secret_key()
    path = tmp_path / "secret-key"
    assert len(generated) >= 32
    assert os.stat(path).st_mode & 0o777 == 0o600
    assert Settings(data_dir=tmp_path).load_secret_key() == generated  # stable across restarts
    # Empty variables (``${THINGPRISM_SECRET_KEY:-}`` in compose) count as unset.
    assert Settings(data_dir=tmp_path, secret_key="", secret_key_file=" ").load_secret_key() == generated  # type: ignore[arg-type]

    with pytest.raises(ValueError, match="at least 16"):
        Settings(data_dir=tmp_path, secret_key=SecretStr("too-short")).load_secret_key()
