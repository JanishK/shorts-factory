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

# Each personality is a voice model, a speaker (for multi-speaker models) and a
# base pace. Listen to them once and change speakers here if you prefer others.
PERSONALITIES: dict[str, dict] = {
    "curious_explainer": {"voice": "en_US-ljspeech-high", "speaker": None, "length_scale": 0.95},
    "calm_narrator": {"voice": "en_US-ljspeech-high", "speaker": None, "length_scale": 1.08},
    "energetic_host": {"voice": "en_US-libritts_r-medium", "speaker": 20, "length_scale": 0.88},
    "documentary": {"voice": "en_US-libritts_r-medium", "speaker": 90, "length_scale": 1.04},
}
# Licence of the recordings each voice was trained on. Check the voice's
# MODEL_CARD (downloaded next to it) before monetising.
VOICE_LICENSES = {
    "en_US-ljspeech-high": "Trained on LJ Speech (public domain)",
    "en_US-libritts_r-medium": "Trained on LibriTTS-R (CC BY 4.0: credit 'LibriTTS-R' in the description)",
}
# Credit lines a voice's licence asks for (added to the video description).
VOICE_CREDITS = {"en_US-libritts_r-medium": "Voice model trained on LibriTTS-R (CC BY 4.0)"}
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
        audio = _trim(backend.sentence(sent), sr)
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


def cache_key(text: str, personality: str, speed: float) -> str:
    spec = PERSONALITIES[personality]
    return hashlib.sha256(json.dumps([text, spec, round(speed, 2)], sort_keys=True).encode()).hexdigest()[:24]
