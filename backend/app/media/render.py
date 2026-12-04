"""Scene renderer: Pillow draws each frame, FFmpeg encodes it.

Chosen over a headless-browser renderer (Remotion) to keep compute low: no
Chromium, and a 10-second Short renders in seconds on a laptop CPU. Each
scene is encoded to its own clip and cached by a hash of everything that
affects it, so a correction re-renders only the scenes that changed.
"""
from __future__ import annotations

import hashlib
import json
import math
import re
import subprocess
from functools import lru_cache
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

from app.media import sprites
from app.media.beats import icon_2d
from app.media.identity import FPS, H, PALETTES, W, font

RENDER_VERSION = 2  # v2: 60 fps, eased camera on the content layer only, fade-out at scene ends
CAPTION_Y = 1530
FADE_OUT_S = 0.3
X264 = ["-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p", "-r", str(FPS)]


def ease_out(x: float) -> float:
    x = min(1.0, max(0.0, x))
    return 1 - (1 - x) ** 3


def smoothstep(x: float) -> float:
    x = min(1.0, max(0.0, x))
    return x * x * (3 - 2 * x)


def ease_back(x: float) -> float:
    x = min(1.0, max(0.0, x))
    c = 1.70158
    return 1 + (c + 1) * (x - 1) ** 3 + c * (x - 1) ** 2


@lru_cache(maxsize=4)
def background(style: str) -> Image.Image:
    return _background(style).convert("RGBA")


def _background(style: str) -> Image.Image:
    p = PALETTES[style]
    t = np.linspace(0, 1, H)[:, None, None]
    grad = (np.array(p.bg_top) * (1 - t) + np.array(p.bg_bottom) * t).astype(np.uint8)
    img = Image.fromarray(np.repeat(grad, W, axis=1), "RGB")
    d = ImageDraw.Draw(img)
    if style == "educational_3d":  # faint isometric grid
        col = tuple(min(255, v + 18) for v in p.bg_bottom)
        for k in range(-H, W + H, 120):
            d.line([(k, 0), (k + H * 0.577, H)], fill=col, width=2)
            d.line([(k, 0), (k - H * 0.577, H)], fill=col, width=2)
    return img


@lru_cache(maxsize=4)
def vignette() -> Image.Image:
    y, x = np.ogrid[:H, :W]
    r = np.sqrt(((x - W / 2) / (W / 2)) ** 2 + ((y - H / 2) / (H / 2)) ** 2)
    a = (np.clip(r - 0.55, 0, 1) * 330).clip(0, 210).astype(np.uint8)
    return Image.fromarray(a, "L")


@lru_cache(maxsize=256)
def fit_text(text: str, max_w: int, max_size: int, min_size: int = 54, max_lines: int = 3, weight: str = "black"):
    """Largest font size at which `text` wraps into at most `max_lines` lines of width `max_w`."""
    words = text.split()
    size = max_size
    while True:
        f = font(size, weight)
        lines, cur = [], ""
        for w in words:
            trial = f"{cur} {w}".strip()
            if f.getlength(trial) <= max_w or not cur:
                cur = trial
            else:
                lines.append(cur)
                cur = w
        if cur:
            lines.append(cur)
        widest = max((f.getlength(l) for l in lines), default=0)
        if (len(lines) <= max_lines and widest <= max_w) or size <= min_size:
            return f, lines
        size -= 6


def draw_lines(d: ImageDraw.ImageDraw, lines, f, cy: float, fill, stroke=0, stroke_fill=(0, 0, 0), spacing=1.12):
    lh = f.size * spacing
    top = cy - lh * len(lines) / 2 + lh / 2
    for i, line in enumerate(lines):
        d.text((W / 2, top + i * lh), line, font=f, fill=fill, anchor="mm", stroke_width=stroke, stroke_fill=stroke_fill)


def _parse_number(s: str) -> tuple[float, int] | None:
    m = re.search(r"\d[\d,]*(?:\.\d+)?", s or "")
    if not m:
        return None
    raw = m.group(0).replace(",", "")
    return float(raw), (len(raw.split(".")[1]) if "." in raw else 0)


def _count_up(number: str, k: float) -> str:
    parsed = _parse_number(number)
    if not parsed or k >= 1:
        return number
    val, dec = parsed
    cur = val * ease_out(k)
    shown = f"{cur:,.{dec}f}" if "," in number else f"{cur:.{dec}f}"
    return re.sub(r"\d[\d,]*(?:\.\d+)?", shown, number, count=1)


def caption_chunks(words: list[dict], max_words: int = 3) -> list[list[dict]]:
    chunks, cur = [], []
    for w in words:
        cur.append(w)
        if len(cur) >= max_words or re.search(r"[.!?,;:]$", w["word"]):
            chunks.append(cur)
            cur = []
    if cur:
        chunks.append(cur)
    return chunks


GOLD = (255, 214, 10)
_EMPHASIS = re.compile(r"\d|[$%€£]|^[A-Z]{3,}[.,!?]*$")


def _is_emphasis(word: str) -> bool:
    return bool(_EMPHASIS.search(word))


def draw_captions(img: Image.Image, chunks: list[list[dict]], t: float, accent) -> None:
    """Karaoke captions: the spoken word pops (bigger, accent colour), numbers/SHOUTED words are gold,
    each chunk pops in, with a heavy outline and soft shadow so it reads on any background."""
    for i, ch in enumerate(chunks):
        end = chunks[i + 1][0]["start"] if i + 1 < len(chunks) else ch[-1]["end"] + 0.6
        if ch[0]["start"] <= t < end:
            break
    else:
        return
    words = [w["word"].upper() for w in ch]
    f, _ = fit_text(" ".join(words), 900, 104, 60, max_lines=1, weight="black")
    space = f.getlength(" ") * 1.1
    total = sum(f.getlength(w) for w in words) + space * (len(words) - 1)
    pad, bh = 40, 190
    layer = Image.new("RGBA", (int(total) + 2 * pad, bh), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    x, cy = pad, bh // 2
    for raw, w in zip(ch, words):
        active = raw["start"] <= t < raw["end"] + 0.05
        col = accent if active else (GOLD if _is_emphasis(raw["word"]) else (255, 255, 255))
        d.text((x + 4, cy + 9), w, font=f, fill=(0, 0, 0, 150), anchor="lm", stroke_width=12, stroke_fill=(0, 0, 0, 150))
        d.text((x, cy), w, font=f, fill=col, anchor="lm", stroke_width=10, stroke_fill=(0, 0, 0))
        x += f.getlength(w) + space
    k = min(1.0, (t - ch[0]["start"]) / 0.12)
    scale = 0.82 + 0.18 * ease_back(k) if k < 1 else 1.0
    if abs(scale - 1) > 0.005:
        layer = layer.resize((max(1, int(layer.width * scale)), max(1, int(layer.height * scale))), Image.BILINEAR)
    base = img.convert("RGBA") if img.mode != "RGBA" else img
    base.alpha_composite(layer, (int(W / 2 - layer.width / 2), int(CAPTION_Y - layer.height / 2)))
    if base is not img:
        img.paste(base.convert(img.mode))


def _paste_center(frame: Image.Image, sprite: Image.Image, cx: float, cy: float, scale: float = 1.0, alpha: float = 1.0):
    if scale <= 0.01 or alpha <= 0.01:
        return
    if abs(scale - 1) > 0.01:
        sprite = sprite.resize((max(1, int(sprite.width * scale)), max(1, int(sprite.height * scale))), Image.BILINEAR)
    if alpha < 0.99:
        sprite = sprite.copy()
        sprite.putalpha(sprite.getchannel("A").point(lambda v: int(v * alpha)))
    frame.alpha_composite(sprite, (int(cx - sprite.width / 2), int(cy - sprite.height / 2)))


def draw_scene_frame(scene: dict, style: str, t: float, words: list[dict], chunks: list | None = None) -> Image.Image:
    """Render one frame at absolute time t (seconds)."""
    p = PALETTES[style]
    # frame_range() rounds to whole frames, so a scene's first frame can fall a few ms before start_s
    local = max(0.0, t - scene["start_s"])
    span = max(0.1, scene["end_s"] - scene["start_s"])
    k_in = local / 0.45
    trans = scene.get("transition", "fade")
    e = 1.0 if trans == "cut" else (ease_back(k_in) if trans == "pop" else ease_out(k_in))
    alpha = e if trans == "fade" else 1.0
    if trans != "cut":  # ease the content out at the end too, so scenes dissolve instead of popping off
        alpha *= smoothstep((scene["end_s"] - t) / FADE_OUT_S)
    dy = (1 - e) * 260 if trans == "slide_up" else 0
    scale = e if trans == "pop" else 1.0

    frame = background(style).copy()
    d = ImageDraw.Draw(frame, "RGBA")
    if style == "motion_graphics_2d":  # slow floating dots
        for i in range(6):
            r = 30 + 18 * (i % 3)
            x = (i * 197 + 40 * math.sin(t * 0.7 + i)) % W
            y = (1800 - ((t * 40 + i * 330) % 2000))
            d.ellipse([x - r, y - r, x + r, y + r], outline=p.secondary + (90,), width=5)

    tpl, emph = scene.get("template", "icon"), scene.get("emphasis", "")
    icon_name = scene.get("icon", "star")
    beat = next((b for b in scene.get("beats") or [] if b["start_s"] <= t < b["end_s"]), None)
    if beat:  # the icon follows what the voice says now, with a small pop when it changes
        icon_name = icon_2d(beat["action"], beat.get("icon") or icon_name)
        if beat["start_s"] > scene["start_s"] + 0.05:
            scale *= 0.85 + 0.15 * ease_back(min(1.0, (t - beat["start_s"]) / 0.35))
    # Content goes on its own layer so the camera move and fades touch only the
    # content, never the background: no jump in the background between scenes.
    layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ld = ImageDraw.Draw(layer)
    if tpl == "big_number" and scene.get("number"):
        f, lines = fit_text(_count_up(scene["number"], local / 0.9), 960, 300, 120, max_lines=1)
        draw_lines(ld, lines, f, 670 + dy, p.accent, stroke=0)
        if emph:
            f2, l2 = fit_text(emph, 900, 96, 54, max_lines=2)
            draw_lines(ld, l2, f2, 1010 + dy, p.text)
        _paste_center(layer, sprites.icon(icon_name, style, 220), W / 2, 330 + dy, scale)
    elif tpl == "mascot":
        talk = any(w["start"] <= t < w["end"] for w in words) and int(t * 7) % 2 == 0
        blink = (t % 3.1) < 0.12
        bob = 14 * math.sin(t * 3)
        _paste_center(layer, sprites.mascot(style, 380, blink, talk), 290, 1080 + bob + dy, scale)
        bubble = [110, 300, 970, 820]
        ld.rounded_rectangle([bubble[0], bubble[1] + dy, bubble[2], bubble[3] + dy], 60, fill=(255, 255, 255, 240))
        ld.polygon([(330, 820 + dy), (430, 820 + dy), (300, 930 + dy)], fill=(255, 255, 255, 240))
        if emph:
            f, lines = fit_text(emph, 760, 120, 56, max_lines=3)
            draw_lines(ld, lines, f, 560 + dy, (20, 20, 30))
        _paste_center(layer, sprites.icon(icon_name, style, 260), 780, 1080 + dy, scale)
    elif tpl == "title":
        _paste_center(layer, sprites.icon(icon_name, style, 420), W / 2, 520 + dy, scale)
        if emph:
            f, lines = fit_text(emph.upper(), 940, 150, 64, max_lines=3)
            draw_lines(ld, lines, f, 1030 + dy, p.text, stroke=0)
    else:  # icon
        bob = 10 * math.sin(t * 2.2)
        _paste_center(layer, sprites.icon(icon_name, style, 620), W / 2, 700 + bob + dy, scale)
        if emph:
            f, lines = fit_text(emph, 920, 120, 56, max_lines=2)
            draw_lines(ld, lines, f, 1170 + dy, p.accent)
    cam = scene.get("camera", "static")
    if cam != "static":
        k = smoothstep(local / span)  # starts and ends at rest instead of a constant crawl
        z = {"zoom_in": 1 + 0.08 * k, "zoom_out": 1.08 - 0.08 * k, "drift_up": 1.06}[cam]
        cy = H / 2 + (40 - 80 * k if cam == "drift_up" else 0)
        bw, bh = W / z, H / z
        layer = layer.resize((W, H), Image.BICUBIC, box=(W / 2 - bw / 2, cy - bh / 2, W / 2 + bw / 2, cy + bh / 2))
    if alpha < 0.995:
        layer.putalpha(layer.getchannel("A").point(lambda v: int(v * alpha)))
    if alpha > 0.005:
        frame.alpha_composite(layer)

    frame = frame.convert("RGB")
    if style == "cinematic":
        frame.paste((0, 0, 0), (0, 0, W, H), vignette())
    draw_captions(frame, chunks if chunks is not None else caption_chunks(words), t, p.accent)
    return frame


def scene_key(scene: dict, style: str, words: list[dict]) -> str:
    keep = {k: scene.get(k) for k in ("template", "emphasis", "number", "icon", "camera", "transition", "start_s", "end_s", "beats")}
    blob = json.dumps([RENDER_VERSION, style, keep, words], sort_keys=True, default=str)
    return hashlib.sha256(blob.encode()).hexdigest()[:24]


def frame_range(start_s: float, end_s: float) -> range:
    return range(round(start_s * FPS), round(end_s * FPS))


def render_scene(scene: dict, style: str, words: list[dict], out: Path, ffmpeg: str = "ffmpeg") -> Path:
    """Encode one scene to an MP4 clip (video only). Returns the clip path."""
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(".part.mp4")
    cmd = [ffmpeg, "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
           "-r", str(FPS), "-i", "-", *X264, "-an", str(tmp)]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE)
    try:
        chunks = caption_chunks(words)
        for fi in frame_range(scene["start_s"], scene["end_s"]):
            proc.stdin.write(draw_scene_frame(scene, style, fi / FPS, words, chunks).tobytes())
        proc.stdin.close()
    except BrokenPipeError:
        pass
    err = proc.stderr.read().decode(errors="replace")
    if proc.wait() != 0:
        raise RuntimeError(f"ffmpeg failed rendering scene {scene.get('order')}: {err[-400:]}")
    tmp.replace(out)
    return out


def concat(clips: list[Path], out: Path, ffmpeg: str = "ffmpeg") -> Path:
    lst = out.with_suffix(".txt")
    lst.write_text("".join(f"file '{c.resolve()}'\n" for c in clips))
    subprocess.run([ffmpeg, "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(lst), "-c", "copy", str(out)],
                   check=True, capture_output=True)
    lst.unlink(missing_ok=True)
    return out
