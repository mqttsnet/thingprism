"""Sending email over SMTP: the server's only way to send mail.

Two kinds of server use it. A workspace admin sets one for invitations and notifications (host, port,
encryption, sign-in, sender); whoever deploys ThingPrism may set one with ``THINGPRISM_SMTP_*`` for
sign-up codes and super admin test mail (``SmtpMailer``). Errors come back as
``MailError`` with a message the admin can act on: most mailbox providers want an app password
(授权码) rather than the login password, and 465/587 each go with one kind of encryption.
"""

import smtplib
import ssl
from dataclasses import dataclass, field
from email.message import EmailMessage
from email.utils import formataddr, formatdate, make_msgid
from typing import Literal, Protocol

Security = Literal["none", "starttls", "ssl"]

TIMEOUT = 20.0


@dataclass(frozen=True)
class Server:
    host: str
    port: int
    security: Security
    username: str
    password: str | None = field(repr=False)
    from_address: str
    from_name: str = ""


@dataclass(frozen=True)
class Mail:
    to: str
    subject: str
    text: str
    html: str | None = None


class MailError(Exception):
    def __init__(self, code: str, message: str, detail: str = "") -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.detail = detail


class Mailer(Protocol):
    def send(self, mail: Mail) -> None: ...


@dataclass(frozen=True)
class SmtpMailer:
    """The installation's own mail server, set with ``THINGPRISM_SMTP_*``."""

    server: Server

    def send(self, mail: Mail) -> None:
        send(self.server, mail)


def build(server: Server, mail: Mail) -> EmailMessage:
    message = EmailMessage()
    message["From"] = (
        formataddr((server.from_name, server.from_address)) if server.from_name else server.from_address
    )
    message["To"] = mail.to
    message["Subject"] = mail.subject
    message["Date"] = formatdate(usegmt=True)
    message["Message-ID"] = make_msgid(domain=server.from_address.rpartition("@")[2] or None)
    message.set_content(mail.text)
    if mail.html:
        message.add_alternative(mail.html, subtype="html")
    return message


def send(server: Server, mail: Mail, *, timeout: float = TIMEOUT) -> None:
    """Deliver one message. Raises ``MailError``."""
    message = build(server, mail)
    try:
        if server.security == "ssl":
            client: smtplib.SMTP = smtplib.SMTP_SSL(
                server.host, server.port, timeout=timeout, context=ssl.create_default_context()
            )
        else:
            client = smtplib.SMTP(server.host, server.port, timeout=timeout)
        with client:
            client.ehlo()
            if server.security == "starttls":
                client.starttls(context=ssl.create_default_context())
                client.ehlo()
            if server.username:
                client.login(server.username, server.password or "")
            client.send_message(message)
    except smtplib.SMTPAuthenticationError as exc:
        raise MailError(
            "auth_failed", "邮件服务拒绝了用户名或密码。很多邮箱要用授权码，而不是登录密码", _reply(exc)
        ) from None
    except smtplib.SMTPRecipientsRefused as exc:
        raise MailError("recipient_refused", "邮件服务拒收这个收件地址", str(exc.recipients)[:300]) from None
    except smtplib.SMTPSenderRefused as exc:
        raise MailError(
            "sender_refused", "邮件服务不允许用这个发件地址发信，发件地址通常要和登录账号一致", _reply(exc)
        ) from None
    except smtplib.SMTPNotSupportedError:
        raise MailError("tls_unsupported", "邮件服务不支持 STARTTLS，换成 SSL 或不加密再试") from None
    except smtplib.SMTPServerDisconnected as exc:
        raise MailError(
            "disconnected",
            "邮件服务断开了连接，检查端口和加密方式是否对应（465 一般用 SSL，587 用 STARTTLS）",
            str(exc),
        ) from None
    except smtplib.SMTPResponseException as exc:
        raise MailError("smtp_error", f"邮件服务返回错误 {exc.smtp_code}", _reply(exc)) from None
    except smtplib.SMTPException as exc:
        raise MailError("smtp_error", "发送失败", str(exc)[:300]) from None
    except ssl.SSLError as exc:
        raise MailError(
            "tls_failed",
            "加密连接失败，检查端口和加密方式是否对应（465 一般用 SSL，587 用 STARTTLS）",
            str(exc),
        ) from None
    except TimeoutError:
        raise MailError("timeout", "连接邮件服务超时，检查地址、端口和网络") from None
    except OSError as exc:
        raise MailError("unavailable", "无法连接邮件服务，检查地址和端口", str(exc)) from None


def _reply(exc: smtplib.SMTPResponseException) -> str:
    error = exc.smtp_error
    text = error.decode(errors="replace") if isinstance(error, bytes) else str(error)
    return f"{exc.smtp_code} {text}"[:300]
