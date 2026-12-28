"""Generate the ThingPrism brand assets as plain SVG: mark, light/dark lockups, favicon, app icon.

The wordmark is set in Outfit (SIL Open Font License 1.1), instanced at one weight and converted to
outlines, so the SVGs need no font at render time. After changing the app icon, regenerate the
platform icons with `pnpm --filter @thingprism/desktop tauri icon src-tauri/icons/app-icon.svg`.

    docker run --rm -v "$PWD:/repo" -w /repo python:3.13-slim-bookworm \
      sh -c 'pip install -q fonttools uharfbuzz && python scripts/brand/generate.py'
"""

import io
import math
import os
import sys
import tempfile
import urllib.request
from pathlib import Path

import uharfbuzz as hb
from fontTools.pens.boundsPen import BoundsPen
from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.pens.transformPen import TransformPen
from fontTools.ttLib import TTFont
from fontTools.varLib.instancer import instantiateVariableFont

FONT_URL = "https://github.com/google/fonts/raw/main/ofl/outfit/Outfit%5Bwght%5D.ttf"
WEIGHT = int(sys.argv[1]) if len(sys.argv) > 1 else 600
REPO = Path(__file__).resolve().parents[2]

# Palette shared with the web UI theme (apps/web/src/app/theme.ts)
CORAL = "#F47C59"
CYAN = "#17CBD8"
INK = "#11142D"
# Light enters warm and leaves the prism cool: T is the beam going in, P the spectrum coming out.
T_STOPS = ("#FF8E69", "#C07BE0")
P_STOPS = ("#9A7DF2", "#12C6D6")
PRISM_STOPS = ("#FF9E7D", "#A98BF3", "#17CBD8")

# The two letters in a 93 x 64 box whose left edge is x = 14
LETTER_T = "M21 0H55a7 7 0 0 1 0 14H45V57a7 7 0 0 1-14 0V14H21a7 7 0 0 1 0-14Z"
LETTER_P = (
    "M66 7a7 7 0 0 1 7-7H86.5a20.5 20.5 0 0 1 0 41H80V57a7 7 0 0 1-14 0Z"
    "M80 14V27H86.5a6.5 6.5 0 0 0 0-13Z"
)
LETTERS_CENTRE = 60.5
STAR = "M0-10Q1.8-1.8 10 0Q1.8 1.8 0 10Q-1.8 1.8-10 0Q-1.8-1.8 0-10Z"
# Apex, base-right and base-left of the prism in a 128 x 128 box
PRISM = [(64.0, 8.0), (124.0, 116.0), (4.0, 116.0)]


def rounded_polygon(points: list[tuple[float, float]], r: float) -> str:
    def toward(a, b, dist):
        dx, dy = b[0] - a[0], b[1] - a[1]
        length = math.hypot(dx, dy)
        return a[0] + dx / length * dist, a[1] + dy / length * dist

    parts = []
    n = len(points)
    for i in range(n):
        prev, here, nxt = points[i - 1], points[i], points[(i + 1) % n]
        start, end = toward(here, prev, r), toward(here, nxt, r)
        parts.append(f"{'L' if i else 'M'}{start[0]:.2f} {start[1]:.2f}")
        parts.append(f"Q{here[0]:.2f} {here[1]:.2f} {end[0]:.2f} {end[1]:.2f}")
    return " ".join(parts) + "Z"


def gradient(uid: str, stops: tuple[str, ...], x1: float, y1: float, x2: float, y2: float) -> str:
    inner = "".join(
        f'<stop offset="{i / (len(stops) - 1):g}" stop-color="{c}"/>' for i, c in enumerate(stops)
    )
    return (
        f'<linearGradient id="{uid}" gradientUnits="userSpaceOnUse" '
        f'x1="{x1:g}" y1="{y1:g}" x2="{x2:g}" y2="{y2:g}">{inner}</linearGradient>'
    )


def letters(uid: str, scale: float, top: float) -> str:
    """The gradient TP, centred on x = 64."""
    return (
        f'<g transform="translate({64 - LETTERS_CENTRE * scale:.2f} {top:g}) scale({scale:g})">'
        f"{gradient(uid + '-t', T_STOPS, 14, 0, 60, 64)}{gradient(uid + '-p', P_STOPS, 66, 0, 107, 64)}"
        f'<path fill="url(#{uid}-t)" d="{LETTER_T}"/>'
        f'<path fill="url(#{uid}-p)" fill-rule="evenodd" d="{LETTER_P}"/></g>'
    )


def drawing(uid: str) -> str:
    """What is on the tile: a faint prism, the gradient TP and a star, in a 128 x 128 box."""
    return (
        f"{gradient(uid + '-g', PRISM_STOPS, 14, 8, 114, 116)}"
        f'<path fill="url(#{uid}-g)" fill-opacity=".13" d="{rounded_polygon(PRISM, 15)}"/>'
        f"{letters(uid, 0.98, 40)}"
        f'<path fill="{CYAN}" transform="translate(108 24) scale(.95)" d="{STAR}"/>'
    )


def mark_group(uid: str, transform: str = "", small: bool = False) -> str:
    """The mark in a 128 x 128 box: a white tile, a faint prism, the gradient TP and a star.

    ``small`` is for 16 to 32 pixels: larger letters and nothing else on the tile.
    """
    t = f' transform="{transform}"' if transform else ""
    tile = (
        '<rect width="128" height="128" rx="29" fill="#fff"/>'
        f'<rect x="1" y="1" width="126" height="126" rx="28" fill="none" stroke="{INK}" '
        'stroke-opacity=".08" stroke-width="2"/>'
    )
    if small:
        return f"<g{t}>{tile}{letters(uid, 1.16, 27)}</g>"
    return f"<g{t}>{tile}{drawing(uid)}</g>"


def tray_template() -> str:
    """macOS menu bar template: one colour, the system tints it for light and dark menu bars."""
    body = (
        f'<g fill="#000" transform="translate({64 - LETTERS_CENTRE * 1.3:.2f} 22) scale(1.3)">'
        f'<path d="{LETTER_T}"/><path fill-rule="evenodd" d="{LETTER_P}"/></g>'
    )
    return svg(128, 128, body, "ThingPrism")


def svg(width: float, height: float, body: str, title: str) -> str:
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width:.0f} {height:.0f}" '
        f'width="{width:.0f}" height="{height:.0f}" role="img" aria-label="{title}">'
        f"<title>{title}</title>{body}</svg>\n"
    )


def load_font() -> tuple[TTFont, bytes]:
    local = os.environ.get("THINGPRISM_BRAND_FONT")  # a local copy of the Outfit variable font
    cache = Path(local) if local else Path(tempfile.gettempdir()) / "thingprism-Outfit-VF.ttf"
    if not cache.exists():
        cache.write_bytes(urllib.request.urlopen(FONT_URL).read())
    font = instantiateVariableFont(TTFont(cache), {"wght": WEIGHT})
    buf = io.BytesIO()
    font.save(buf)
    return TTFont(io.BytesIO(buf.getvalue())), buf.getvalue()


def wordmark(text: str, split: int, size: float, x0: float, baseline: float, colors: tuple[str, str]):
    font, blob = load_font()
    upem = font["head"].unitsPerEm
    scale = size / upem
    face = hb.Face(blob)
    hbfont = hb.Font(face)
    buf = hb.Buffer()
    buf.add_str(text)
    buf.guess_segment_properties()
    hb.shape(hbfont, buf, {"kern": True, "liga": True})
    glyphs = font.getGlyphSet()
    order = font.getGlyphOrder()
    tracking = -0.012 * upem
    pens = {0: [], 1: []}
    bounds = BoundsPen(glyphs)
    x = 0.0
    for info, pos in zip(buf.glyph_infos, buf.glyph_positions):
        name = order[info.codepoint]
        matrix = (scale, 0, 0, -scale, x0 + (x + pos.x_offset) * scale, baseline - pos.y_offset * scale)
        pen = SVGPathPen(glyphs)
        glyphs[name].draw(TransformPen(pen, matrix))
        glyphs[name].draw(TransformPen(bounds, matrix))
        pens[0 if info.cluster < split else 1].append(pen.getCommands())
        x += pos.x_advance + tracking
    body = "".join(
        f'<path fill="{colors[i]}" d="{" ".join(pens[i])}"/>' for i in (0, 1) if pens[i]
    )
    cap = font["OS/2"].sCapHeight * scale
    return body, bounds.bounds, cap


def lockup(dark: bool) -> str:
    size = 96.0
    pad = 6.0
    mark_size = 104.0
    baseline = 100.0
    text_x = pad + mark_size + 24.0
    colors = ("#FFFFFF", "#FF9E7D") if dark else (INK, CORAL)
    body, (_, ymin, xmax, ymax), cap = wordmark("ThingPrism", 5, size, text_x, baseline, colors)
    mark_top = baseline - cap / 2 - mark_size / 2  # centred on the cap height
    mark = mark_group("tp-lockup", f"translate({pad:g} {mark_top:.2f}) scale({mark_size / 128:g})")
    top = min(ymin, mark_top) - pad
    bottom = max(ymax, mark_top + mark_size) + pad
    width = xmax + pad
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 {top:.2f} {width:.2f} {bottom - top:.2f}" '
        f'width="{width:.0f}" height="{bottom - top:.0f}" role="img" aria-label="ThingPrism">'
        f"<title>ThingPrism</title>{mark}{body}</svg>\n"
    )


def app_icon() -> str:
    # Apple icon grid: 824 x 824 rounded square centred on a 1024 canvas; the same file feeds
    # every platform through `tauri icon`.
    return svg(1024, 1024, mark_group("tp-icon", f"translate(100 100) scale({824 / 128:g})"), "ThingPrism")


def phone(uid: str, share: float, background: str = "") -> str:
    """A 1024 px source for the phone icons: the drawing fills ``share`` of the canvas. The systems cut
    their own shapes, so there is no tile and no outline."""
    side = 1024 * share
    move = f"translate({(1024 - side) / 2:.2f} {(1024 - side) / 2:.2f}) scale({side / 128:.4f})"
    return svg(1024, 1024, f'{background}<g transform="{move}">{drawing(uid)}</g>', "ThingPrism")


def main() -> None:
    images = REPO / "docs/images"
    images.mkdir(parents=True, exist_ok=True)
    icons = REPO / "apps/desktop/src-tauri/icons"
    icons.mkdir(parents=True, exist_ok=True)
    web_brand = REPO / "apps/web/src/assets/brand"
    web_brand.mkdir(parents=True, exist_ok=True)

    mark = svg(128, 128, mark_group("tp-mark"), "ThingPrism")
    small = svg(128, 128, mark_group("tp-small", small=True), "ThingPrism")
    for name, content in (
        ("logo.svg", lockup(dark=False)),
        ("logo-dark.svg", lockup(dark=True)),
        ("mark.svg", mark),
    ):
        (images / name).write_text(content)
        (web_brand / name).write_text(content)
    (REPO / "apps/web/public/favicon.svg").write_text(small)
    (REPO / "apps/desktop/splash/mark.svg").write_text(mark)
    (icons / "app-icon.svg").write_text(app_icon())
    (icons / "tray.svg").write_text(small)
    (icons / "tray-template.svg").write_text(tray_template())

    # apps/mobile/scripts/icons.sh renders these into both native projects.
    phones = REPO / "apps/mobile/resources"
    white = '<rect width="1024" height="1024" fill="#fff"/>'
    rounded = '<rect x="32" y="32" width="960" height="960" rx="200" fill="#fff"/>'
    for name, content in (
        ("icon.svg", phone("tp-ios", 0.86, white)),
        # Android shows the middle 66 of 108 units at least; the prism's corners must stay inside.
        ("icon-foreground.svg", phone("tp-fg", 0.54)),
        ("icon-legacy.svg", phone("tp-legacy", 0.80, rounded)),
        ("icon-round.svg", phone("tp-round", 0.70, '<circle cx="512" cy="512" r="512" fill="#fff"/>')),
        ("splash-logo.svg", svg(1024, 1024, mark_group("tp-splash", "scale(8)"), "ThingPrism")),
    ):
        (phones / name).write_text(content)
    (REPO / "apps/mobile/www/logo.svg").write_text(mark)
    print("written")


if __name__ == "__main__":
    main()
