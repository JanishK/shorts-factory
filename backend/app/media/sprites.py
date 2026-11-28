"""Original vector-style sprites (icons and the mascot), drawn with Pillow.

Shapes are drawn at 3x size and scaled down for smooth edges, once per
(icon, style, size): frames then only paste the cached sprite, which keeps
rendering cheap.
"""
from __future__ import annotations

import math
from functools import lru_cache

from PIL import Image, ImageDraw, ImageFilter

from app.media.identity import PALETTES, Palette

SS = 3  # supersampling factor


def _darker(c: tuple[int, int, int], f: float = 0.55) -> tuple[int, int, int]:
    return tuple(int(v * f) for v in c)  # type: ignore[return-value]


def _star(cx, cy, r_out, r_in, n=5, rot=-math.pi / 2):
    pts = []
    for i in range(n * 2):
        r = r_out if i % 2 == 0 else r_in
        a = rot + i * math.pi / n
        pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
    return pts


def _ellipse_pts(cx, cy, rx, ry, rot, n=90):
    out = []
    for i in range(n):
        t = 2 * math.pi * i / n
        x, y = rx * math.cos(t), ry * math.sin(t)
        out.append((cx + x * math.cos(rot) - y * math.sin(rot), cy + x * math.sin(rot) + y * math.cos(rot)))
    return out


def _heart(cx, cy, s, n=120):
    pts = []
    for i in range(n):
        t = 2 * math.pi * i / n
        x = 16 * math.sin(t) ** 3
        y = 13 * math.cos(t) - 5 * math.cos(2 * t) - 2 * math.cos(3 * t) - math.cos(4 * t)
        pts.append((cx + x * s / 17, cy - y * s / 17))
    return pts


def _draw_icon(d: ImageDraw.ImageDraw, name: str, n: int, p: Palette) -> None:
    a, b, t = p.accent, p.secondary, p.text
    c, u = n / 2, n / 100  # centre, 1% unit
    w = max(2, int(4 * u))
    if name == "planet":
        d.ellipse([c - 30 * u, c - 30 * u, c + 30 * u, c + 30 * u], fill=a)
        d.line(_ellipse_pts(c, c, 46 * u, 12 * u, -0.35) + [_ellipse_pts(c, c, 46 * u, 12 * u, -0.35)[0]], fill=b, width=w)
        d.ellipse([c - 14 * u, c - 18 * u, c - 2 * u, c - 8 * u], fill=_darker(a, 0.8))
    elif name == "star":
        d.polygon(_star(c, c, 44 * u, 19 * u), fill=a)
    elif name == "atom":
        for rot in (0, math.pi / 3, -math.pi / 3):
            pts = _ellipse_pts(c, c, 44 * u, 15 * u, rot)
            d.line(pts + [pts[0]], fill=b, width=w)
        d.ellipse([c - 9 * u, c - 9 * u, c + 9 * u, c + 9 * u], fill=a)
    elif name == "drop":
        pts = [(c, c - 44 * u)] + [(c + 28 * u * math.sin(th), c + 14 * u - 28 * u * math.cos(th))
                                     for th in [i * math.pi / 30 for i in range(-20, 21)]]
        d.polygon(pts, fill=b)
        d.ellipse([c - 14 * u, c + 4 * u, c - 6 * u, c + 16 * u], fill=t)
    elif name == "leaf":
        d.polygon([(c - 36 * u + 72 * u * i / 40, c + 36 * u - 72 * u * i / 40 - 22 * u * math.sin(math.pi * i / 40))
                   for i in range(41)] + [(c - 36 * u + 72 * u * i / 40, c + 36 * u - 72 * u * i / 40 + 22 * u * math.sin(math.pi * i / 40))
                                          for i in range(40, -1, -1)], fill=a)
        d.line([(c - 40 * u, c + 40 * u), (c + 30 * u, c - 30 * u)], fill=_darker(a), width=w)
    elif name == "bolt":
        d.polygon([(c + 8 * u, c - 46 * u), (c - 26 * u, c + 6 * u), (c - 2 * u, c + 6 * u), (c - 10 * u, c + 46 * u),
                   (c + 26 * u, c - 8 * u), (c + 2 * u, c - 8 * u)], fill=a)
    elif name == "clock":
        d.ellipse([c - 42 * u, c - 42 * u, c + 42 * u, c + 42 * u], fill=t, outline=a, width=int(6 * u))
        d.line([(c, c), (c, c - 30 * u)], fill=(20, 20, 30), width=w)
        d.line([(c, c), (c + 20 * u, c + 8 * u)], fill=(20, 20, 30), width=w)
        d.ellipse([c - 4 * u, c - 4 * u, c + 4 * u, c + 4 * u], fill=a)
    elif name == "heart":
        d.polygon(_heart(c, c + 4 * u, 42 * u), fill=b)
    elif name == "eye":
        d.polygon(_ellipse_pts(c, c, 46 * u, 24 * u, 0), fill=t)
        d.ellipse([c - 20 * u, c - 20 * u, c + 20 * u, c + 20 * u], fill=b)
        d.ellipse([c - 9 * u, c - 9 * u, c + 9 * u, c + 9 * u], fill=(15, 15, 20))
    elif name == "mountain":
        d.polygon([(c - 46 * u, c + 36 * u), (c - 8 * u, c - 30 * u), (c + 30 * u, c + 36 * u)], fill=b)
        d.polygon([(c - 6 * u, c + 36 * u), (c + 20 * u, c - 6 * u), (c + 46 * u, c + 36 * u)], fill=a)
        d.polygon([(c - 8 * u, c - 30 * u), (c - 18 * u, c - 13 * u), (c + 2 * u, c - 13 * u)], fill=t)
    elif name == "wave":
        for k, col in ((0, b), (1, a)):
            pts = [(c - 46 * u + 92 * u * i / 60, c - 8 * u + k * 22 * u + 12 * u * math.sin(i / 60 * 4 * math.pi))
                   for i in range(61)]
            d.line(pts, fill=col, width=int(8 * u), joint="curve")
    else:  # question
        d.ellipse([c - 42 * u, c - 42 * u, c + 42 * u, c + 42 * u], fill=a)
        from app.media.identity import font
        f = font(int(64 * u))
        d.text((c, c), "?", font=f, fill=(15, 15, 20), anchor="mm")


def _style(img: Image.Image, style: str, p: Palette) -> Image.Image:
    alpha = img.getchannel("A")
    if style == "educational_3d":
        # Extrude: stack darker copies down-right under the face, plus a soft shadow.
        n = img.width
        depth = max(4, n // 28)
        out = Image.new("RGBA", img.size, (0, 0, 0, 0))
        shade = Image.new("RGBA", img.size, _darker(p.accent, 0.35) + (255,))
        for k in range(depth, 0, -1):
            out.paste(shade, (k, k), alpha)
        out.alpha_composite(img)
        return out
    if style == "cinematic":
        glow = Image.new("RGBA", img.size, p.accent + (0,))
        glow.putalpha(alpha.filter(ImageFilter.GaussianBlur(img.width // 30)).point(lambda v: int(v * 0.7)))
        glow.alpha_composite(img)
        return glow
    return img


@lru_cache(maxsize=64)
def icon(name: str, style: str, size: int) -> Image.Image:
    p = PALETTES[style]
    n = size * SS
    img = Image.new("RGBA", (n, n), (0, 0, 0, 0))
    _draw_icon(ImageDraw.Draw(img), name, n, p)
    img = img.resize((size, size), Image.LANCZOS)
    pad = Image.new("RGBA", (size + size // 8, size + size // 8), (0, 0, 0, 0))
    pad.alpha_composite(img, (size // 32, size // 32))
    return _style(pad, style, p)


@lru_cache(maxsize=16)
def mascot(style: str, size: int, blink: bool = False, talk: bool = False) -> Image.Image:
    """Dot: a round, friendly guide character with big eyes."""
    p = PALETTES[style]
    n = size * SS
    img = Image.new("RGBA", (n, int(n * 1.1)), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    u = n / 100
    d.ellipse([10 * u, 98 * u, 90 * u, 108 * u], fill=(0, 0, 0, 70))            # shadow
    d.ellipse([8 * u, 8 * u, 92 * u, 92 * u], fill=p.mascot)                     # body
    d.ellipse([20 * u, 14 * u, 44 * u, 30 * u], fill=tuple(min(255, v + 60) for v in p.mascot))  # highlight
    for ex in (35, 65):
        if blink:
            d.line([((ex - 9) * u, 45 * u), ((ex + 9) * u, 45 * u)], fill=(20, 20, 28), width=int(4 * u))
        else:
            d.ellipse([(ex - 10) * u, 33 * u, (ex + 10) * u, 57 * u], fill=(255, 255, 255))
            d.ellipse([(ex - 5) * u, 40 * u, (ex + 5) * u, 54 * u], fill=(20, 20, 28))
            d.ellipse([(ex - 2) * u, 41 * u, (ex + 2) * u, 45 * u], fill=(255, 255, 255))
    if talk:
        d.ellipse([42 * u, 64 * u, 58 * u, 78 * u], fill=(60, 20, 30))
    else:
        d.arc([38 * u, 58 * u, 62 * u, 74 * u], 20, 160, fill=(20, 20, 28), width=int(4 * u))
    return img.resize((size, int(size * 1.1)), Image.LANCZOS)
