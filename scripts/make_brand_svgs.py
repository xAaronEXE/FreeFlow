"""Generate the FreeFlow brand SVG files (logos, GitHub preview, README banner).

The wordmark and display text use Sora (SIL Open Font License), converted to
vector paths so the SVGs render the same on every machine.

Requires: fonttools (dev tool only, not a runtime dependency).
    .venv/Scripts/python.exe -m pip install fonttools
    .venv/Scripts/python.exe scripts/make_brand_svgs.py

Run build-brand.cmd to regenerate the SVGs, PNG exports, and desktop icons.
"""

from __future__ import annotations

from pathlib import Path

try:
    from fontTools.ttLib import TTFont
    from fontTools.varLib.instancer import instantiateVariableFont
    from fontTools.pens.svgPathPen import SVGPathPen
    from fontTools.pens.transformPen import TransformPen
except Exception as exc:  # pragma: no cover - dev tool guard
    print("fonttools is needed to generate the brand SVGs: python -m pip install fonttools")
    raise SystemExit(1) from exc

ROOT = Path(__file__).resolve().parent.parent
FONT_PATH = ROOT / "brand" / "fonts" / "Sora-Variable.ttf"
LOGO_DIR = ROOT / "brand" / "logo"
GITHUB_DIR = ROOT / "brand" / "github"
README_DIR = ROOT / "brand" / "readme"

# Brand palette
INK = "#070B16"
INK_2 = "#0C1326"
PAPER = "#F4F7FF"
TEXT_SOFT = "#C7D4F0"
TEXT_MUTED = "#A6B5D6"
BLUE = "#4F7BFF"
BLUE_LIGHT = "#6D9BFF"
BLUE_DEEP = "#1F49D6"
MINT = "#5FE3C0"

FONT_CACHE: dict[int, TTFont] = {}


def font_at(weight: int) -> TTFont:
    if weight not in FONT_CACHE:
        base = TTFont(str(FONT_PATH))
        FONT_CACHE[weight] = instantiateVariableFont(base, {"wght": weight})
    return FONT_CACHE[weight]


def text_path(text: str, weight: int, size: float, x: float, baseline: float,
              fill: str, tracking: float = 0.0, anchor: str = "start") -> tuple[str, float]:
    """Return (svg <path> string, advance width) for text as filled outlines."""
    font = font_at(weight)
    glyphs = font.getGlyphSet()
    cmap = font.getBestCmap()
    hmtx = font["hmtx"]
    upem = font["head"].unitsPerEm
    scale = size / upem

    glyph_names = [cmap.get(ord(ch), ".notdef") for ch in text]
    widths = [hmtx[name][0] * scale for name in glyph_names]
    total = sum(widths) + tracking * max(0, len(glyph_names) - 1)
    cursor = x
    if anchor == "middle":
        cursor -= total / 2
    elif anchor == "end":
        cursor -= total

    parts = []
    for index, name in enumerate(glyph_names):
        if not text[index].isspace():
            pen = SVGPathPen(glyphs)
            tpen = TransformPen(pen, (scale, 0, 0, -scale, cursor, baseline))
            glyphs[name].draw(tpen)
            d = pen.getCommands()
            if d:
                parts.append(f'<path d="{d}" fill="{fill}"/>')
        cursor += widths[index] + (tracking if index < len(glyph_names) - 1 else 0)
    return "".join(parts), total


# ---------------------------------------------------------------------------
# Logo mark
# ---------------------------------------------------------------------------

MARK_DEFS = f"""
  <linearGradient id="ff-tile" x1="0" y1="0" x2="1" y2="1">
    <stop offset="0" stop-color="{BLUE_LIGHT}"/>
    <stop offset="0.5" stop-color="#3F73FF"/>
    <stop offset="1" stop-color="{BLUE_DEEP}"/>
  </linearGradient>
  <radialGradient id="ff-sheen" cx="0.25" cy="0.18" r="0.75">
    <stop offset="0" stop-color="#FFFFFF" stop-opacity="0.28"/>
    <stop offset="0.55" stop-color="#FFFFFF" stop-opacity="0"/>
  </radialGradient>
  <linearGradient id="ff-mint" x1="0" y1="0" x2="1" y2="1">
    <stop offset="0" stop-color="#8CF5DC"/>
    <stop offset="1" stop-color="#45D9B8"/>
  </linearGradient>
"""

TILE_SHAPE = (
    '<rect x="52" y="52" width="920" height="920" rx="232" fill="url(#ff-tile)"/>'
    '<rect x="52" y="52" width="920" height="920" rx="232" fill="url(#ff-sheen)"/>'
    '<rect x="60" y="60" width="904" height="904" rx="224" fill="none" '
    'stroke="#FFFFFF" stroke-opacity="0.16" stroke-width="8"/>'
)

MARK_STROKES = (
    '<g fill="none" stroke="{stroke}" stroke-linecap="round" stroke-linejoin="round">'
    '<path d="M372 306 L372 716" stroke-width="108"/>'
    '<path d="M372 306 C 466 242 566 362 692 300" stroke-width="104"/>'
    '<path d="M372 522 C 438 486 510 556 600 512" stroke-width="96"/>'
    "</g>"
)


def mark_group(x: float, y: float, size: float, opacity: float = 1.0,
               dot_fill: str = "url(#ff-mint)") -> str:
    scale = size / 1024.0
    op = f' opacity="{opacity}"' if opacity != 1.0 else ""
    return (
        f'<g transform="translate({x:g} {y:g}) scale({scale:g})"{op}>'
        f"{TILE_SHAPE}"
        f"{MARK_STROKES.format(stroke='#FFFFFF')}"
        f'<circle cx="752" cy="560" r="48" fill="{dot_fill}"/>'
        "</g>"
    )


def mark_svg(tile: bool = True, glyph: str = "#FFFFFF", dot: str = "url(#ff-mint)") -> str:
    if tile:
        body = f"{TILE_SHAPE}{MARK_STROKES.format(stroke='#FFFFFF')}<circle cx=\"752\" cy=\"560\" r=\"48\" fill=\"url(#ff-mint)\"/>"
    else:
        body = f"{MARK_STROKES.format(stroke=glyph)}<circle cx=\"752\" cy=\"560\" r=\"48\" fill=\"{dot}\"/>"
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1024 1024" role="img" aria-label="FreeFlow mark">\n'
        f"  <defs>{MARK_DEFS}  </defs>\n  {body}\n</svg>\n"
    )


def avatar_svg() -> str:
    # Full-bleed square for GitHub's circular avatar crop; the mark sits inside the circle.
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1024 1024">\n'
        f"  <defs>{MARK_DEFS}"
        '    <radialGradient id="ff-av-sheen" cx="0.22" cy="0.12" r="0.9">'
        '<stop offset="0" stop-color="#FFFFFF" stop-opacity="0.30"/>'
        '<stop offset="0.55" stop-color="#FFFFFF" stop-opacity="0"/>'
        "</radialGradient>"
        '    <radialGradient id="ff-av-vignette" cx="0.5" cy="0.45" r="0.75">'
        '<stop offset="0.7" stop-color="#081436" stop-opacity="0"/>'
        '<stop offset="1" stop-color="#081436" stop-opacity="0.38"/>'
        "</radialGradient>"
        "  </defs>\n"
        '  <rect width="1024" height="1024" fill="url(#ff-tile)"/>\n'
        '  <rect width="1024" height="1024" fill="url(#ff-av-sheen)"/>\n'
        '  <rect width="1024" height="1024" fill="url(#ff-av-vignette)"/>\n'
        '  <g transform="translate(512 512) scale(0.80) translate(-552 -512)">'
        + MARK_STROKES.format(stroke="#FFFFFF")
        + '<circle cx="752" cy="560" r="48" fill="url(#ff-mint)"/>'
        + "</g>\n</svg>\n"
    )


# ---------------------------------------------------------------------------
# Wordmark + lockups
# ---------------------------------------------------------------------------

WORDMARK = "FreeFlow"


def plain_svg(width: float, height: float, body: str, defs: str = "") -> str:
    defs_block = f"  <defs>{defs}  </defs>\n" if defs else ""
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width:g} {height:g}" '
        f'width="{width:g}" height="{height:g}" role="img" aria-label="FreeFlow">\n'
        f"{defs_block}{body}\n</svg>\n"
    )


def make_wordmark(fill: str) -> str:
    size = 120
    path, width = text_path(WORDMARK, 700, size, 0, size * 0.86, fill, tracking=-2.0)
    height = round(size * 1.0)
    w = round(width + 8)
    body = f'  <g transform="translate(4 0)">{path}</g>'
    return plain_svg(w, height, body)


def make_horizontal_lockup(fill: str) -> str:
    mark_size = 256
    gap = 56
    size = 116
    text, text_w = text_path(WORDMARK, 700, size, 0, 0, fill, tracking=-2.0)
    width = mark_size + gap + text_w + 12
    baseline = mark_size / 2 + size * 0.36
    body = (
        f'  {mark_group(0, 0, mark_size)}\n'
        f'  <g transform="translate({mark_size + gap:g} {baseline:g})">{text}</g>'
    )
    return plain_svg(round(width), mark_size, body, MARK_DEFS)


def make_stacked_lockup(fill: str) -> str:
    mark_size = 200
    size = 64
    text, text_w = text_path(WORDMARK, 700, size, 0, 0, fill, tracking=-1.2)
    width = max(mark_size, text_w) + 64
    height = mark_size + 34 + size
    body = (
        f'  {mark_group((width - mark_size) / 2, 0, mark_size)}\n'
        f'  <g transform="translate({width / 2:g} {mark_size + 32 + size * 0.76:g})">{text}</g>'
    )
    return plain_svg(round(width), height, body, MARK_DEFS)


# ---------------------------------------------------------------------------
# GitHub social preview (1280 x 640) and README banner (1280 x 420)
# ---------------------------------------------------------------------------

def wave_glow_defs() -> str:
    return f"""
  <linearGradient id="bg" x1="0" y1="0" x2="1" y2="1">
    <stop offset="0" stop-color="{INK}"/>
    <stop offset="1" stop-color="{INK_2}"/>
  </linearGradient>
  <radialGradient id="glow-blue" cx="0.5" cy="0.5" r="0.5">
    <stop offset="0" stop-color="{BLUE}" stop-opacity="0.46"/>
    <stop offset="0.55" stop-color="{BLUE}" stop-opacity="0.14"/>
    <stop offset="1" stop-color="{BLUE}" stop-opacity="0"/>
  </radialGradient>
  <radialGradient id="glow-mint" cx="0.5" cy="0.5" r="0.5">
    <stop offset="0" stop-color="{MINT}" stop-opacity="0.22"/>
    <stop offset="1" stop-color="{MINT}" stop-opacity="0"/>
  </radialGradient>
  <linearGradient id="ribbon" x1="0" y1="0" x2="1" y2="0">
    <stop offset="0" stop-color="{BLUE}" stop-opacity="0"/>
    <stop offset="0.45" stop-color="{BLUE_LIGHT}" stop-opacity="0.55"/>
    <stop offset="1" stop-color="{MINT}" stop-opacity="0.0"/>
  </linearGradient>
  <linearGradient id="bar-grad" x1="0" y1="0" x2="0" y2="1">
    <stop offset="0" stop-color="{BLUE_LIGHT}"/>
    <stop offset="1" stop-color="{MINT}"/>
  </linearGradient>
  <filter id="soft-shadow" x="-40%" y="-40%" width="180%" height="180%">
    <feDropShadow dx="0" dy="18" stdDeviation="26" flood-color="#020817" flood-opacity="0.55"/>
    <feDropShadow dx="0" dy="0" stdDeviation="34" flood-color="#3E74FF" flood-opacity="0.35"/>
  </filter>
  <filter id="text-shadow" x="-20%" y="-20%" width="140%" height="140%">
    <feDropShadow dx="0" dy="4" stdDeviation="12" flood-color="#020817" flood-opacity="0.5"/>
  </filter>
"""


def make_social_preview() -> str:
    W, H = 1280, 640
    defs = MARK_DEFS + wave_glow_defs()
    parts = [
        f'  <rect width="{W}" height="{H}" fill="url(#bg)"/>',
        '  <circle cx="1010" cy="250" r="430" fill="url(#glow-blue)"/>',
        '  <circle cx="1110" cy="540" r="300" fill="url(#glow-mint)"/>',
        # flowing sound-wave ribbons behind the tile
        '  <g fill="none" stroke="url(#ribbon)" stroke-linecap="round">',
        '    <path d="M 700 610 C 880 530 1010 590 1320 420" stroke-width="3" opacity="0.55"/>',
        '    <path d="M 740 636 C 930 566 1080 612 1330 482" stroke-width="2" opacity="0.4"/>',
        '    <path d="M 820 660 C 980 604 1130 640 1340 548" stroke-width="2" opacity="0.28"/>',
        "  </g>",
    ]

    # Right: brand tile with soft glow and a few signal rings.
    parts.append('  <g fill="none" stroke="#6D9BFF" stroke-opacity="0.16" stroke-width="2">')
    parts.append('    <circle cx="1040" cy="294" r="196"/>')
    parts.append('    <circle cx="1040" cy="294" r="256" stroke-opacity="0.08"/>')
    parts.append("  </g>")
    parts.append('  <g filter="url(#soft-shadow)">')
    parts.append(mark_group(900, 154, 280))
    parts.append("  </g>")

    # Eyebrow
    parts.append(f'  <circle cx="102" cy="136" r="7" fill="{MINT}"/>')
    eyebrow, eyebrow_w = text_path(
        "LOCAL-FIRST DICTATION FOR WINDOWS", 600, 21, 122, 143, "#9DB8FF",
        tracking=4.2,
    )
    parts.append(f"  {eyebrow}")

    # Wordmark
    word, word_w = text_path(WORDMARK, 700, 136, 86, 310, PAPER, tracking=-3.0)
    parts.append(f'  <g filter="url(#text-shadow)">{word}</g>')

    # Tagline
    tag, tag_w = text_path("Speak freely.", 600, 58, 94, 396, MINT, tracking=-1.0)
    parts.append(f"  {tag}")

    # Descriptor
    sub, sub_w = text_path(
        "Free, open-source dictation that stays on your PC.", 400, 29, 98, 452,
        TEXT_MUTED, tracking=-0.2,
    )
    parts.append(f"  {sub}")

    # Feature pills
    pill_y, pill_h, pill_size, pad = 508, 46, 21, 22
    pill_x = 96
    for label in ("Works offline", "No account", "Open source"):
        ptext, ptw = text_path(label, 600, pill_size, 0, 0, TEXT_SOFT, tracking=-0.1)
        pw = ptw + pad * 2
        parts.append(
            f'  <rect x="{pill_x:g}" y="{pill_y}" width="{pw:g}" height="{pill_h}" rx="{pill_h / 2:g}" '
            'fill="#FFFFFF" fill-opacity="0.055" stroke="#FFFFFF" stroke-opacity="0.13" stroke-width="1.5"/>'
        )
        parts.append(
            f'  <g transform="translate({pill_x + pad:g} {pill_y + 30.5:g})">{ptext}</g>'
        )
        pill_x += pw + 12

    # Footer URL
    foot, foot_w = text_path("github.com/xAaronEXE/FreeFlow", 500, 20, 1184, 588, "#7286AE",
                             tracking=0.2, anchor="end")
    parts.append(f"  {foot}")

    return plain_svg(W, H, "\n".join(parts), defs)


def make_readme_banner() -> str:
    W, H = 1280, 420
    defs = MARK_DEFS + wave_glow_defs()
    parts = [
        f'  <rect width="{W}" height="{H}" fill="url(#bg)"/>',
        '  <circle cx="230" cy="150" r="380" fill="url(#glow-blue)"/>',
        '  <circle cx="1110" cy="360" r="300" fill="url(#glow-mint)"/>',
        '  <g fill="none" stroke="url(#ribbon)" stroke-linecap="round">',
        '    <path d="M 760 402 C 920 340 1090 372 1320 246" stroke-width="2.5" opacity="0.5"/>',
        '    <path d="M 820 430 C 980 380 1120 400 1330 300" stroke-width="2" opacity="0.32"/>',
        "  </g>",
    ]

    # Left mark
    parts.append('  <g filter="url(#soft-shadow)">')
    parts.append(mark_group(72, 136, 148))
    parts.append("  </g>")

    text_x = 258
    eyebrow, _ = text_path("FREE  ·  OPEN SOURCE  ·  LOCAL-FIRST", 600, 19, text_x, 143,
                           "#9DB8FF", tracking=3.6)
    parts.append(f"  {eyebrow}")
    word, word_w = text_path(WORDMARK, 700, 112, text_x - 4, 250, PAPER, tracking=-2.5)
    parts.append(f'  <g filter="url(#text-shadow)">{word}</g>')

    first, first_w = text_path("Speak freely.", 600, 30, text_x, 301, MINT, tracking=-0.5)
    second, second_w = text_path("Local-first dictation for Windows.", 400, 29,
                                 text_x + first_w + 14, 301, TEXT_MUTED, tracking=-0.2)
    parts.append(f"  {first}{second}")

    # Right: soft waveform motif (voice -> text).
    heights = [58, 116, 178, 244, 300, 228, 162, 104, 62]
    bar_w, gap = 20, 16
    total_w = len(heights) * bar_w + (len(heights) - 1) * gap
    start_x = 1244 - total_w
    cy = 218
    parts.append('  <g fill="url(#bar-grad)">')
    for i, h in enumerate(heights):
        x = start_x + i * (bar_w + gap)
        y = cy - h / 2
        parts.append(f'    <rect x="{x:g}" y="{y:g}" width="{bar_w}" height="{h}" rx="{bar_w / 2}" opacity="{0.28 + 0.06 * min(i, 8 - i):.2f}"/>')
    parts.append("  </g>")

    return plain_svg(W, H, "\n".join(parts), defs)


def make_brand_sheet() -> str:
    W, H = 1600, 1000
    defs = MARK_DEFS + wave_glow_defs()
    parts = [
        f'  <rect width="{W}" height="{H}" fill="url(#bg)"/>',
        '  <circle cx="180" cy="60" r="420" fill="url(#glow-blue)" opacity="0.55"/>',
        '  <circle cx="1460" cy="860" r="320" fill="url(#glow-mint)" opacity="0.55"/>',
    ]

    def card(x: int, y: int, w: int, h: int) -> None:
        parts.append(
            f'  <rect x="{x}" y="{y}" width="{w}" height="{h}" rx="26" fill="#0B1120" '
            'stroke="#FFFFFF" stroke-opacity="0.085" stroke-width="1.5"/>'
        )

    def label(text: str, x: int, y: int) -> None:
        path, _ = text_path(text, 600, 15, x, y, "#7F94BD", tracking=2.6)
        parts.append(f"  {path}")

    # Header
    head, _ = text_path("BRAND GUIDELINES  ·  V1.0", 600, 17, 80, 66, "#8FB0FF", tracking=3.2)
    parts.append(f"  {head}")
    wm, _ = text_path(WORDMARK, 700, 54, 76, 138, PAPER, tracking=-1.4)
    parts.append(f"  {wm}")
    tag, _ = text_path("Speak freely.", 600, 27, 1520, 106, MINT, tracking=-0.4, anchor="end")
    desc, _ = text_path("Local-first dictation for Windows.", 400, 19, 1520, 138, TEXT_MUTED,
                        tracking=0.1, anchor="end")
    parts.append(f"  {tag}{desc}")

    # A — Primary lockup
    card(80, 188, 800, 350)
    label("PRIMARY LOCKUP", 116, 232)
    parts.append(mark_group(116, 286, 136))
    lock, _ = text_path(WORDMARK, 700, 88, 284, 386, PAPER, tracking=-1.8)
    parts.append(f"  {lock}")
    first, first_w = text_path("Speak freely.", 600, 22, 286, 430, MINT, tracking=-0.3)
    second, _ = text_path("Local-first dictation for Windows.", 400, 21,
                         286 + first_w + 10, 430, TEXT_MUTED, tracking=-0.1)
    parts.append(f"  {first}{second}")

    # B — App icon + idea
    card(912, 188, 608, 350)
    label("APP ICON", 948, 232)
    parts.append(mark_group(948, 272, 224))
    idea_head, _ = text_path("The flowing F", 600, 23, 1210, 332, PAPER, tracking=-0.4)
    parts.append(f"  {idea_head}")
    for i, line in enumerate(("A wave-shaped F for the", "free flow of speech.", "The mint dot is your", "voice signal.")):
        ln, _ = text_path(line, 400, 17.5, 1210, 368 + i * 27, TEXT_MUTED, tracking=0)
        parts.append(f"  {ln}")

    # C — Color palette
    card(80, 568, 590, 384)
    label("COLOR PALETTE", 112, 612)
    swatches = [
        ("Flow Blue", "#4F7BFF", "#4F7BFF"), ("Blue Light", "#6D9BFF", "#6D9BFF"),
        ("Deep Blue", "#1F49D6", "#1F49D6"), ("Flow Mint", "#5FE3C0", "#5FE3C0"),
        ("Ink", "#070B16", "#070B16"), ("Ink 2", "#0C1326", "#0C1326"),
        ("Paper", "#F4F7FF", "#F4F7FF"), ("Text Muted", "#A6B5D6", "#A6B5D6"),
    ]
    for idx, (name, hexv, fill) in enumerate(swatches):
        col, row = idx % 4, idx // 4
        sx = 112 + col * 129
        sy = 640 + row * 142
        stroke = ' stroke="#FFFFFF" stroke-opacity="0.16" stroke-width="1.5"' if fill in ("#070B16", "#0C1326") else ""
        parts.append(f'  <rect x="{sx}" y="{sy}" width="116" height="68" rx="14" fill="{fill}"{stroke}/>')
        nm, _ = text_path(name, 600, 14.5, sx, sy + 92, PAPER, tracking=0)
        hx, _ = text_path(hexv, 400, 13.5, sx, sy + 112, "#8598BE", tracking=0.4)
        parts.append(f"  {nm}{hx}")

    # D — Typography
    card(694, 568, 330, 384)
    label("TYPE", 726, 612)
    aa, _ = text_path("Aa", 700, 116, 720, 776, PAPER, tracking=-4)
    parts.append(f"  {aa}")
    tf, _ = text_path("Sora", 600, 22, 726, 822, PAPER, tracking=-0.4)
    parts.append(f"  {tf}")
    tfd, _ = text_path("Display, wordmark", 400, 14, 726, 844, "#8598BE", tracking=0)
    parts.append(f"  {tfd}")
    parts.append('  <rect x="726" y="864" width="266" height="1.5" fill="#FFFFFF" fill-opacity="0.09"/>')
    ui, _ = text_path("Segoe UI Variable", 600, 17, 726, 896, TEXT_SOFT, tracking=0)
    parts.append(f"  {ui}")
    uid, _ = text_path("Product UI  ·  Sora under SIL OFL", 400, 13.5, 726, 920, "#8598BE", tracking=0)
    parts.append(f"  {uid}")

    # E — Icon scale
    card(1048, 568, 472, 384)
    label("ICON SCALE", 1080, 612)
    for size, x in ((112, 1080), (72, 1226), (48, 1324), (32, 1390), (24, 1440), (16, 1482)):
        parts.append(mark_group(x, 700 - size / 2, size))
    cap, _ = text_path("16 px tray  ·  20–256 px in icon.ico", 400, 14, 1080, 784, "#8598BE", tracking=0)
    parts.append(f"  {cap}")
    parts.append('  <rect x="1080" y="808" width="408" height="92" rx="16" fill="#F4F7FF"/>')
    parts.append(mark_group(1108, 836, 36))
    parts.append(mark_group(1158, 842, 24))
    parts.append(mark_group(1196, 846, 16))
    light_txt, _ = text_path("On light and dark surfaces", 600, 15, 1462, 860, "#3E4F73",
                             tracking=-0.1, anchor="end")
    parts.append(f"  {light_txt}")

    # Footer
    foot_l, _ = text_path("FreeFlow Brand Guidelines · v1.0", 500, 14.5, 80, 984, "#6F82A9", tracking=0.2)
    foot_r, _ = text_path("brand/BRAND.md", 500, 14.5, 1520, 984, "#6F82A9", tracking=0.2, anchor="end")
    parts.append(f"  {foot_l}{foot_r}")

    return plain_svg(W, H, "\n".join(parts), defs)


def write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    print("wrote", path.relative_to(ROOT))


def main() -> int:
    if not FONT_PATH.exists():
        print("Missing font:", FONT_PATH)
        return 1
    write(LOGO_DIR / "freeflow-mark.svg", mark_svg())
    write(LOGO_DIR / "freeflow-mark-white.svg", mark_svg(tile=False, glyph="#FFFFFF", dot=MINT))
    write(LOGO_DIR / "freeflow-mark-ink.svg", mark_svg(tile=False, glyph=INK, dot="#1FB89A"))
    write(LOGO_DIR / "freeflow-avatar.svg", avatar_svg())
    write(LOGO_DIR / "freeflow-wordmark.svg", make_wordmark(PAPER))
    write(LOGO_DIR / "freeflow-wordmark-ink.svg", make_wordmark(INK))
    write(LOGO_DIR / "freeflow-lockup-horizontal.svg", make_horizontal_lockup(PAPER))
    write(LOGO_DIR / "freeflow-lockup-horizontal-ink.svg", make_horizontal_lockup(INK))
    write(LOGO_DIR / "freeflow-lockup-stacked.svg", make_stacked_lockup(PAPER))
    write(GITHUB_DIR / "social-preview-1280x640.svg", make_social_preview())
    write(README_DIR / "readme-banner-1280x420.svg", make_readme_banner())
    write(ROOT / "brand" / "brand-sheet.svg", make_brand_sheet())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
