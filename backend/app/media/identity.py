"""The channel's visual identity: palettes, fonts and the mascot.

Everything here is original and drawn by code, so there are no third-party
image rights to track. Fonts are Inter (SIL Open Font License), with DejaVu
Sans (free licence) as a fallback.
"""
from __future__ import annotations

import glob
from dataclasses import dataclass
from functools import lru_cache

from PIL import ImageFont

W, H, FPS = 1080, 1920, 60

STYLES = ("motion_graphics_2d", "educational_3d", "cinematic")
TEMPLATES = ("title", "big_number", "icon", "mascot")
ICONS = ("planet", "star", "atom", "drop", "leaf", "bolt", "clock", "heart", "eye", "mountain", "wave", "question")
CAMERAS = ("static", "zoom_in", "zoom_out", "drift_up")
TRANSITIONS = ("cut", "fade", "slide_up", "pop")
MASCOT_NAME = "Dot"


@dataclass(frozen=True)
class Palette:
    bg_top: tuple[int, int, int]
    bg_bottom: tuple[int, int, int]
    accent: tuple[int, int, int]
    secondary: tuple[int, int, int]
    text: tuple[int, int, int]
    mascot: tuple[int, int, int]


PALETTES: dict[str, Palette] = {
    # Flat, high-contrast, bold colour blocks.
    "motion_graphics_2d": Palette((15, 23, 42), (30, 41, 74), (250, 204, 21), (56, 189, 248), (255, 255, 255), (250, 204, 21)),
    # Deep violet with mint and pink: shaded, extruded "3D" shapes.
    "educational_3d": Palette((30, 27, 75), (49, 46, 129), (52, 211, 153), (244, 114, 182), (255, 255, 255), (52, 211, 153)),
    # Near-black with warm amber light, vignette, slow camera.
    "cinematic": Palette((8, 8, 12), (38, 24, 14), (245, 158, 11), (148, 163, 184), (245, 245, 240), (245, 158, 11)),
}


def identity(style: str) -> dict:
    """Stored on each storyboard so a render is reproducible."""
    p = PALETTES[style]
    hexc = lambda c: "#%02x%02x%02x" % c  # noqa: E731
    return {"style": style, "palette": {k: hexc(getattr(p, k)) for k in p.__dataclass_fields__},
            "font": font_name(), "mascot": MASCOT_NAME, "size": [W, H], "fps": FPS}


_FONT_CANDIDATES = {
    "black": ["**/Inter-Black.otf", "**/Inter-ExtraBold.otf", "**/DejaVuSans-Bold.ttf"],
    "bold": ["**/Inter-Bold.otf", "**/DejaVuSans-Bold.ttf"],
}


@lru_cache
def _font_path(weight: str) -> str | None:
    for pattern in _FONT_CANDIDATES[weight]:
        hits = glob.glob(f"/usr/share/fonts/{pattern}", recursive=True)
        if hits:
            return sorted(hits)[0]
    return None


def font_name() -> str:
    path = _font_path("black") or "default"
    return path.rsplit("/", 1)[-1]


@lru_cache(maxsize=64)
def font(size: int, weight: str = "black") -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    path = _font_path(weight)
    return ImageFont.truetype(path, size) if path else ImageFont.load_default(size)
