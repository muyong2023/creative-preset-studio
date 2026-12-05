"""Pure-Pillow watermark logic, kept free of torch so it can be unit tested."""

from __future__ import annotations

from PIL import Image, ImageDraw, ImageFont

POSITIONS = ("bottom-right", "bottom-left", "top-right", "top-left", "center")


def apply_watermark(
    img: Image.Image,
    text: str,
    opacity: float = 0.35,
    position: str = "bottom-right",
) -> Image.Image:
    """Return a copy of ``img`` with a semi-transparent text mark drawn on it."""
    if position not in POSITIONS:
        raise ValueError(f"position must be one of {POSITIONS}, got {position!r}")
    out_mode = img.mode if img.mode in ("RGB", "RGBA") else "RGB"
    text = (text or "").strip()
    opacity = max(0.0, min(1.0, float(opacity)))
    if not text or opacity == 0:
        return img.convert(out_mode)

    base = img.convert("RGBA")
    overlay = Image.new("RGBA", base.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    size = max(12, base.width // 36)
    font = _font(size)
    left, top, right, bottom = draw.textbbox((0, 0), text, font=font)
    tw, th = right - left, bottom - top
    margin = size

    x = {"left": margin, "right": base.width - tw - margin, "center": (base.width - tw) // 2}
    y = {"top": margin, "bottom": base.height - th - margin, "center": (base.height - th) // 2}
    if position == "center":
        pos = (x["center"], y["center"])
    else:
        vertical, horizontal = position.split("-")
        pos = (x[horizontal], y[vertical])
    pos = (max(0, pos[0]) - left, max(0, pos[1]) - top)

    alpha = round(255 * opacity)
    shadow = max(1, size // 16)
    draw.text((pos[0] + shadow, pos[1] + shadow), text, font=font, fill=(0, 0, 0, alpha))
    draw.text(pos, text, font=font, fill=(255, 255, 255, alpha))
    return Image.alpha_composite(base, overlay).convert(out_mode)


def _font(size: int):
    try:
        return ImageFont.load_default(size=size)
    except TypeError:  # Pillow < 10.1 has no sized default font
        return ImageFont.load_default()
