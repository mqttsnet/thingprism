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
CORAL = "#FB9678"
CYAN = "#03C9D7"
INK = "#11142D"
# Two warm faces and a cyan base: one beam in, a split spectrum out.
FACETS = (CORAL, "#E5704F", CYAN)
FACETS_ON_CORAL = ("#FFFFFF", "#FFE2D9", CYAN)

# prism in a 128 x 128 box: apex, base-left, base-right, and the inner vertex the faces meet at
A, B, C = (64.0, 14.0), (10.0, 107.5), (118.0, 107.5)
P = (71.0, 79.0)
CORNER = 9.0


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


def poly(points) -> str:
    return "M" + " L".join(f"{x:.2f} {y:.2f}" for x, y in points) + "Z"


def mark_group(colors, uid: str, transform: str = "") -> str:
    left, right, base = colors
    outline = rounded_polygon([A, C, B], CORNER)
    t = f' transform="{transform}"' if transform else ""
    return (
        f'<g{t}><clipPath id="{uid}"><path d="{outline}"/></clipPath>'
        f'<g clip-path="url(#{uid})">'
        f'<path fill="{left}" d="{poly([A, B, P])}"/>'
        f'<path fill="{right}" d="{poly([A, P, C])}"/>'
        f'<path fill="{base}" d="{poly([B, C, P])}"/>'
        f"</g></g>"
    )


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
    mark_scale = 0.98
    tri_h = (B[1] - A[1]) * mark_scale
    tri_w = (C[0] - B[0]) * mark_scale
    baseline = 100.0
    # place the wordmark after the mark, then centre the mark on the cap height
    gap = 18.0
    text_x = pad + tri_w + gap
    colors = ("#FFFFFF", CORAL) if dark else (INK, CORAL)
    body, (xmin, ymin, xmax, ymax), cap = wordmark("ThingPrism", 5, size, text_x, baseline, colors)
    cap_centre = baseline - cap / 2
    mark_top = cap_centre - tri_h / 2
    tx = pad - B[0] * mark_scale
    ty = mark_top - A[1] * mark_scale
    mark = mark_group(FACETS, "tp-lockup-clip", f"translate({tx:.2f} {ty:.2f}) scale({mark_scale})")
    top = min(ymin, mark_top) - pad
    bottom = max(ymax, mark_top + tri_h) + pad
    width = xmax + pad
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 {top:.2f} {width:.2f} {bottom - top:.2f}" '
        f'width="{width:.0f}" height="{bottom - top:.0f}" role="img" aria-label="ThingPrism">'
        f"<title>ThingPrism</title>{mark}{body}</svg>\n"
    )


def app_icon() -> str:
    # Apple icon grid: 824 x 824 rounded square centred on a 1024 canvas; the same file feeds
    # every platform through `tauri icon`.
    inner = 824
    s = inner * 0.62 / (C[0] - B[0])
    tri_h = (B[1] - A[1]) * s
    tx = 512 - 64 * s
    ty = 512 - tri_h / 2 - A[1] * s + 18  # optical centre: a triangle looks high when centred
    body = (
        f'<rect x="100" y="100" width="{inner}" height="{inner}" rx="185" fill="{CORAL}"/>'
        + mark_group(FACETS_ON_CORAL, "tp-icon-clip", f"translate({tx:.2f} {ty:.2f}) scale({s:.4f})")
    )
    return svg(1024, 1024, body, "ThingPrism")


def main() -> None:
    images = REPO / "docs/images"
    images.mkdir(parents=True, exist_ok=True)
    icons = REPO / "apps/desktop/src-tauri/icons"
    icons.mkdir(parents=True, exist_ok=True)

    (images / "logo.svg").write_text(lockup(dark=False))
    (images / "logo-dark.svg").write_text(lockup(dark=True))
    (images / "mark.svg").write_text(svg(128, 128, mark_group(FACETS, "tp-mark-clip"), "ThingPrism"))
    favicon = svg(128, 128, mark_group(FACETS, "tp-favicon-clip"), "ThingPrism")
    (REPO / "apps/web/public/favicon.svg").write_text(favicon)
    (REPO / "apps/desktop/splash/mark.svg").write_text(favicon)
    web_brand = REPO / "apps/web/src/assets/brand"
    web_brand.mkdir(parents=True, exist_ok=True)
    for name in ("logo.svg", "logo-dark.svg", "mark.svg"):
        (web_brand / name).write_text((images / name).read_text())
    (icons / "app-icon.svg").write_text(app_icon())
    print("written")


if __name__ == "__main__":
    main()
