# Stand-in creator sites

Test pages for the publishing adapters (`server/src/thingprism/integrations/platforms`). They
have the fields, labels and buttons the adapters look for and nothing else: no names, logos,
styles or code from any real platform. See the docstring in `server.py` for the control API.

- Server tests start it in a thread (`server/tests/test_runner.py`).
- Browser tests run it as the `mock-platforms` container on the stack's network (`e2e/run.sh`),
  and point ThingPrism at it with `THINGPRISM_PLATFORM_ORIGINS`.

`official.py` stands in for the official APIs of the overseas platforms
(`server/src/thingprism/integrations/official`): authorization, publishing and, for YouTube and
Bluesky, reading post metrics. `POST /_mock/official/stats` sets the numbers a post reports. Server
tests call it in-process (`server/tests/test_official.py`, `test_metrics.py`); browser tests reach it
through `THINGPRISM_OFFICIAL_ORIGINS`.

When a platform changes its page and an adapter is updated, update these pages in the same change.
