"""What a web site would see of an environment, read on a page of our own.

The same browser, switches and way out as for a page of the account, with an empty profile that is
deleted afterwards: nothing of the account is opened, and a running window is not disturbed. The only
stranger that is asked is the address service of the settings, through the environment.

The values of the graphics hardware and the canvas are those of this computer, the same for all of its
accounts. They are read so that two computers can be compared. Nothing sets them.
"""

import contextlib
import hashlib
import json
import tempfile
import time
from pathlib import Path
from typing import Any

from thingprism.core.db import utcnow
from thingprism.integrations.environment import chromium
from thingprism.integrations.providers.base import Machine, ToolFailed
from thingprism.integrations.providers.common.files import write_json
from thingprism.integrations.proxies import Family, Relay, can_tell
from thingprism.integrations.proxies.exit import read_exit

from ..this_computer import describe_os
from . import browsers
from .pipe import PipeClosed, PipedBrowser
from .reasons import reason
from .spec import Check, Seen

SECONDS = 75.0
"""For all of it, the start of the browser on a busy computer included."""
PART_SECONDS = 8.0
EXIT_SECONDS = 15.0

REGION = """(() => {
  const dates = Intl.DateTimeFormat().resolvedOptions();
  return { timezone: dates.timeZone, locale: navigator.language, dates: dates.locale };
})()"""

WEBRTC = """(async () => {
  // true: no way out was found. false: one was. null: it did not say in time, which is not a "no".
  if (!window.RTCPeerConnection) return true;
  const peer = new RTCPeerConnection();
  try {
    const found = new Promise((done) => {
      peer.onicecandidate = ({ candidate }) => {
        if (!candidate) done(true); else if (candidate.candidate) done(false);
      };
      setTimeout(() => done(null), 5000);
    });
    peer.createDataChannel('check');
    await Promise.race([peer.createOffer().then((offer) => peer.setLocalDescription(offer)), found]);
    return await found;
  } catch { return null; } finally { peer.close(); }
})()"""

PICTURE = """(() => {
  const canvas = document.createElement('canvas');
  canvas.width = 260; canvas.height = 60;
  const pen = canvas.getContext('2d');
  pen.textBaseline = 'top'; pen.font = '16px Arial';
  pen.fillStyle = '#f60'; pen.fillRect(100, 5, 80, 30);
  pen.fillStyle = '#069'; pen.fillText('ThingPrism 环境 \\u{1F30D}', 4, 14);
  pen.fillStyle = 'rgba(102, 200, 0, 0.7)'; pen.fillText('ThingPrism 环境 \\u{1F30D}', 6, 18);
  return canvas.toDataURL();
})()"""

GRAPHICS = """(() => {
  const gl = document.createElement('canvas').getContext('webgl');
  if (!gl) return null;
  const names = gl.getExtension('WEBGL_debug_renderer_info');
  const traits = [
    ...['VERSION', 'SHADING_LANGUAGE_VERSION', 'MAX_TEXTURE_SIZE', 'MAX_RENDERBUFFER_SIZE',
        'MAX_VERTEX_ATTRIBS', 'MAX_VARYING_VECTORS', 'MAX_FRAGMENT_UNIFORM_VECTORS',
        'ALIASED_LINE_WIDTH_RANGE', 'ALIASED_POINT_SIZE_RANGE'].map((n) => String(gl.getParameter(gl[n]))),
    ...(gl.getSupportedExtensions() || []).slice().sort(),
  ];
  return { renderer: names ? String(gl.getParameter(names.UNMASKED_RENDERER_WEBGL)) : null,
           traits: traits.join('|') };
})()"""
TEXT = "document.readyState === 'complete' ? (document.querySelector('pre') || document.body).innerText : ''"


def check(spec: Check, machine: Machine, folder: Path) -> Seen:
    """``folder``: a private one for the empty profile. Raises ``ToolFailed`` with the reason."""
    browser = browsers.find(machine)
    if browser is None:
        raise ToolFailed(reason("browser_missing"))
    if machine.system == "windows":
        raise ToolFailed(reason("check_not_here"))
    family, relay = Family(), None
    if spec.proxy is not None:
        if not can_tell():
            raise ToolFailed(reason("relay_owner_unknown"))
        relay = Relay(spec.proxy.endpoint(), secret=False, family=family)
    try:
        with tempfile.TemporaryDirectory(prefix="check-", dir=folder, ignore_cleanup_errors=True) as profile:
            file = Path(profile) / "Default" / "Preferences"
            file.parent.mkdir()
            write_json(file, chromium.preferences({}, spec.settings))
            args = chromium.arguments(
                spec.url,
                Path(profile),
                machine.system,
                spec.settings,
                locale=spec.locale,
                relay=relay.server if relay else None,
            )
            env = {**machine.environ, **chromium.environment(machine.system, spec.timezone, spec.locale)}
            with PipedBrowser(browser.executable, args, env, SECONDS) as running:
                family.adopt(running.pid)
                return _look(running, spec)
    except (PipeClosed, LookupError, OSError) as exc:
        raise ToolFailed(reason("check_failed")) from exc
    finally:
        if relay is not None:
            relay.close()


def _look(running: PipedBrowser, spec: Check) -> Seen:
    product = str(running.call("Browser.getVersion").get("product") or "")
    page = running.page()
    region = running.evaluate(page, REGION)
    webrtc = _part(running, page, WEBRTC)
    exit_ip = _exit(running, page, spec.exit_url) if spec.exit_url else None
    # Drawing waits for the graphics card. Without one it can hold up the whole page, and no script in the
    # page could end that. So it comes last, on our own page again, and is given up from out here.
    if spec.exit_url:
        with contextlib.suppress(PipeClosed):
            running.call("Page.navigate", page, url=spec.url)
    picture, graphics = _part(running, page, PICTURE), _part(running, page, GRAPHICS) or {}
    return Seen(
        exit_ip=exit_ip,
        timezone=region["timezone"],
        locale=region["locale"],
        dates=region["dates"],
        webrtc=webrtc,
        system=describe_os(),
        browser=_name(product),
        webgl_renderer=(graphics.get("renderer") or "")[:200] or None,
        webgl_hash=_short(graphics.get("traits")),
        canvas_hash=_short(picture),
        at=utcnow(),
    )


def _part(running: PipedBrowser, page: str, script: str) -> Any:
    """One thing a site could read. What does not come in time is unknown, and the rest counts."""
    try:
        return running.evaluate(page, script, PART_SECONDS)
    except PipeClosed:
        return None


def _exit(running: PipedBrowser, page: str, url: str) -> str | None:
    """The address the service sees. When it does not answer, the exit stays unknown and the rest counts."""
    until = time.monotonic() + EXIT_SECONDS
    if running.call("Page.navigate", page, url=url).get("errorText"):
        return None
    while time.monotonic() < until:
        with contextlib.suppress(PipeClosed):  # between two pages there is nothing to ask
            text: Any = running.evaluate(page, TEXT)
            if text:
                with contextlib.suppress(ValueError):
                    return read_exit(json.loads(text)).ip
                return None
        time.sleep(0.2)
    return None


def _name(product: str) -> str:
    """``HeadlessChrome/159.0.8154.113`` is Chrome 159."""
    name, _, version = product.partition("/")
    return f"{name.removeprefix('Headless')} {version.split('.')[0]}".strip()[:80]


def _short(value: str | None) -> str | None:
    return hashlib.sha256(value.encode()).hexdigest()[:8].upper() if value else None
