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

`/selfcheck` is an environment self-check page, and the server answers STUN on its own port over
UDP and can be a SOCKS5 proxy with a password (`--socks-port`); `server/tests/test_browser.py`
uses them to check that an environment's browser stays behind its proxy and away from the
runner's machine.

Each editor has a 封面 area (an image input, then 封面已上传 or, in the `upload-fails` mode,
封面上传失败) and its publish options as named radio groups (谁可以看, 保存权限, 作品声明 and so on,
per platform in `SETTINGS` in `static/mock.js`). What was chosen is sent with the post as `cover`
and `settings`, so tests can check what the adapter set. The 快手 page has no AI declaration on
purpose: the adapter must hand that to a person instead of guessing.

In the `page-changed` mode a site's upload input no longer says which files it takes, the way a
redesign breaks what an adapter looks for: the adapter must report a page change (`PageChanged`)
rather than hand the page to a person, and nothing must be sent.

When a platform changes its page and an adapter is updated, update these pages in the same change.
