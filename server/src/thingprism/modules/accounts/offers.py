"""An API key that a web page offers with a link (``thingprism://add?…``, docs/add-link.md).

Anybody can write such a link, so this only says what adding it would mean: whose service it is, where the key
would go, and whether it is there already. Nothing is kept and nothing is sent. The person sees the host and
adds the key like any other, or does not.
"""

from urllib.parse import urlsplit

from sqlalchemy.orm import Session

from thingprism.core.crypto import SecretBox
from thingprism.core.errors import AppError
from thingprism.core.reasons import reason, register_reasons
from thingprism.core.redact import hiding
from thingprism.integrations.providers.base import ProviderKind
from thingprism.integrations.providers.registry import registry
from thingprism.integrations.web import AddressRefused, AddressRule
from thingprism.modules.workspace.service import WorkspaceContext

from . import service
from .from_cc_switch import host_of, whose
from .schemas import KeyOfferIn, KeyOfferOut

register_reasons(
    {
        "offer_no_https": "链接里的地址不能用，要完整的 https:// 地址",
        "offer_not_public": "链接里的地址在内网，网页不能添加这样的地址。"
        "确实要用的话，请自己在「添加账号」里填",
    }
)

PUBLIC = AddressRule(own_network=False)
"""A page has no business with this installation's own network, whatever its owner may reach there."""


def read(session: Session, ctx: WorkspaceContext, data: KeyOfferIn, box: SecretBox) -> KeyOfferOut:
    address = service.address(data.address)
    parts = urlsplit(address or "")
    if address is None or parts.scheme != "https" or not parts.hostname:
        raise AppError.because(reason("offer_no_https"))
    _require_public(parts.hostname, parts.port or 443)
    provider, base_url = whose(address, "chat" if data.format == "auto" else data.format)
    host = host_of(provider, base_url)
    with hiding(data.api_key):
        known = _known(session, ctx, box, data.api_key, host)
    takes = provider.options_model.model_json_schema()["properties"] if provider.options_model else {}
    speaks = data.format in takes.get("speaks", {}).get("enum", ())
    return KeyOfferOut(
        provider=provider.id,
        base_url=base_url,
        host=host,
        options={"speaks": data.format} if speaks else {},
        known=known,
    )


def _require_public(host: str, port: int) -> None:
    try:
        PUBLIC.addresses(host, port)
    except AddressRefused as exc:
        if exc.code != "address_unknown":  # the test of the key says that better, and may have a proxy
            raise AppError.because(reason("offer_not_public")) from None


def _known(session: Session, ctx: WorkspaceContext, box: SecretBox, key: str, host: str) -> str | None:
    """What the account is called that has this key for this host."""
    for row in service.every_login(session, ctx):
        found = registry.get(row.provider)
        if row.kind != ProviderKind.API or found is None or host_of(found, row.base_url) != host:
            continue
        try:
            if service.secret(session, box, row.id) == key:
                return row.name
        except AppError:  # it cannot be opened any more
            continue
    return None
