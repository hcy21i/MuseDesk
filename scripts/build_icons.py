from pathlib import Path
import re

from PIL import Image, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parents[1]
ASSETS_DIR = ROOT / "assets"
PUBLIC_DIR = ROOT / "frontend" / "public"

MUSE_PATH = (
    "M5.91 3.869C6.777 3.869 7.396 4.546 7.396 5.607 7.396 6.669 7.225 7.626 6.941 9.659 "
    "6.738 11.084 6.389 13.258 6.243 14.162 6.523 13.628 7.178 12.378 7.294 12.144 "
    "8.666 9.375 10.096 6.901 10.508 6.246 11.054 5.372 11.535 5.021 12.278 5.021 "
    "12.664 5.022 13.124 5.217 13.352 5.477 13.66 5.829 13.725 6.398 13.714 7.019 "
    "13.698 7.97 13.574 9.486 13.405 11.177 13.33 11.929 13.185 13.466 13.087 14.496 "
    "13.965 12.925 15.591 10.035 16.246 9.025 16.817 8.146 17.392 7.579 18.164 7.579 "
    "18.83 7.579 19.651 8.05 19.603 9.302 19.531 11.149 19.264 15.174 19.143 16.979 "
    "19.96 15.79 21.033 14.029 21.436 13.367 21.842 12.698 22.26 12.157 22.894 12.139 "
    "23.544 12.12 23.979 12.562 23.999 13.244 24.019 13.927 23.612 14.694 23.072 15.565 "
    "22.486 16.511 21.831 17.523 21.033 18.468 20.236 19.413 19.502 20.131 18.384 20.131 "
    "17.382 20.131 16.677 19.465 16.628 18.246 16.602 17.607 16.723 16.234 16.814 15.16 "
    "16.92 13.917 17.048 12.717 17.137 11.923 16.256 13.535 14.402 16.912 13.568 18.23 "
    "12.752 19.52 12.355 19.974 11.493 19.975 10.631 19.975 10.253 19.354 10.241 18.42 "
    "10.227 17.407 10.988 11.324 11.246 9.297 10.828 10.191 9.801 12.385 9.157 13.69 "
    "8.534 14.953 7.489 17.135 6.73 18.393 6.184 19.298 5.57 19.975 4.66 19.975 "
    "3.75 19.975 3.236 19.363 3.236 18.379 3.236 17.395 3.521 15.756 3.827 13.723 "
    "3.98 12.739 4.155 11.667 4.352 10.53 4.496 9.708 4.746 8.26 4.9 7.371 "
    "4.2 8.461 2.941 10.423 2.558 11.014 2.131 11.671 1.749 12.15 1.115 12.15 "
    "0.416 12.15 0 11.605 0 10.971 0 10.337 0.322 9.848 0.846 8.988 "
    "1.518 7.883 2.726 6.377 3.388 5.586 4.168 4.654 4.947 3.869 5.91 3.869Z"
)

SVG_MASTER = f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 128 128" fill="none">
  <title>Muse Desk</title>
  <defs>
    <linearGradient id="md-bg" x1="8" y1="6" x2="120" y2="122" gradientUnits="userSpaceOnUse">
      <stop offset="0" stop-color="#0F1B4C"/>
      <stop offset=".52" stop-color="#1B4BE4"/>
      <stop offset="1" stop-color="#0088FF"/>
    </linearGradient>
    <linearGradient id="md-card" x1="64" y1="35" x2="64" y2="112" gradientUnits="userSpaceOnUse">
      <stop offset="0" stop-color="#FFFFFF"/>
      <stop offset="1" stop-color="#EDF3FF"/>
    </linearGradient>
    <linearGradient id="md-muse" x1="31.979" y1="26.171" x2="5.981" y2="-3.014" gradientUnits="userSpaceOnUse">
      <stop offset=".255" stop-color="#0082FB"/>
      <stop offset=".697" stop-color="#0064E0"/>
      <stop offset="1" stop-color="#0040DC"/>
    </linearGradient>
  </defs>
  <rect x="6" y="6" width="116" height="116" rx="28" fill="url(#md-bg)"/>
  <rect x="7" y="7" width="114" height="114" rx="27" stroke="#FFFFFF" stroke-opacity=".22" stroke-width="2"/>
  <rect x="24" y="18" width="80" height="26" rx="10" fill="#FFFFFF" fill-opacity=".22"/>
  <rect x="18" y="26" width="92" height="30" rx="13" fill="#FFFFFF" fill-opacity=".34"/>
  <rect x="14" y="38" width="100" height="76" rx="18" fill="#081236" fill-opacity=".22"/>
  <rect x="14" y="35" width="100" height="77" rx="18" fill="url(#md-card)"/>
  <g transform="translate(32.2 42.7) scale(2.65)">
    <path d="{MUSE_PATH}" fill="url(#md-muse)"/>
  </g>
  <circle cx="98" cy="48" r="8.5" fill="#FFFFFF"/>
  <circle cx="98" cy="48" r="5.5" fill="#10B981"/>
</svg>
"""


def _gradient_grid(size: tuple[int, int], grid: list[list[tuple[int, int, int, int]]]) -> Image.Image:
    rows = len(grid)
    cols = len(grid[0])
    seed = Image.new("RGBA", (cols, rows))
    seed.putdata([px for row in grid for px in row])
    return seed.resize(size, Image.Resampling.BILINEAR)


def _sample_muse_polygon(scale: float, ox: float, oy: float, steps: int = 24) -> list[tuple[float, float]]:
    tokens = re.findall(r"[MCZ]|-?\d*\.?\d+", MUSE_PATH)
    idx = 1  # skip initial 'M'
    x, y = float(tokens[idx]), float(tokens[idx + 1])
    idx += 2
    points: list[tuple[float, float]] = [(ox + x * scale, oy + y * scale)]
    if idx < len(tokens) and tokens[idx] == "C":
        idx += 1
    while idx + 5 < len(tokens):
        x1, y1, x2, y2, x3, y3 = (float(tokens[idx + offset]) for offset in range(6))
        idx += 6
        for step in range(1, steps + 1):
            t = step / steps
            mt = 1.0 - t
            px = (mt ** 3) * x + 3 * (mt ** 2) * t * x1 + 3 * mt * (t ** 2) * x2 + (t ** 3) * x3
            py = (mt ** 3) * y + 3 * (mt ** 2) * t * y1 + 3 * mt * (t ** 2) * y2 + (t ** 3) * y3
            points.append((ox + px * scale, oy + py * scale))
        x, y = x3, y3
    return points


def _render_master_png(scale_unit: int = 8) -> Image.Image:
    # Base virtual canvas matches SVG viewBox 128x128 scaled by scale_unit (1024x1024).
    dim = 128 * scale_unit
    s = scale_unit
    canvas = Image.new("RGBA", (dim, dim), (0, 0, 0, 0))

    # Background diagonal gradient inside rounded squircle.
    bg_grad = _gradient_grid((dim, dim), [
        [(15, 27, 76, 255), (22, 54, 168, 255), (27, 75, 228, 255)],
        [(22, 54, 168, 255), (27, 75, 228, 255), (13, 107, 242, 255)],
        [(27, 75, 228, 255), (13, 107, 242, 255), (0, 136, 255, 255)],
    ])
    bg_mask = Image.new("L", (dim, dim), 0)
    bg_mask_draw = ImageDraw.Draw(bg_mask)
    bg_mask_draw.rounded_rectangle((6 * s, 6 * s, 122 * s, 122 * s), radius=28 * s, fill=255)
    bg_grad.putalpha(bg_mask)
    canvas = Image.alpha_composite(canvas, bg_grad)

    # Translucent inner border highlight & stacked workspace deck cards.
    deck = Image.new("RGBA", (dim, dim), (0, 0, 0, 0))
    deck_draw = ImageDraw.Draw(deck)
    deck_draw.rounded_rectangle((7 * s, 7 * s, 121 * s, 121 * s), radius=27 * s,
                                outline=(255, 255, 255, 56), width=2 * s)
    deck_draw.rounded_rectangle((24 * s, 18 * s, 104 * s, 44 * s), radius=10 * s, fill=(255, 255, 255, 56))
    deck_draw.rounded_rectangle((18 * s, 26 * s, 110 * s, 56 * s), radius=13 * s, fill=(255, 255, 255, 86))
    canvas = Image.alpha_composite(canvas, deck)

    # Soft shadow under foreground card.
    shadow = Image.new("RGBA", (dim, dim), (0, 0, 0, 0))
    shadow_draw = ImageDraw.Draw(shadow)
    shadow_draw.rounded_rectangle((14 * s, 39 * s, 114 * s, 116 * s), radius=18 * s, fill=(8, 18, 54, 72))
    shadow = shadow.filter(ImageFilter.GaussianBlur(radius=3 * s))
    canvas = Image.alpha_composite(canvas, shadow)

    # Foreground pearl-white workspace card.
    card_grad = _gradient_grid((dim, dim), [
        [(255, 255, 255, 255), (255, 255, 255, 255)],
        [(237, 243, 255, 255), (237, 243, 255, 255)],
    ])
    card_mask = Image.new("L", (dim, dim), 0)
    ImageDraw.Draw(card_mask).rounded_rectangle((14 * s, 35 * s, 114 * s, 112 * s), radius=18 * s, fill=255)
    card_grad.putalpha(card_mask)
    canvas = Image.alpha_composite(canvas, card_grad)

    # Official Meta Muse fluid M inside foreground card.
    muse_grad = _gradient_grid((dim, dim), [
        [(0, 64, 220, 255), (0, 100, 224, 255)],
        [(0, 100, 224, 255), (0, 130, 251, 255)],
    ])
    muse_mask = Image.new("L", (dim, dim), 0)
    poly = _sample_muse_polygon(2.65 * s, 32.2 * s, 42.7 * s)
    ImageDraw.Draw(muse_mask).polygon(poly, fill=255)
    muse_grad.putalpha(muse_mask)
    canvas = Image.alpha_composite(canvas, muse_grad)

    # Emerald live indicator badge.
    badge = Image.new("RGBA", (dim, dim), (0, 0, 0, 0))
    badge_draw = ImageDraw.Draw(badge)
    cx, cy = 98 * s, 48 * s
    r_outer, r_inner = 8.5 * s, 5.5 * s
    badge_draw.ellipse((cx - r_outer, cy - r_outer, cx + r_outer, cy + r_outer), fill=(255, 255, 255, 255))
    badge_draw.ellipse((cx - r_inner, cy - r_inner, cx + r_inner, cy + r_inner), fill=(16, 185, 129, 255))
    canvas = Image.alpha_composite(canvas, badge)
    return canvas


def main() -> None:
    ASSETS_DIR.mkdir(parents=True, exist_ok=True)
    PUBLIC_DIR.mkdir(parents=True, exist_ok=True)
    (ASSETS_DIR / "musedesk.svg").write_text(SVG_MASTER, encoding="utf-8")
    (PUBLIC_DIR / "favicon.svg").write_text(SVG_MASTER, encoding="utf-8")

    master = _render_master_png(scale_unit=8)
    png_256 = master.resize((256, 256), Image.Resampling.LANCZOS)
    png_256.save(ASSETS_DIR / "musedesk.png", format="PNG")
    master.save(
        ASSETS_DIR / "musedesk.ico",
        format="ICO",
        sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)],
    )
    print("Generated icons in", ASSETS_DIR, "and", PUBLIC_DIR)


if __name__ == "__main__":
    main()
