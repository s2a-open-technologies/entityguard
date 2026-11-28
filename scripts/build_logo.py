"""Erzeugt die EntityGuard-Logos als reine SVG-Pfade (keine Schriftabhängigkeit).

Wortmarke "Entity" (dunkel) + "Guard" (grün) und das Favicon "EG" im selben Muster,
Arial-ähnliche Fettschrift (Liberation Sans Bold) wie die openDox-Wortmarke.

    uv run --no-project --with fonttools python scripts/build_logo.py
"""

from pathlib import Path

from fontTools.pens.boundsPen import BoundsPen
from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.pens.transformPen import TransformPen
from fontTools.ttLib import TTFont

FONT = "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf"
OUT = Path(__file__).resolve().parents[1] / "frontend" / "static" / "img"
DARK, GREEN, DARK_MODE_TEXT = "#0f172a", "#16a34a", "#f8fafc"

# Die Admin-Oberfläche ist immer hell: das Logo bleibt dunkel/grün (ein Dark-Mode-
# Override machte "Entity" auf der weißen Sidebar unlesbar). Nur das Favicon passt
# sich an, weil Browser-Tabs dunkel sein können.
STYLE_LOGO = f"""  <style>
    .t {{ fill: {DARK}; }}
    .g {{ fill: {GREEN}; }}
  </style>"""
STYLE_LOGO_DARK = f"""  <style>
    .t {{ fill: {DARK_MODE_TEXT}; }}
    .g {{ fill: #22c55e; }}
  </style>"""
STYLE_FAVICON = f"""  <style>
    .t {{ fill: {DARK}; }}
    .g {{ fill: {GREEN}; }}
    @media (prefers-color-scheme: dark) {{ .t {{ fill: {DARK_MODE_TEXT}; }} }}
  </style>"""


def outline(font, text, size, tracking, x0=0.0):
    """Return (svg path d, advance end x, bounds) for text at baseline y=0 (y flipped)."""
    glyphs = font.getGlyphSet()
    cmap = font.getBestCmap()
    scale = size / font["head"].unitsPerEm
    x = x0
    pen_d, bounds = [], [1e9, 1e9, -1e9, -1e9]
    for ch in text:
        name = cmap[ord(ch)]
        glyph = glyphs[name]
        svg = SVGPathPen(glyphs, ntos=lambda v: f"{v:.2f}".rstrip("0").rstrip("."))
        tpen = TransformPen(svg, (scale, 0, 0, -scale, x, 0))
        glyph.draw(tpen)
        bp = BoundsPen(glyphs)
        glyph.draw(TransformPen(bp, (scale, 0, 0, -scale, x, 0)))
        if bp.bounds:
            b = bp.bounds
            bounds = [min(bounds[0], b[0]), min(bounds[1], b[1]), max(bounds[2], b[2]), max(bounds[3], b[3])]
        pen_d.append(svg.getCommands())
        x += glyph.width * scale + tracking
    return " ".join(pen_d), x, bounds


def write(path, view, parts, title, style):
    x, y, w, h = view
    body = "\n".join(f'  <path class="{cls}" d="{d}"/>' for cls, d in parts)
    path.write_text(
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{x:.1f} {y:.1f} {w:.1f} {h:.1f}" role="img" aria-label="{title}">\n'
        f"  <title>{title}</title>\n{style}\n{body}\n</svg>\n"
    )


def main():
    font = TTFont(FONT)
    # Wortmarke: Größe 60, Laufweite -2 wie bei openDox
    d1, x1, b1 = outline(font, "Entity", 60, -2)
    d2, x2, b2 = outline(font, "Guard", 60, -2, x0=x1)
    minx, miny = min(b1[0], b2[0]), min(b1[1], b2[1])
    maxx, maxy = max(b1[2], b2[2]), max(b1[3], b2[3])
    pad = 2
    write(OUT / "entityguard-logo-dark.svg", (minx - pad, miny - pad, maxx - minx + 2 * pad, maxy - miny + 2 * pad),
          [("t", d1), ("g", d2)], "EntityGuard", STYLE_LOGO_DARK)
    write(OUT / "entityguard-logo.svg", (minx - pad, miny - pad, maxx - minx + 2 * pad, maxy - miny + 2 * pad),
          [("t", d1), ("g", d2)], "EntityGuard", STYLE_LOGO)

    # Favicon: "EG" quadratisch zentriert, E dunkel, G grün
    de, xe, be = outline(font, "E", 100, -4)
    dg, xg, bg = outline(font, "G", 100, -4, x0=xe)
    minx, maxx = min(be[0], bg[0]), max(be[2], bg[2])
    miny, maxy = min(be[1], bg[1]), max(be[3], bg[3])
    side = max(maxx - minx, maxy - miny) * 1.18
    ox = minx - (side - (maxx - minx)) / 2
    oy = miny - (side - (maxy - miny)) / 2
    write(OUT / "favicon.svg", (ox, oy, side, side), [("t", de), ("g", dg)], "EG", STYLE_FAVICON)
    print("ok", OUT)


if __name__ == "__main__":
    main()
