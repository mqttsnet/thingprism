"""Sending email over SMTP: the server's only way to send mail.

Two kinds of server use it. A workspace admin sets one for invitations and notifications (host, port,
encryption, sign-in, sender); whoever deploys ThingPrism may set one with ``THINGPRISM_SMTP_*`` for
sign-up codes and super admin test mail (``SmtpMailer``). Errors come back as
``MailError`` with a message the admin can act on: most mailbox providers want an app password
(授权码) rather than the login password, and 465/587 each go with one kind of encryption.
"""

import smtplib
import socket
import ssl
from collections.abc import Sequence
from dataclasses import dataclass, field
from email.message import EmailMessage
from email.utils import formataddr, formatdate, make_msgid
from typing import Any, Literal, Protocol

from thingprism.core.reasons import reason, register_reasons
from thingprism.integrations.web import AddressRefused, AddressRule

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


register_reasons(
    {
        "mail_auth_failed": (
            "邮件服务拒绝了用户名或密码。很多邮箱要用授权码，而不是登录密码",
            "The mail server refused the user name or password. Many providers want an app "
            "password here, not the one for signing in",
        ),
        "mail_recipient_refused": (
            "邮件服务拒收这个收件地址",
            "The mail server does not accept this recipient",
        ),
        "mail_sender_refused": (
            "邮件服务不允许用这个发件地址发信，发件地址通常要和登录账号一致",
            "The mail server does not let this sender address send; usually it has to be the one "
            "that signs in",
        ),
        "mail_tls_unsupported": (
            "邮件服务不支持 STARTTLS，换成 SSL 或不加密再试",
            "The mail server does not support STARTTLS. Try SSL or no encryption",
        ),
        "mail_disconnected": (
            "邮件服务断开了连接，检查端口和加密方式是否对应（465 一般用 SSL，587 用 STARTTLS）",
            "The mail server closed the connection. Check that port and encryption fit (465 mostly "
            "SSL, 587 STARTTLS)",
        ),
        "mail_tls_failed": (
            "加密连接失败，检查端口和加密方式是否对应（465 一般用 SSL，587 用 STARTTLS）",
            "The encrypted connection failed. Check that port and encryption fit (465 mostly SSL, "
            "587 STARTTLS)",
        ),
        "mail_timeout": (
            "连接邮件服务超时，检查地址、端口和网络",
            "The mail server did not answer in time. Check address, port and network",
        ),
        "mail_unavailable": (
            "无法连接邮件服务，检查地址和端口",
            "The mail server cannot be reached. Check address and port",
        ),
        "mail_not_allowed": (
            "这台服务器不允许连接这个地址的邮件服务",
            "This server may not connect to a mail server at that address",
        ),
        "mail_smtp_error": (
            "邮件服务返回错误 {number}",
            "The mail server answered with error {number}",
        ),
        "mail_send_failed": (
            "邮件没有发出去",
            "The mail could not be sent",
        ),
    }
)


class MailError(Exception):
    """Why a mail was not sent. ``reason`` is what an admin can act on, ``detail`` what the server said."""

    def __init__(self, code: str, detail: str = "", **params: int) -> None:
        self.code = code
        self.reason = reason(f"mail_{code}", **params)
        self.message = self.reason.text
        self.detail = detail
        super().__init__(self.message)


class Mailer(Protocol):
    def send(self, mail: Mail) -> None: ...


@dataclass(frozen=True)
class SmtpMailer:
    """The installation's own mail server, set with ``THINGPRISM_SMTP_*``."""

    server: Server

    def send(self, mail: Mail) -> None:
        send(self.server, mail)


def _head(text: str) -> str:
    """One line for the head of a mail: names people choose go into it, and a line break would end it."""
    return " ".join("".join(c if c.isprintable() else " " for c in text).split())


def build(server: Server, mail: Mail) -> EmailMessage:
    message = EmailMessage()
    name, address = _head(server.from_name), _head(server.from_address)
    message["From"] = formataddr((name, address)) if name else address
    message["To"] = _head(mail.to)
    message["Subject"] = _head(mail.subject)
    message["Date"] = formatdate(usegmt=True)
    message["Message-ID"] = make_msgid(domain=server.from_address.rpartition("@")[2] or None)
    message.set_content(mail.text)
    if mail.html:
        message.add_alternative(mail.html, subtype="html")
    return message


def send(server: Server, mail: Mail, *, rule: AddressRule | None = None, timeout: float = TIMEOUT) -> None:
    """Deliver one message. Raises ``MailError``. ``rule``: for a server somebody has typed in."""
    message = build(server, mail)
    try:
        with _connected(server, rule, timeout) as client:
            client.ehlo()
            if server.security == "starttls":
                client.starttls(context=ssl.create_default_context())
                client.ehlo()
            if server.username:
                client.login(server.username, server.password or "")
            client.send_message(message)
    except AddressRefused as exc:
        raise MailError("unavailable" if exc.code == "address_unknown" else "not_allowed") from None
    except smtplib.SMTPAuthenticationError as exc:
        raise MailError("auth_failed", _reply(exc)) from None
    except smtplib.SMTPRecipientsRefused as exc:
        raise MailError("recipient_refused", str(exc.recipients)[:300]) from None
    except smtplib.SMTPSenderRefused as exc:
        raise MailError("sender_refused", _reply(exc)) from None
    except smtplib.SMTPNotSupportedError:
        raise MailError("tls_unsupported") from None
    except smtplib.SMTPServerDisconnected as exc:
        raise MailError(
            "disconnected",
            str(exc),
        ) from None
    except smtplib.SMTPResponseException as exc:
        raise MailError("smtp_error", _reply(exc), number=exc.smtp_code) from None
    except smtplib.SMTPException as exc:
        raise MailError("send_failed", str(exc)[:300]) from None
    except ssl.SSLError as exc:
        raise MailError(
            "tls_failed",
            str(exc),
        ) from None
    except TimeoutError:
        raise MailError("timeout") from None
    except OSError as exc:
        raise MailError("unavailable", str(exc)) from None


def _connected(server: Server, rule: AddressRule | None, timeout: float) -> smtplib.SMTP:
    context = ssl.create_default_context()
    if rule is None:
        if server.security == "ssl":
            return smtplib.SMTP_SSL(server.host, server.port, timeout=timeout, context=context)
        return smtplib.SMTP(server.host, server.port, timeout=timeout)
    addresses = rule.addresses(server.host, server.port)
    if server.security == "ssl":
        return _CheckedSSL(addresses, server.host, server.port, timeout=timeout, context=context)
    return _Checked(addresses, server.host, server.port, timeout=timeout)


class _Checked(smtplib.SMTP):
    """Connects to the addresses that were checked: asking for the name once more could give others. The
    certificate still has to be the name's."""

    def __init__(self, addresses: Sequence[str], host: str, port: int, **more: Any) -> None:
        self._addresses = addresses
        super().__init__(host, port, **more)

    def _get_socket(self, host: str, port: int, timeout: float) -> socket.socket:
        failed: OSError = OSError("no address")
        for address in self._addresses:
            try:
                return socket.create_connection((address, port), timeout)
            except OSError as exc:
                failed = exc
        raise failed


class _CheckedSSL(_Checked, smtplib.SMTP_SSL):
    def _get_socket(self, host: str, port: int, timeout: float) -> socket.socket:
        plain = super()._get_socket(host, port, timeout)
        return self.context.wrap_socket(plain, server_hostname=host)


def _reply(exc: smtplib.SMTPResponseException) -> str:
    error = exc.smtp_error
    text = error.decode(errors="replace") if isinstance(error, bytes) else str(error)
    return f"{exc.smtp_code} {text}"[:300]
