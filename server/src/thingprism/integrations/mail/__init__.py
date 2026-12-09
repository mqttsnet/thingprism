"""Sending email (verification codes, test messages) over SMTP.

The server is set by whoever deploys ThingPrism (``THINGPRISM_SMTP_*``); users never supply an
address here. Bodies are plain text, encoded quoted-printable so they pass any relay.
"""

import smtplib
import ssl
from dataclasses import dataclass, field
from email.message import EmailMessage
from email.utils import formatdate, make_msgid, parseaddr
from typing import Literal, Protocol

TIMEOUT = 15.0
Security = Literal["starttls", "ssl", "none"]


@dataclass(frozen=True, slots=True)
class Message:
    to: str
    subject: str
    text: str


class MailError(Exception):
    def __init__(self, code: Literal["refused", "unavailable"], detail: str = "") -> None:
        super().__init__(code)
        self.code = code
        """``refused``: the server rejected the login, sender or recipient. ``unavailable``: no connection."""
        self.detail = detail[:300]


class Mailer(Protocol):
    def send(self, message: Message) -> None: ...


@dataclass(frozen=True, slots=True)
class SmtpMailer:
    host: str
    port: int
    sender: str
    security: Security = "starttls"
    username: str | None = None
    password: str | None = field(default=None, repr=False)

    def send(self, message: Message) -> None:
        email = EmailMessage()
        email["From"] = self.sender
        email["To"] = message.to
        email["Subject"] = message.subject
        email["Date"] = formatdate(usegmt=True)
        domain = parseaddr(self.sender)[1].rpartition("@")[2] or None
        email["Message-ID"] = make_msgid(domain=domain)
        email.set_content(message.text, cte="quoted-printable")
        try:
            if self.security == "ssl":
                smtp = smtplib.SMTP_SSL(
                    self.host, self.port, timeout=TIMEOUT, context=ssl.create_default_context()
                )
            else:
                smtp = smtplib.SMTP(self.host, self.port, timeout=TIMEOUT)
            with smtp:
                if self.security == "starttls":
                    smtp.starttls(context=ssl.create_default_context())
                if self.username:
                    smtp.login(self.username, self.password or "")
                smtp.send_message(email)
        except (
            smtplib.SMTPAuthenticationError,
            smtplib.SMTPRecipientsRefused,
            smtplib.SMTPSenderRefused,
        ) as exc:
            raise MailError("refused", f"{type(exc).__name__}: {exc}") from None
        except (smtplib.SMTPException, OSError) as exc:
            raise MailError("unavailable", f"{type(exc).__name__}: {exc}") from None
