"""Agent 6: Voiceover.

Narrates the current script with Piper (local, free) in the configured voice
personality and speed, records word timings for captions, and re-times the
storyboard's scenes to the real audio. Identical narration is reused from
the cache instead of being synthesised again.
"""
from __future__ import annotations

import json
import shutil
from pathlib import Path

from app.agents._common import current_video, video_script, video_storyboard
from app.config import get_settings
from app import learned, learning
from app.media import tts
from app.models import Voiceover
from app.orchestrator.base import BaseAgent, PermanentError, StageContext, StageResult


def get_backend(personality: str, speed: float) -> tts.Backend:
    """Overridden in tests; Kokoro when its files are present, otherwise Piper."""
    voices_dir = get_settings().piper_voices_dir
    if tts.kokoro_ready(voices_dir):
        return tts.KokoroBackend(voices_dir, personality, speed)
    return tts.PiperBackend(voices_dir, personality, speed)


def active_voice(personality: str) -> str:
    """Overridden in tests together with get_backend."""
    return tts.active_voice(get_settings().piper_voices_dir, personality)


def retime(scenes, words: list[dict], total: float) -> list[tuple[float, float]]:
    """Scene boundaries snapped to word starts, in proportion to each scene's narration length."""
    counts = [max(1, len(s.narration_segment.split())) for s in scenes]
    n = len(words)
    bounds, acc = [0.0], 0
    for c in counts[:-1]:
        acc += c
        idx = min(n - 1, max(1, round(acc * n / sum(counts))))
        bounds.append(max(bounds[-1] + 0.4, round(words[idx]["start"] - 0.08, 3)))
    bounds.append(total)
    return [(bounds[i], bounds[i + 1]) for i in range(len(scenes))]


class VoiceoverAgent(BaseAgent):
    key, name, phase = "voiceover", "Voiceover", 3
    description = "Narrates the script locally with Kokoro (Piper as fallback) in the chosen voice and speed, records word timings for captions and re-times the scenes to the audio."
    requires, implemented = ("piper",), True

    def run(self, ctx: StageContext) -> StageResult:
        db = ctx.db
        video = current_video(ctx)
        script = video_script(ctx, video)
        sb = video_storyboard(ctx, video)
        personality = ctx.settings["voice_personality"]
        if personality == "auto":
            # Keep the variant on a rework; otherwise rotate through a running voice experiment.
            personality = video.voice_personality or learning.assign(db, "voice_personality") or "curious_explainer"
        if personality not in tts.PERSONALITIES:
            raise PermanentError(f"Unknown voice personality {personality}")
        speed = float(ctx.settings["voice_speed"])
        voice_model = active_voice(personality)
        media = Path(get_settings().media_root)

        tts.load_pronunciations(media / "pronunciations.json")
        key = tts.cache_key(script.voiceover_text, personality, speed, voice_model)
        cached_wav, cached_meta = media / "cache" / "voice" / f"{key}.wav", media / "cache" / "voice" / f"{key}.json"
        out = media / "videos" / str(video.id) / "voice.wav"
        out.parent.mkdir(parents=True, exist_ok=True)
        if cached_wav.exists() and cached_meta.exists():
            meta = json.loads(cached_meta.read_text())
            shutil.copyfile(cached_wav, out)
            narration = tts.Narration(out, meta["duration_s"], meta["words"], meta["sample_rate"])
            ctx.log("info", "narration reused from cache (no synthesis)")
        else:
            narration = tts.synthesize(script.voiceover_text, get_backend(personality, speed), out)
            cached_wav.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(out, cached_wav)
            cached_meta.write_text(json.dumps({"duration_s": narration.duration_s, "words": narration.words,
                                               "sample_rate": narration.sample_rate}))
        if not narration.words:
            raise PermanentError("Narration produced no words")

        limit = max(60, learned.effective_duration(ctx.settings) * 2 + 6)
        if narration.duration_s > limit:
            raise PermanentError(f"Narration is {narration.duration_s:.1f}s, over the {limit}s limit")

        for scene, (a, b) in zip(sb.scenes, retime(sb.scenes, narration.words, narration.duration_s)):
            scene.start_s, scene.end_s, scene.render_status = a, b, "pending"
        vo = Voiceover(script_id=script.id, voice_personality=personality, voice_model=voice_model, speed=speed,
                       file_path=str(out), duration_s=narration.duration_s, word_timings=narration.words, status="ready")
        db.add(vo)
        db.flush()
        video.voiceover_id, video.voice_personality, video.duration_s = vo.id, personality, narration.duration_s
        ctx.log("info", f"narration {narration.duration_s:.1f}s, {len(narration.words)} words, voice {voice_model}")
        return StageResult(output={"voiceover_id": vo.id, "duration_s": narration.duration_s})
