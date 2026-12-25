# FreeFlow Brand Guide (v1.0)

![FreeFlow brand sheet](brand-sheet.png)

## Brand at a glance

- **Name:** FreeFlow (one word, capital F on both halves: `FreeFlow`).
- **Tagline:** **Speak freely.**
- **Descriptor:** Local-first dictation for Windows.
- **One-liner:** Free, open-source dictation that stays on your PC.
- **Personality:** Calm, fast, private, precise. The tool gets out of the way.

FreeFlow turns your voice into clean text at the cursor. The brand shows that
flow in one mark: a wave-shaped **F** with a mint signal dot. The bright blue
tile is the app. The white F is speech in motion. The mint dot is the voice
signal that becomes text.

## Logo

The mark is a rounded blue tile with a white flowing F and a mint dot.

| File | Use |
| --- | --- |
| `logo/freeflow-mark.svg` | Primary tile mark. App icon, avatar, social preview. |
| `logo/freeflow-mark-white.svg` | White F + mint dot on dark surfaces, no tile. |
| `logo/freeflow-mark-ink.svg` | Ink F + mint dot on light surfaces, no tile. |
| `logo/freeflow-avatar.svg` | Full-bleed square for GitHub's circular avatar crop. |
| `logo/freeflow-wordmark.svg` | Wordmark on dark surfaces. |
| `logo/freeflow-wordmark-ink.svg` | Wordmark on light surfaces. |
| `logo/freeflow-lockup-horizontal.svg` | Mark + wordmark on dark surfaces. |
| `logo/freeflow-lockup-horizontal-ink.svg` | Mark + wordmark on light surfaces. |
| `logo/freeflow-lockup-stacked.svg` | Compact square placement on dark surfaces. |
| `icons/icon-16.png` … `icon-1024.png` | Crisp PNG exports for UI and docs. |

### Clear space and minimum size

- Keep clear space around the lockup of at least the width of the F stem
  (about one ninth of the tile width).
- The tile mark must be at least **16 px** wide. The tray icon is the smallest
  use. Below 24 px, use the tile mark alone, never the lockup.
- The horizontal lockup must be at least **150 px** wide.

### Do

- Use the provided SVG or PNG files.
- Use the white or ink mark when the full tile is too heavy for the layout.
- Keep the tile gradient and the mint dot as drawn.
- Use the mark with the Sora wordmark, or alone.

### Don't

- Don't stretch, rotate, skew, recolor, or outline the mark.
- Don't replace the mint dot with another color.
- Don't add new gradients, shadows, rings, or extra text inside the tile.
- Don't place the light wordmark on a light background. Use the `-ink` variant.
- Don't write the name as "Free Flow", "Freeflow", or "FREEFLOW" in prose.

## Color palette

| Name | Hex | Role |
| --- | --- | --- |
| Ink | `#070B16` | Deepest background, banners. |
| Ink 2 | `#0C1326` | Surface and card background. |
| Flow Blue | `#4F7BFF` | Primary brand blue, buttons, links. |
| Blue Light | `#6D9BFF` | Glow, highlights, gradient start. |
| Deep Blue | `#1F49D6` | Gradient end, pressed states. |
| Flow Mint | `#5FE3C0` | Signal dot, tagline, "ready" accent. |
| Paper | `#F4F7FF` | Primary text on dark surfaces. |
| Text Muted | `#A6B5D6` | Secondary text on dark surfaces. |

Product status colors (UI only): recording coral `#FF5D73`, warning amber
`#FFB454`, success green `#3DDC97`.

**Tile gradient:** diagonal from `#6D9BFF` (0%) to `#3F73FF` (50%) to `#1F49D6` (100%).
**Mint dot gradient:** `#8CF5DC` to `#45D9B8`.

## Typography

- **Display and wordmark:** [Sora](https://fonts.google.com/specimen/Sora)
  (Bold 700 for the wordmark and headlines, SemiBold 600 for taglines and
  labels). Sora is used under the SIL Open Font License 1.1 (`fonts/OFL.txt`).
  All brand SVGs include text as outlines, so they render without the font.
- **Product UI:** Segoe UI Variable on Windows, which keeps the app native.
  The Hub sidebar wordmark uses Sora for the brand name only.
- **Numbers, keys, code:** Cascadia Code / Cascadia Mono in the product UI.

## Voice and copy

Write in short, direct sentences. Use active voice and common words. Say what
the user gets.

- **Tagline:** Speak freely.
- **Short description:** Free, local-first dictation for Windows.
- **Long description:** Hold a hotkey, speak, release. Clean text lands in the
  text box you clicked. Audio and text stay on your PC.
- **Use:** "FreeFlow types into the box you clicked." / "Works offline."
- **Avoid:** hype, "revolutionary", "AI-powered magic", fear-based privacy
  claims, and long feature lists in headlines.

## Windows app and tray icons

- `desktop/assets/icon.ico` holds 16, 20, 24, 32, 40, 48, 64, 128, and 256 px
  renders. It is used by the app window, the EXE, shortcuts, the uninstaller,
  and the installer (header, installer, and uninstaller icons).
- The Windows tray uses `icon.ico`, so Windows picks the crisp size for the
  current DPI. `tray.png` (32 px) and `tray@2x.png` (64 px) are full-color
  fallbacks.
- `desktop/assets/icon.png` is the 512 px window icon used in development.
- `desktop/assets/fonts/` holds Sora and its OFL license for the Hub brand name.

`scripts/render_brand.js` renders `brand/icons/icon-*.png` from
`brand/logo/freeflow-mark.svg` at each native size. `scripts/make_icons.py`
packs them into `desktop/assets/` and copies the master mark SVG to
`desktop/assets/brand-mark.svg`, which the Hub sidebar loads. The mark has one
source: `brand/logo/freeflow-mark.svg`.

## GitHub setup

Files in `brand/github/` and `brand/readme/`:

| File | Where it goes |
| --- | --- |
| `github/avatar-1024.png` | GitHub account avatar (upload in Settings → Public profile). The mark is safe inside the circular crop. `avatar-512.png` is a smaller copy. |
| `github/social-preview-1280x640.png` | Repository social preview: **Settings → General → Social preview → Edit → Upload an image**. GitHub has no REST API for this field. |
| `readme/readme-banner-1280x420.png` | Already shown at the top of `README.md`. |

Repository description suggestion:

> FreeFlow: speak freely. Free, open-source, local-first dictation for Windows.

Suggested topics: `dictation`, `speech-to-text`, `whisper`, `faster-whisper`,
`electron`, `windows`, `offline`, `privacy`, `local-first`, `open-source`.

## Rebuilding brand assets

One command rebuilds everything (SVGs, PNG exports, icons, Hub assets):

```bat
.venv\Scripts\python.exe -m pip install fonttools pillow
build-brand.cmd
```

The steps inside `build-brand.cmd`:

1. `scripts/make_brand_svgs.py` writes the SVG sources (logos, GitHub preview,
   README banner, brand sheet) with Sora text converted to paths. It needs
   `fonttools` in the Python environment.
2. `scripts/render_brand.js` uses Electron offscreen rendering to export every
   PNG at its native size: `brand/icons/icon-16.png` through `icon-1024.png`,
   `brand/github/avatar-1024.png`, `avatar-512.png`,
   `social-preview-1280x640.png`, `brand/readme/readme-banner-1280x420.png`,
   and `brand/brand-sheet.png`.
3. `scripts/make_icons.py` copies the master mark SVG, packs the icons and ICO
   into `desktop/assets/`, and copies Sora with its OFL license.
