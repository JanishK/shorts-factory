"""Phase 3: storyboard, narration, rendering and quality control.

Rendering, mixing and probing use the real FFmpeg. Piper voice files are not
available in tests, so a tone-per-word backend stands in for the voice.
"""
import json
import subprocess
from pathlib import Path

import numpy as np
import pytest

from app.agents import animation_director as dir_mod
from app.agents import quality_control as qc_mod
from app.agents import marketing as mkt_mod
from app.agents import seo as seo_mod
from app.agents import voiceover as vo_mod
from app.config import get_settings
from app.media import audio, render, tts
from app.media.probe import media_stats, probe
from app.models import AnimationScene, Script, Storyboard, Video, Voiceover
from app.orchestrator import engine
from app.orchestrator.base import BudgetExceeded
from tests.test_phase2 import GOOD_SCRIPT, SCRIPT_KEYS, drain, fake_llm, make_idea, use_llm

DIR_KEYS = tuple(sorted(dir_mod.SCHEMA["properties"]))
DIR_REPLY = {"style": "educational_3d", "scenes": [
    {"template": "title", "emphasis": "Survived open space", "number": "", "icon": "planet", "camera": "zoom_in", "transition": "pop"},
    {"template": "big_number", "emphasis": "days in a vacuum", "number": "10", "icon": "clock", "camera": "static", "transition": "slide_up"},
    {"template": "mascot", "emphasis": "Then: babies!", "number": "", "icon": "leaf", "camera": "drift_up", "transition": "fade"},
]}


SEO_KEYS = tuple(sorted(seo_mod.SCHEMA["properties"]))
SEO_REPLY = {"titles": ["The tiny animal that survived open space", "SHOCKING space animal!!!", "It lasted 30 days in space"],
             "summary": "Tardigrades spent 10 days in the vacuum of space in 2007 and survived.",
             "hashtags": ["#science", "tardigrades", "#Shorts"], "keywords": ["tardigrades", "water bears", "space biology"]}


MKT_KEYS = tuple(sorted(mkt_mod.SCHEMA["properties"]))
MKT_REPLY = {"tiktok": "This animal survived open space for 10 days", "instagram": "Tardigrades survived 10 days in the vacuum of space.",
             "x": "Like and subscribe! Tardigrades in space", "reddit_title": "Tardigrades survived 10 days of open space in 2007"}


class ToneVoice:
    """One short tone per word: realistic pacing (~3 words/s) without a voice model."""
    sample_rate = 22050

    def sentence(self, text):
        sr, out = self.sample_rate, []
        for i, w in enumerate(text.split()):
            n = int((0.12 + 0.035 * len(w)) * sr)
            t = np.arange(n) / sr
            out += [0.6 * np.sin(2 * np.pi * (180 + 20 * (i % 5)) * t) * np.hanning(n), np.zeros(int(0.05 * sr))]
        return np.concatenate(out).astype(np.float32)

    def weight(self, word):
        return float(len(word))


@pytest.fixture
def media(tmp_path, monkeypatch):
    monkeypatch.setattr(get_settings(), "media_root", str(tmp_path))
    return tmp_path


def production_registry(monkeypatch, fake):
    from app.orchestrator import registry
    use_llm(monkeypatch, fake)
    monkeypatch.setattr(dir_mod, "get_client", lambda: fake)
    monkeypatch.setattr(seo_mod, "get_client", lambda: fake)
    monkeypatch.setattr(mkt_mod, "get_client", lambda: fake)
    monkeypatch.setattr(vo_mod, "get_backend", lambda personality, speed: ToneVoice())
    for a in registry.REGISTRY.values():
        if a.key in ("research", "strategist", "scriptwriter", "animation_director", "voiceover", "seo", "marketing"):
            monkeypatch.setattr(a, "requires", ())
    return registry.REGISTRY


def p3_llm(**over):
    return fake_llm({DIR_KEYS: DIR_REPLY, SEO_KEYS: SEO_REPLY, MKT_KEYS: MKT_REPLY, **over})


# --------------------------------------------------------------------------- #
# Units
# --------------------------------------------------------------------------- #
def test_director_sanitize_keeps_valid_and_rejects_unsaid_numbers():
    fb = dir_mod.heuristic_plan([{"narration": "They lasted 10 days.", "visual": ""}])[0]
    assert fb["template"] == "big_number" and fb["number"] == "10" and fb["icon"] == "clock"
    d, fixes = dir_mod.sanitize({"template": "nope", "emphasis": "Lasted 30 days", "number": "30", "icon": "star",
                                 "camera": "zoom_out", "transition": "cut"}, "They lasted 10 days.", fb)
    assert d["template"] == "big_number" and d["number"] == "10"   # invalid template and unsaid number ignored
    assert d["icon"] == "star" and d["camera"] == "zoom_out" and d["emphasis"] != "Lasted 30 days" and fixes
    d, _ = dir_mod.sanitize({"template": "big_number", "number": ""}, "No numbers here at all.",
                            dir_mod.heuristic_plan([{"narration": "No numbers here at all."}])[0])
    assert d["template"] != "big_number"


def test_narration_timings_cover_every_word(tmp_path):
    text = "This animal survived open space. Tardigrades lasted 10 days!"
    n = tts.synthesize(text, ToneVoice(), tmp_path / "v.wav")
    assert [w["word"] for w in n.words] == text.split()
    assert all(a["end"] <= b["start"] + 1e-6 for a, b in zip(n.words, n.words[1:]))
    assert n.words[-1]["end"] < n.duration_s and 2 < n.duration_s < 6
    data, sr = tts.read_wav(n.path)
    assert sr == 22050 and abs(len(data) / sr - n.duration_s) < 0.01


def test_retime_is_contiguous_and_ends_with_audio():
    words = [{"word": f"w{i}", "start": i * 0.3, "end": i * 0.3 + 0.25} for i in range(12)]
    scenes = [AnimationScene(narration_segment="a b c d"), AnimationScene(narration_segment="e f g h i j"),
              AnimationScene(narration_segment="k l")]
    spans = vo_mod.retime(scenes, words, 4.0)
    assert spans[0][0] == 0 and spans[-1][1] == 4.0
    assert all(a[1] == b[0] for a, b in zip(spans, spans[1:]))
    assert spans[1][0] == pytest.approx(words[4]["start"] - 0.08)


def test_music_ducks_under_voice_and_library_needs_licences(tmp_path):
    sr = 8000
    voice = np.concatenate([np.zeros(sr), 0.5 * np.sin(np.arange(sr) * 0.3), np.zeros(sr)]).astype(np.float32)
    music = np.full(len(voice), 0.5, np.float32)
    m = audio.mix(voice, sr, music, [])
    quiet, under = np.abs(m[int(0.2 * sr):int(0.6 * sr)]).mean(), np.abs(m[int(1.4 * sr):int(1.6 * sr)] - voice[int(1.4 * sr):int(1.6 * sr)]).mean()
    assert under < quiet * 0.7
    bed = audio.music_bed(3.0, sr, "cinematic", seed=1)
    assert len(bed) == 3 * sr and np.max(np.abs(bed)) <= 0.81
    lib = tmp_path / "library" / "music"
    lib.mkdir(parents=True)
    (lib / "ok.mp3").write_bytes(b"x")
    (lib / "nolicence.mp3").write_bytes(b"x")
    (lib / "licenses.json").write_text(json.dumps({"ok.mp3": {"license": "CC BY 4.0", "attribution": "A. Artist"},
                                                   "nolicence.mp3": {"license": ""}}))
    assert [Path(t["path"]).name for t in audio.library_tracks(str(tmp_path))] == ["ok.mp3"]


def test_scene_render_and_cache_key(tmp_path):
    words = [{"word": "Ten", "start": 0.1, "end": 0.4}, {"word": "days.", "start": 0.4, "end": 0.8}]
    scene = {**DIR_REPLY["scenes"][1], "order": 0, "start_s": 0.0, "end_s": 1.0}
    frame = render.draw_scene_frame(scene, "motion_graphics_2d", 0.5, words)
    assert frame.size == (1080, 1920) and frame.mode == "RGB"
    clip = render.render_scene(scene, "cinematic", words, tmp_path / "s.mp4")
    info = probe(str(clip))
    assert (info["width"], info["height"], info["vcodec"]) == (1080, 1920, "h264")
    out = subprocess.run(["ffprobe", "-v", "error", "-count_frames", "-select_streams", "v", "-show_entries",
                          "stream=nb_read_frames", "-of", "csv=p=0", str(clip)], capture_output=True, text=True)
    assert int(out.stdout.strip()) == render.FPS
    k = render.scene_key(scene, "cinematic", words)
    assert k == render.scene_key(dict(scene), "cinematic", words)
    assert k != render.scene_key({**scene, "emphasis": "other"}, "cinematic", words)
    assert k != render.scene_key(scene, "educational_3d", words)


@pytest.mark.parametrize("camera", ["zoom_in", "zoom_out", "drift_up"])
def test_first_frame_rounded_before_scene_start_still_renders(camera):
    # round(4.669 * 30) = 140 -> t = 4.6667 s, a few ms before the scene starts
    scene = {"template": "icon", "icon": "planet", "emphasis": "Guitar solo", "camera": camera,
             "transition": "fade", "order": 2, "start_s": 4.669, "end_s": 8.723}
    first = render.frame_range(scene["start_s"], scene["end_s"])[0]
    assert first / render.FPS < scene["start_s"]
    frame = render.draw_scene_frame(scene, "motion_graphics_2d", first / render.FPS, [])
    assert frame.size == (1080, 1920)


def test_qc_scoring_points_to_the_right_stage():
    script = Script(hook=GOOD_SCRIPT["hook"], body=GOOD_SCRIPT["body"], payoff=GOOD_SCRIPT["payoff"],
                    voiceover_text=" ".join(GOOD_SCRIPT[k] for k in ("hook", "body", "payoff")),
                    scene_breakdown=GOOD_SCRIPT["scenes"])
    words = [{"word": w, "start": i * 0.35, "end": i * 0.35 + 0.3} for i, w in enumerate(script.voiceover_text.split())]
    vo = Voiceover(duration_s=8.6, word_timings=words)
    scenes = [AnimationScene(order=0, start_s=0, end_s=4, direction={"emphasis": "x"}, render_status="rendered"),
              AnimationScene(order=1, start_s=4, end_s=8.6, direction={"number": "10"}, render_status="rendered")]
    good_info = {"width": 1080, "height": 1920, "vcodec": "h264", "pix_fmt": "yuv420p", "fps": float(render.FPS), "acodec": "aac",
                 "duration": 8.62, "v_duration": 8.6, "a_duration": 8.62, "sample_rate": 48000}
    stats = {"lufs": -14.1, "true_peak": -1.6, "silences": [], "black": []}
    facts = "Tardigrades can survive in the vacuum of space for 10 days. The experiment flew in 2007."
    kw = dict(script=script, voiceover=vo, scenes=scenes, assets=[{"kind": "music", "license": "x"}], facts_text=facts, target_s=8)
    checks = qc_mod.evaluate(info=good_info, stats=stats, **kw)
    assert sum(c["weight"] for c in checks) == 100 and all(c["passed"] for c in checks), [c for c in checks if not c["passed"]]
    bad = qc_mod.evaluate(info={**good_info, "width": 720}, stats={**stats, "lufs": -25.0}, **kw)
    failed = {c["key"] for c in bad if not c["passed"]}
    assert failed == {"format", "loudness"} and sum(c["weight"] for c in bad if c["passed"]) == 75
    lying = qc_mod.evaluate(info=good_info, stats=stats, **{**kw, "scenes": [*scenes[:1], AnimationScene(
        order=1, start_s=4, end_s=8.6, direction={"number": "99"}, render_status="rendered")]})
    assert {c["key"] for c in lying if not c["passed"]} == {"accuracy"}


# --------------------------------------------------------------------------- #
# End to end
# --------------------------------------------------------------------------- #
def test_full_production_renders_a_passing_video_then_reuses_scenes(db, media, monkeypatch):
    reg = production_registry(monkeypatch, p3_llm())
    idea = make_idea(db)
    run = engine.create_run(db, "production", video_idea_id=idea.id)
    db.commit()
    drain(db, reg)
    db.refresh(run)
    by = {e.stage: e for e in run.executions}
    for stage in ("scriptwriter", "animation_director", "voiceover", "video_production", "quality_control", "seo", "marketing"):
        assert by[stage].status == "succeeded", (stage, by[stage].status, by[stage].error)
    assert by["publishing"].status == "waiting" and run.status == "awaiting_approval"

    video = db.get(Video, run.video_id)
    assert video.status == "awaiting_approval" and video.qc_score >= 85, video.qc_report
    info = probe(video.file_path)
    assert (info["width"], info["height"], info["vcodec"], info["acodec"]) == (1080, 1920, "h264", "aac")
    assert abs(info["duration"] - db.get(Voiceover, video.voiceover_id).duration_s) < 0.15
    assert -16 <= media_stats(video.file_path)["lufs"] <= -12
    assert Path(video.thumbnail_path).exists()
    assert {a["kind"] for a in video.assets} >= {"voice", "music", "visuals", "font"} and all(a["license"] for a in video.assets)
    sb = db.get(Storyboard, video.storyboard_id)
    assert sb.animation_style == "educational_3d" and [s.direction["template"] for s in sb.scenes] == ["title", "big_number", "mascot"]
    assert all(s.render_status == "rendered" for s in sb.scenes)
    assert by["video_production"].output["scenes_rendered"] == 3

    # Re-render without changes: every scene comes from the cache.
    again = engine.create_run(db, "production", video_idea_id=idea.id, start_at="video_production", video_id=video.id)
    db.commit()
    drain(db, reg)
    db.refresh(again)
    vp = next(e for e in again.executions if e.stage == "video_production")
    assert again.executions[0].status == "skipped"
    assert vp.status == "succeeded" and vp.output["scenes_reused"] == 3 and vp.output["scenes_rendered"] == 0


def test_scene_edit_rerenders_only_that_scene(db, media, monkeypatch, client):
    reg = production_registry(monkeypatch, p3_llm())
    idea = make_idea(db)
    run = engine.create_run(db, "production", video_idea_id=idea.id)
    db.commit()
    drain(db, reg)
    db.refresh(run)
    video = db.get(Video, run.video_id)
    scene = db.get(Storyboard, video.storyboard_id).scenes[2]
    r = client.patch(f"/api/scenes/{scene.id}", json={"emphasis": "They had babies", "icon": "heart"})
    assert r.status_code == 200 and r.json()["direction"]["icon"] == "heart"
    assert client.patch(f"/api/scenes/{scene.id}", json={"icon": "dragon"}).status_code == 422
    assert client.patch(f"/api/scenes/{scene.id}", json={"emphasis": "Lasted 99 days"}).status_code == 422
    r = client.post(f"/api/videos/{video.id}/rerender")
    assert r.status_code == 200
    db.expire_all()
    drain(db, reg)
    rerun = db.get(type(run), r.json()["id"])
    vp = next(e for e in rerun.executions if e.stage == "video_production")
    assert vp.output["scenes_rendered"] == 1 and vp.output["scenes_reused"] == 2
    assert client.get(f"/api/videos/{video.id}/file").status_code == 200
    assert client.get(f"/api/videos/{video.id}/file").headers["content-type"] == "video/mp4"


def test_qc_failure_sends_back_then_fails_after_two_loops(db, media, monkeypatch):
    reg = production_registry(monkeypatch, p3_llm())
    real_probe = qc_mod.probe.probe
    monkeypatch.setattr(qc_mod.probe, "probe", lambda path, ffprobe="ffprobe": {**real_probe(path, ffprobe), "width": 720})
    monkeypatch.setattr(qc_mod.probe, "media_stats", lambda path, ffmpeg="ffmpeg": {"lufs": -30.0, "true_peak": -9.0,
                                                                                      "silences": [], "black": []})
    idea = make_idea(db)
    run = engine.create_run(db, "production", video_idea_id=idea.id)
    db.commit()
    drain(db, reg)
    db.refresh(run)
    assert run.status == "failed" and "correction loops" in run.error
    video = db.get(Video, run.video_id)
    assert video.status == "qc_failed" and video.qc_score == 75
    assert run.context["rework_loops"] == 2


def test_director_falls_back_to_rules_when_model_cap_reached(db, media, monkeypatch):
    class Capped:
        def json(self, *a, **k):
            raise BudgetExceeded("Daily model-call cap reached (40/40)")
    reg = production_registry(monkeypatch, p3_llm())
    idea = make_idea(db)
    run = engine.create_run(db, "production", video_idea_id=idea.id)
    db.commit()
    ex = engine.claim_next(db, "w")
    engine.execute(db, ex, reg)          # scriptwriter with the fake model
    monkeypatch.setattr(dir_mod, "get_client", lambda: Capped())
    ex = engine.claim_next(db, "w")
    engine.execute(db, ex, reg)
    db.refresh(run)
    assert ex.status == "succeeded" and ex.output["plan_source"] == "rules"
    sb = db.get(Storyboard, ex.output["storyboard_id"])
    assert [s.direction["template"] for s in sb.scenes] == ["title", "big_number", "mascot"]
