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

SECONDS = 45.0
EXIT_SECONDS = 15.0

LOOK = """(async () => {
  const candidates = [];
  try {
    const peer = new RTCPeerConnection();
    peer.createDataChannel('check');
    peer.onicecandidate = (e) => { if (e.candidate && e.candidate.candidate) candidates.push(1); };
    await peer.setLocalDescription(await peer.createOffer());
    await new Promise((done) => setTimeout(done, 1200));
    peer.close();
  } catch { candidates.push(0); }
  const canvas = document.createElement('canvas');
  canvas.width = 260; canvas.height = 60;
  const pen = canvas.getContext('2d');
  pen.textBaseline = 'top'; pen.font = '16px Arial';
  pen.fillStyle = '#f60'; pen.fillRect(100, 5, 80, 30);
  pen.fillStyle = '#069'; pen.fillText('ThingPrism 环境 \\u{1F30D}', 4, 14);
  pen.fillStyle = 'rgba(102, 200, 0, 0.7)'; pen.fillText('ThingPrism 环境 \\u{1F30D}', 6, 18);
  const gl = document.createElement('canvas').getContext('webgl');
  const names = gl && gl.getExtension('WEBGL_debug_renderer_info');
  const traits = gl ? [
    ...['VERSION', 'SHADING_LANGUAGE_VERSION', 'MAX_TEXTURE_SIZE', 'MAX_RENDERBUFFER_SIZE',
        'MAX_VERTEX_ATTRIBS', 'MAX_VARYING_VECTORS', 'MAX_FRAGMENT_UNIFORM_VECTORS',
        'ALIASED_LINE_WIDTH_RANGE', 'ALIASED_POINT_SIZE_RANGE'].map((n) => String(gl.getParameter(gl[n]))),
    ...(gl.getSupportedExtensions() || []).slice().sort(),
  ] : [];
  const dates = Intl.DateTimeFormat().resolvedOptions();
  return {
    timezone: dates.timeZone, locale: navigator.language, dates: dates.locale, candidates: candidates.length,
    renderer: names ? String(gl.getParameter(names.UNMASKED_RENDERER_WEBGL)) : null,
    webgl: gl ? traits.join('|') : null, canvas: canvas.toDataURL(),
  };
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
    said = running.evaluate(page, LOOK)
    return Seen(
        exit_ip=_exit(running, page, spec.exit_url) if spec.exit_url else None,
        timezone=said["timezone"],
        locale=said["locale"],
        dates=said["dates"],
        webrtc=said["candidates"] == 0,
        system=describe_os(),
        browser=_name(product),
        webgl_renderer=(said["renderer"] or "")[:200] or None,
        webgl_hash=_short(said["webgl"]),
        canvas_hash=_short(said["canvas"]),
        at=utcnow(),
    )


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
