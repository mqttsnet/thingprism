"""Mails in the reader's language (modules/notifications/letters.py)."""

import uuid
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from thingprism.core.reasons import in_language, name_in, reason
from thingprism.core.schemas import Reason
from thingprism.modules.notifications import letters
from thingprism.modules.workspace.schemas import ROLE_LABELS, Role


def event(title: Reason | None, detail: Reason | None = None, link: str = "") -> letters.Event:
    return letters.Event("存下来的标题", title, "", detail, link)


def digest(
    language: str, *events: letters.Event, more: int = 0, site: str = "https://tp.example.com"
) -> letters.Letter:
    where: Any = {"site": site, "workspace_id": uuid.UUID(int=1), "workspace": "Shop", "user": "Lee"}
    return letters.digest(language, **where, events=events, more=more)


def has_chinese(text: str) -> bool:
    return any("\u4e00" <= c <= "\u9fff" or c in "，。：「」" for c in text)


def test_both_languages_have_the_same_texts() -> None:
    chinese, english = letters._TEXTS[letters.CHINESE], letters._TEXTS[letters.ENGLISH]
    assert chinese.keys() == english.keys()
    for key, text in english.items():
        assert not has_chinese(text), key
    assert letters._ENGLISH_ROLES.keys() == ROLE_LABELS.keys()


def test_a_digest_is_written_in_the_readers_language() -> None:
    low = event(
        reason("note_quota_low", name="work", left=9),
        reason("low_week", left=9, limit=15),
        link="/w/1/accounts",
    )
    back = event(reason("note_back_at", at="2026-12-27T06:20:00+00:00"))

    english = digest(letters.ENGLISH, low, back, more=2)
    chinese = digest(letters.CHINESE, low, back, more=2)

    assert english.subject == "[Shop] 4 things need your attention"
    assert "“work” has 9% left" in english.text and "9% of this week's limit left" in english.text
    assert not has_chinese(english.text) and not has_chinese(english.html)
    assert chinese.subject == "[Shop] 4 件事需要你留意"
    assert "「work」只剩 9%" in chinese.text
    for letter in (english, chinese):
        assert "2026-12-27 06:20 UTC" in letter.text, "a mail has no reader's clock"
        assert "https://tp.example.com/w/1/accounts" in letter.text
        assert "/settings/notifications" in letter.text


def test_one_event_is_its_own_subject_and_old_ones_keep_their_text() -> None:
    assert digest(letters.ENGLISH, event(None)).subject == "[Shop] 存下来的标题"
    gone = Reason(code="no_longer_known", text="旧版本写下的原因")
    assert digest(letters.ENGLISH, event(gone)).subject == "[Shop] 旧版本写下的原因"
    less = Reason(code="low_week", text="本周额度低", params={"left": 9})
    assert in_language(less, "en") == in_language(less, "zh-CN") == "本周额度低"


def test_without_an_address_there_are_no_links() -> None:
    letter = digest(letters.ENGLISH, event(reason("note_update", version="0.1.0"), link="/x"), site="")
    assert "http" not in letter.text and "<a " not in letter.html


@pytest.mark.parametrize("language", [letters.CHINESE, letters.ENGLISH])
def test_what_users_wrote_is_escaped(language: str) -> None:
    bad = '<script>alert("x")</script>'
    link = "https://tp.example.com/invite/abc"
    written = [
        letters.test(language, user=bad, workspace=bad),
        letters.invitation(language, inviter=bad, workspace=bad, role=Role.MEMBER, link=link, days=7),
        letters.digest(
            language,
            site="https://tp.example.com",
            workspace_id=1,
            workspace=bad,
            user=bad,
            events=[event(reason("note_quota_low", name=bad, left=1), link='/"><script>')],
            more=0,
        ),
    ]
    for letter in written:
        assert "<script" not in letter.html and "&lt;script&gt;" in letter.html
        assert bad in letter.text


def test_an_english_user_gets_an_english_mail(app: FastAPI, client: TestClient, workspace_id: str) -> None:
    from .test_notifications import MAIL

    client.patch("/api/auth/me", json={"language": "en"})
    client.put(f"/api/workspaces/{workspace_id}/mail", json=MAIL)
    body = {"role": "viewer", "email": "new@example.com", "send_email": True}
    created = client.post(f"/api/workspaces/{workspace_id}/invitations", json=body)
    assert created.status_code == 201, created.text
    [queued] = client.get(f"/api/workspaces/{workspace_id}/mail/outbox").json()
    assert "invites you to the ThingPrism workspace" in queued["subject"]


def test_a_computer_nobody_has_named_is_called_by_a_word_of_the_readers_language() -> None:
    assert name_in("Codex · @this_server", "zh-CN") == "Codex · 这台服务器"
    assert name_in("Codex · @this_server", "en") == "Codex · This server"
    assert [name_in(name, "en") for name in ("me@this_server", "@home", "Desk")] == [
        "me@this_server",
        "@home",
        "Desk",
    ]
