"""Agent 7: Video Production.

Renders each storyboard scene (Pillow + FFmpeg, cached per scene), joins
them, mixes narration with a ducked music bed and transition sounds,
normalises loudness to -14 LUFS and writes a 1080x1920 H.264/AAC MP4 plus a
cover frame. Every asset used is recorded with its licence.
"""
from __future__ import annotations

import json
import re
import subprocess
import time
from pathlib import Path

from app.agents._common import current_video, video_storyboard, video_voiceover
from app.config import get_settings
from app.media import audio, render, render3d, tts
from app.media.beats import time_beats
from app.media.identity import font_name
from app.orchestrator.base import BaseAgent, PermanentError, StageContext, StageResult, TransientError, WaitForExternal

CACHE_DAYS = 14
TARGET_LUFS, TARGET_TP = -14.0, -1.5


def loudnorm_two_pass(src: Path, dst: Path, ffmpeg: str) -> dict:
    """Measure, then apply linear loudness normalisation (audio only, cheap)."""
    first = subprocess.run([ffmpeg, "-hide_banner", "-i", str(src), "-af",
                            f"loudnorm=I={TARGET_LUFS}:TP={TARGET_TP}:LRA=11:print_format=json", "-f", "null", "-"],
                           capture_output=True, text=True)
    m = re.search(r"\{[^{}]*\"input_i\"[^{}]*\}", first.stderr, re.S)
    if not m:
        raise TransientError("Could not measure loudness")
    meas = json.loads(m.group(0))
    af = (f"loudnorm=I={TARGET_LUFS}:TP={TARGET_TP}:LRA=11:measured_I={meas['input_i']}:measured_TP={meas['input_tp']}:"
          f"measured_LRA={meas['input_lra']}:measured_thresh={meas['input_thresh']}:offset={meas['target_offset']}:linear=true")
    subprocess.run([ffmpeg, "-y", "-loglevel", "error", "-i", str(src), "-af", af, "-ar", "48000", str(dst)],
                   check=True, capture_output=True)
    return meas


def prune_cache(folder: Path, days: int = CACHE_DAYS) -> int:
    cutoff, n = time.time() - days * 86400, 0
    for f in folder.glob("*"):
        if f.is_file() and f.stat().st_mtime < cutoff:
            f.unlink(missing_ok=True)
            n += 1
    return n


class VideoProductionAgent(BaseAgent):
    key, name, phase = "video_production", "Video Production", 3
    description = "Renders scenes with the built-in animation renderer, adds word-by-word captions, original music and sound effects, and encodes a 1080x1920 H.264 MP4."
    requires, implemented = ("renderer", "ffmpeg"), True

    def _render_3d(self, ctx: StageContext, video, sb, vo, style: str, out_dir: Path, media: Path, ffmpeg: str) -> Path | None:
        """Use the Blender clip when it is ready; None means "render with the 2D renderer instead"."""
        scenes = [{**s.direction, "start_s": s.start_s, "end_s": s.end_s} for s in sb.scenes]
        job = render3d.build_job(style, scenes, vo.word_timings, vo.duration_s or 0)
        key = render3d.job_key(job)
        clip = render3d.clip_path(media, key)
        if not clip.exists():
            err = render3d.worker_error(media, key)
            if err:
                ctx.log("warn", f"3D render failed ({err}); using the 2D renderer")
                return None
            path = render3d.request(media, job, key, video.id)
            waited = render3d.waiting_seconds(path)
            if waited > ctx.settings["renderer_3d_wait_hours"] * 3600:
                ctx.log("warn", f"3D renderer has not picked this up in {waited / 3600:.0f} h; using the 2D renderer. "
                                "Is the Blender worker scheduled? See tools/blender/README.md")
                return None
            pr = render3d.job_progress(media, key)
            now = f"{pr['percent']}% rendered" if pr["state"] == "rendering" else "checking the scene" if pr["state"] == "checking" else f"queued {waited / 60:.0f} min ago"
            raise WaitForExternal(f"Waiting for the 3D renderer (job {key[:8]}, {now})",
                                  retry_in=120 if pr["state"] in ("rendering", "checking") else 1800)
        silent = out_dir / "video_only.mp4"
        try:
            render3d.add_captions(clip, silent, vo.word_timings, style, ffmpeg)
        except (RuntimeError, OSError) as e:
            raise TransientError(str(e)) from e
        for s in sb.scenes:
            s.render_status, s.asset_path = "rendered", str(clip)
        clip.touch()
        ctx.log("info", f"3D clip {key[:8]} captioned")
        return silent

    def run(self, ctx: StageContext) -> StageResult:
        db, cfg = ctx.db, get_settings()
        ffmpeg = cfg.ffmpeg_binary
        video = current_video(ctx)
        sb = video_storyboard(ctx, video)
        vo = video_voiceover(ctx, video)
        style = sb.animation_style
        media = Path(cfg.media_root)
        out_dir = media / "videos" / str(video.id)
        scene_cache = media / "cache" / "scenes"
        out_dir.mkdir(parents=True, exist_ok=True)
        video.status = "rendering"

        rendered = reused = 0
        silent = None
        rendered3d = False
        if ctx.settings.get("renderer") == "3d":
            silent = self._render_3d(ctx, video, sb, vo, style, out_dir, media, ffmpeg)  # may raise WaitForExternal
        rendered3d = silent is not None
        if silent is None:
            clips = []
            for s in sb.scenes:
                words = [w for w in vo.word_timings if s.start_s <= w["start"] < s.end_s]
                spec = {**s.direction, "order": s.order, "start_s": s.start_s, "end_s": s.end_s}
                spec["beats"] = time_beats(spec, words)
                path = scene_cache / f"{render.scene_key(spec, style, words)}.mp4"
                if path.exists():
                    path.touch()
                    reused += 1
                else:
                    try:
                        render.render_scene(spec, style, words, path, ffmpeg)
                    except (RuntimeError, OSError) as e:
                        raise TransientError(str(e)) from e
                    rendered += 1
                s.render_status, s.asset_path = "rendered", str(path)
                clips.append(path)
            silent = render.concat(clips, out_dir / "video_only.mp4", ffmpeg)
            ctx.log("info", f"{rendered} scene(s) rendered, {reused} reused from cache")

        voice, sr = tts.read_wav(Path(vo.file_path))
        assets = [{"kind": "voice", "path": vo.file_path, "source": f"Piper voice {vo.voice_model}",
                   "license": tts.VOICE_LICENSES.get(vo.voice_model, ""),
                   "attribution": tts.VOICE_CREDITS.get(vo.voice_model, "")},
                  {"kind": "visuals", "path": None,
                   "source": "Blender 3D renderer (original shapes and mascot)" if rendered3d else "Built-in renderer (original shapes and mascot)",
                   "license": "Original artwork generated by Shorts Factory"},
                  {"kind": "font", "path": None, "source": font_name(),
                   "license": "SIL Open Font License (Inter) / Bitstream Vera licence (DejaVu)"}]
        music, source = None, ctx.settings["music_source"]
        if source == "library":
            tracks = audio.library_tracks(cfg.media_root)
            if tracks:
                track = tracks[video.id % len(tracks)]
                music = audio.load_audio(track["path"], sr, ffmpeg)
                assets.append({"kind": "music", "path": track["path"], "source": track.get("source_url", ""),
                               "license": track["license"], "attribution": track.get("attribution", "")})
            else:
                ctx.log("warn", "no licensed tracks in the music library; using generated music")
                source = "generated"
        if source == "generated":
            music = audio.music_bed(len(voice) / sr, sr, style, seed=video.id)
            assets.append({"kind": "music", "path": None, "source": "generated", "license": audio.GENERATED_LICENSE})
        sfx = [(s.start_s, "pop" if s.direction.get("transition") == "pop" else "whoosh")
               for s in sb.scenes if s.direction.get("transition") != "cut"]
        if sfx:
            assets.append({"kind": "sfx", "path": None, "source": "generated", "license": audio.GENERATED_LICENSE})
        mixed = audio.mix(voice, sr, music, sfx)
        mix_raw, mix_norm = out_dir / "mix_raw.wav", out_dir / "mix.wav"
        tts.write_wav(mix_raw, mixed, sr)
        meas = loudnorm_two_pass(mix_raw, mix_norm, ffmpeg)
        mix_raw.unlink(missing_ok=True)

        final, thumb = out_dir / "final.mp4", out_dir / "cover.jpg"
        res = subprocess.run([ffmpeg, "-y", "-loglevel", "error", "-i", str(silent), "-i", str(mix_norm),
                              "-map", "0:v", "-map", "1:a", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-ar", "48000",
                              "-shortest", "-movflags", "+faststart", str(final)], capture_output=True, text=True)
        if res.returncode != 0:
            raise TransientError(f"ffmpeg mux failed: {res.stderr[-300:]}")
        first = sb.scenes[0]
        at = min(first.end_s - 0.05, first.start_s + 1.0)
        subprocess.run([ffmpeg, "-y", "-loglevel", "error", "-ss", f"{max(0, at):.2f}", "-i", str(final),
                        "-frames:v", "1", "-q:v", "3", str(thumb)], capture_output=True)
        silent.unlink(missing_ok=True)
        pruned = prune_cache(scene_cache)

        video.file_path, video.thumbnail_path = str(final), str(thumb) if thumb.exists() else None
        video.width, video.height, video.status = render.W, render.H, "rendered"
        video.assets = assets
        if not final.exists():
            raise PermanentError("Render finished without an output file")
        ctx.log("info", f"rendered {final.name}: loudness before normalising {meas['input_i']} LUFS"
                        f"{f', pruned {pruned} old cache files' if pruned else ''}")
        return StageResult(output={"file": str(final), "renderer": "3d" if rendered3d else "2d", "scenes_rendered": rendered, "scenes_reused": reused})
