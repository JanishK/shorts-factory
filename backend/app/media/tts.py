"""Narration with Piper (local, free) and word timings for captions.

Word timings come from the synthesis itself instead of a separate speech
recogniser: each sentence is synthesised on its own, its silence trimmed,
and its time split across words in proportion to their phoneme counts.
That is accurate enough for 2-3 word caption groups and costs nothing
extra, which is why Whisper is not needed in the default setup.
"""
from __future__ import annotations

import hashlib
import json
import re
import wave
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Protocol

import numpy as np

SENTENCE_GAP_S = 0.14
TAIL_S = 0.5

# Each personality is a Kokoro voice and pace (the default engine: far more
# natural than Piper) plus a Piper voice, speaker and pace used as the fallback
# when the Kokoro files are not downloaded. Change voices here if you prefer others.
PERSONALITIES: dict[str, dict] = {
    "curious_explainer": {"kokoro": "af_heart", "kokoro_speed": 1.0,
                          "voice": "en_US-ljspeech-high", "speaker": None, "length_scale": 0.95},
    "calm_narrator": {"kokoro": "af_bella", "kokoro_speed": 0.95,
                      "voice": "en_US-ljspeech-high", "speaker": None, "length_scale": 1.08},
    "energetic_host": {"kokoro": "am_michael", "kokoro_speed": 1.12,
                       "voice": "en_US-libritts_r-medium", "speaker": 20, "length_scale": 0.88},
    "documentary": {"kokoro": "bm_george", "kokoro_speed": 1.0,
                    "voice": "en_US-libritts_r-medium", "speaker": 90, "length_scale": 1.04},
}
# Kokoro-82M (Apache 2.0) ONNX files from the kokoro-onnx project, kept in
# PIPER_VOICES_DIR/kokoro. Download once: python -m app.media.download_voices
KOKORO_SUBDIR = "kokoro"
KOKORO_MODEL, KOKORO_VOICES = "kokoro-v1.0.int8.onnx", "voices-v1.0.bin"
KOKORO_URLS = {
    KOKORO_MODEL: "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/kokoro-v1.0.int8.onnx",
    KOKORO_VOICES: "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/voices-v1.0.bin",
}
KOKORO_LICENSE = "Kokoro-82M (Apache 2.0)"
# Licence of the recordings each voice was trained on. Check the voice's
# MODEL_CARD (downloaded next to it) before monetising.
VOICE_LICENSES = {
    "en_US-ljspeech-high": "Trained on LJ Speech (public domain)",
    "en_US-libritts_r-medium": "Trained on LibriTTS-R (CC BY 4.0: credit 'LibriTTS-R' in the description)",
}
# Credit lines a voice's licence asks for (added to the video description).
VOICE_CREDITS = {"en_US-libritts_r-medium": "Voice model trained on LibriTTS-R (CC BY 4.0)"}
VOICE_LICENSES.update({f"kokoro:{p['kokoro']}": KOKORO_LICENSE for p in PERSONALITIES.values()})
REQUIRED_VOICES = tuple(sorted({p["voice"] for p in PERSONALITIES.values()}))


class Backend(Protocol):
    sample_rate: int

    def sentence(self, text: str) -> np.ndarray: ...
    def weight(self, word: str) -> float: ...


def voice_files(voices_dir: str, voice: str) -> tuple[Path, Path]:
    model = Path(voices_dir) / f"{voice}.onnx"
    return model, Path(f"{model}.json")


def missing_voices(voices_dir: str) -> list[str]:
    return [v for v in REQUIRED_VOICES if not all(p.exists() for p in voice_files(voices_dir, v))]


def piper_installed() -> bool:
    try:
        import piper  # noqa: F401
        return True
    except Exception:  # noqa: BLE001
        return False


@lru_cache(maxsize=2)
def _load_voice(model_path: str):
    from piper import PiperVoice
    return PiperVoice.load(model_path)


class PiperBackend:
    def __init__(self, voices_dir: str, personality: str, speed: float = 1.0):
        from piper import SynthesisConfig
        spec = PERSONALITIES[personality]
        model, _ = voice_files(voices_dir, spec["voice"])
        if not model.exists():
            raise FileNotFoundError(f"Piper voice {spec['voice']} not found in {voices_dir}")
        self.voice = _load_voice(str(model))
        self.sample_rate = self.voice.config.sample_rate
        self.cfg = SynthesisConfig(speaker_id=spec["speaker"], length_scale=spec["length_scale"] / max(0.5, speed))

    def sentence(self, text: str) -> np.ndarray:
        parts = [c.audio_float_array for c in self.voice.synthesize(text, syn_config=self.cfg)]
        return np.concatenate(parts).astype(np.float32) if parts else np.zeros(0, np.float32)

    def weight(self, word: str) -> float:
        ph = self.voice.phonemize(word)
        return max(1.0, float(sum(len(s) for s in ph)))


def kokoro_files(voices_dir: str) -> tuple[Path, Path]:
    d = Path(voices_dir) / KOKORO_SUBDIR
    return d / KOKORO_MODEL, d / KOKORO_VOICES


def kokoro_ready(voices_dir: str) -> bool:
    if not all(p.exists() for p in kokoro_files(voices_dir)):
        return False
    try:
        import kokoro_onnx  # noqa: F401
        return True
    except Exception:  # noqa: BLE001
        return False


def active_voice(voices_dir: str, personality: str) -> str:
    """The voice model a personality narrates with right now: Kokoro if installed, else Piper."""
    spec = PERSONALITIES[personality]
    return f"kokoro:{spec['kokoro']}" if kokoro_ready(voices_dir) else spec["voice"]


@lru_cache(maxsize=1)
def _load_kokoro(model_path: str, voices_path: str):
    from kokoro_onnx import Kokoro
    return Kokoro(model_path, voices_path)


class KokoroBackend:
    sample_rate = 24000

    def __init__(self, voices_dir: str, personality: str, speed: float = 1.0):
        spec = PERSONALITIES[personality]
        model, voices = kokoro_files(voices_dir)
        self.kokoro = _load_kokoro(str(model), str(voices))
        self.voice = spec["kokoro"]
        self.lang = "en-gb" if self.voice.startswith("b") else "en-us"
        self.speed = min(2.0, max(0.5, spec["kokoro_speed"] * speed))

    def sentence(self, text: str) -> np.ndarray:
        audio, sr = self.kokoro.create(text, voice=self.voice, speed=self.speed, lang=self.lang)
        self.sample_rate = sr
        return np.asarray(audio, np.float32)

    def weight(self, word: str) -> float:
        # Spoken length tracks letters closely enough for 2-3 word caption groups.
        return max(1.0, float(len(re.sub(r"[^A-Za-z0-9]", "", word))))


# Spoken forms for words TTS gets wrong. Captions keep the original spelling.
# Add your own as {"written": "spoken"} in <MEDIA_ROOT>/pronunciations.json.
BUILTIN_PRONUNCIATIONS = {"C++": "C plus plus", "C#": "C sharp", "F#": "F sharp", "GIF": "jiff", "SQL": "sequel",
                          "AI": "A I", "GPU": "G P U", "CPU": "C P U", "USB": "U S B", "iOS": "i O S",
                          "Wi-Fi": "why fy", "vs.": "versus", "vs": "versus"}
_custom: dict[str, str] = {}


def load_pronunciations(path) -> None:
    """Load user rules (they override the built-ins). Missing or bad files are ignored."""
    _custom.clear()
    try:
        data = json.loads(Path(path).read_text())
        _custom.update({str(k): str(v) for k, v in data.items()})
    except Exception:  # noqa: BLE001
        pass


def pronunciations() -> dict[str, str]:
    return {**BUILTIN_PRONUNCIATIONS, **_custom}


def spoken_form(text: str) -> str:
    """Text as it is sent to the voice: rule terms replaced by how they are said."""
    for written, said in sorted(pronunciations().items(), key=lambda kv: -len(kv[0])):
        pat = r"(?<![\w])" + re.escape(written) + r"(?![\w])" if written[-1:].isalnum() else r"(?<![\w])" + re.escape(written)
        text = re.sub(pat, said, text)
    return text


def split_sentences(text: str) -> list[str]:
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+", text.strip()) if s.strip()]


def _trim(audio: np.ndarray, sr: int) -> np.ndarray:
    if not len(audio):
        return audio
    thr = 0.02 * float(np.max(np.abs(audio)) or 1)
    idx = np.flatnonzero(np.abs(audio) > thr)
    if not len(idx):
        return audio
    pad = int(0.03 * sr)
    return audio[max(0, idx[0] - pad): idx[-1] + pad]


@dataclass
class Narration:
    path: Path
    duration_s: float
    words: list[dict]
    sample_rate: int


def synthesize(text: str, backend: Backend, out: Path) -> Narration:
    sr = backend.sample_rate
    pieces, words, t = [], [], 0.15
    pieces.append(np.zeros(int(0.15 * sr), np.float32))
    for i, sent in enumerate(split_sentences(text)):
        audio = _trim(backend.sentence(spoken_form(sent)), sr)
        dur = len(audio) / sr
        toks = sent.split()
        weights = [backend.weight(re.sub(r"[^\w'-]", "", w) or w) for w in toks]
        total, acc = sum(weights), 0.0
        for w, wt in zip(toks, weights):
            start = t + dur * acc / total
            acc += wt
            words.append({"word": w, "start": round(start, 3), "end": round(t + dur * acc / total, 3)})
        pieces.append(audio)
        t += dur
        gap = SENTENCE_GAP_S if i < len(split_sentences(text)) - 1 else TAIL_S
        pieces.append(np.zeros(int(gap * sr), np.float32))
        t += gap
    audio = np.concatenate(pieces)
    peak = float(np.max(np.abs(audio)) or 1)
    write_wav(out, audio / peak * 0.9, sr)
    return Narration(out, round(len(audio) / sr, 3), words, sr)


def write_wav(path: Path, audio: np.ndarray, sr: int) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    pcm = (np.clip(audio, -1, 1) * 32767).astype(np.int16)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(pcm.tobytes())


def read_wav(path: Path) -> tuple[np.ndarray, int]:
    with wave.open(str(path), "rb") as w:
        sr, n, ch = w.getframerate(), w.getnframes(), w.getnchannels()
        data = np.frombuffer(w.readframes(n), np.int16).astype(np.float32) / 32767
    if ch > 1:
        data = data.reshape(-1, ch).mean(axis=1)
    return data, sr


def cache_key(text: str, personality: str, speed: float, voice: str | None = None) -> str:
    spec = PERSONALITIES[personality]
    return hashlib.sha256(json.dumps([text, spec, round(speed, 2), voice, pronunciations()], sort_keys=True).encode()).hexdigest()[:24]
