"""A made-up chat site as a provider, for tests of official pages. Real sites are never opened."""

from thingprism.integrations.providers.base import Provider
from thingprism.integrations.providers.common.chat_site import chat_site
from thingprism.integrations.providers.muse.quota import NEAR, parse_quota

FAKE: Provider = chat_site(
    id="fake_chat",
    name="Fake Chat",
    vendor_id="custom",
    order=999,
    url="http://chat.fake.test/",
    hosts=("chat.fake.test",),
    sign_in_hosts=("auth.fake.test",),
    quota_near=NEAR,
    parse_quota=parse_quota,
)
