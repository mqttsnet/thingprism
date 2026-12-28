"""A mailer that keeps what it sends, and notifications with any words."""

import re
from dataclasses import dataclass, field

from thingprism.core.reasons import reason, register_reasons
from thingprism.core.schemas import Reason
from thingprism.integrations.mail import Mail, MailError

register_reasons({"test_note": "{text}"})


def note(text: str) -> Reason:
    """A notification with any words, for tests that are not about the words."""
    return reason("test_note", text=text)


@dataclass
class FakeMailer:
    sent: list[Mail] = field(default_factory=list)
    fail: MailError | None = None

    def send(self, message: Mail) -> None:
        if self.fail is not None:
            raise self.fail
        self.sent.append(message)

    def code_for(self, email: str) -> str:
        """The six-digit code in the latest message to ``email``."""
        message = next(m for m in reversed(self.sent) if m.to == email)
        found = re.search(r"\b(\d{6})\b", message.text)
        assert found, message.text
        return found.group(1)
