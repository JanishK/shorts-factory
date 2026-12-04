"""Measurements of a rendered file with ffprobe/FFmpeg (used by Quality Control)."""
from __future__ import annotations

import json
import re
import subprocess


def probe(path: str, ffprobe: str = "ffprobe") -> dict:
    out = subprocess.run([ffprobe, "-v", "error", "-show_streams", "-show_format", "-of", "json", path],
                         capture_output=True, text=True, check=True).stdout
    data = json.loads(out)
    v = next((s for s in data["streams"] if s["codec_type"] == "video"), {})
    a = next((s for s in data["streams"] if s["codec_type"] == "audio"), {})
    num, _, den = (v.get("r_frame_rate") or "0/1").partition("/")
    return {
        "width": v.get("width"), "height": v.get("height"), "vcodec": v.get("codec_name"), "pix_fmt": v.get("pix_fmt"),
        "fps": round(float(num) / float(den or 1), 2) if num else None,
        "v_duration": float(v.get("duration", 0) or 0), "acodec": a.get("codec_name"),
        "a_duration": float(a.get("duration", 0) or 0), "sample_rate": int(a.get("sample_rate", 0) or 0),
        "duration": float(data.get("format", {}).get("duration", 0) or 0),
    }


def media_stats(path: str, ffmpeg: str = "ffmpeg") -> dict:
    """Integrated loudness, true peak, long silences, black and frozen stretches in one decode."""
    res = subprocess.run([ffmpeg, "-hide_banner", "-nostats", "-i", path,
                          "-af", "ebur128=peak=true,silencedetect=n=-45dB:d=1.0",
                          "-vf", "blackdetect=d=0.5:pic_th=0.995:pix_th=0.03,freezedetect=n=-60dB:d=2.0", "-f", "null", "-"],
                         capture_output=True, text=True)
    err = res.stderr
    summary = err[err.rfind("Summary:"):] if "Summary:" in err else ""
    i = re.search(r"I:\s+(-?[\d.]+|-inf) LUFS", summary)
    tp = re.search(r"Peak:\s+(-?[\d.]+|-inf) dBFS", summary)
    to_f = lambda m: float(m.group(1)) if m and m.group(1) != "-inf" else None  # noqa: E731
    return {
        "lufs": to_f(i), "true_peak": to_f(tp),
        "silences": [float(x) for x in re.findall(r"silence_duration: ([\d.]+)", err)],
        "black": [float(x) for x in re.findall(r"black_duration:([\d.]+)", err)],
        "frozen": [float(x) for x in re.findall(r"freeze_duration: ([\d.]+)", err)],
    }
