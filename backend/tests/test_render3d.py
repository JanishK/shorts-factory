"""3D renderer hand-off: job building, caption overlay and the wait-then-continue flow.

Blender itself is not needed here: the test plays the part of the worker by writing a clip into
`render3d/done/`. The Blender scene script is checked separately when the `bpy` module is installed.
"""
import json
import subprocess
from datetime import timedelta
from pathlib import Path

import pytest

from app.config import get_settings
from app.media import render3d
from app.media.probe import probe
from app.models import Video
from app import settings_service
from app.orchestrator import engine
from tests.test_phase2 import drain, make_idea
from tests.test_phase3 import media, p3_llm, production_registry  # noqa: F401  (fixtures/helpers)

SCENES = [{"template": "title", "emphasis": "Hello", "icon": "star", "camera": "static", "transition": "pop",
           "start_s": 0, "end_s": 2}, {"template": "icon", "emphasis": "Bye", "icon": "atom", "camera": "zoom_in",
                                       "transition": "fade", "start_s": 2, "end_s": 4}]
WORDS = [{"word": "Hello", "start": 0.2, "end": 0.7}, {"word": "there", "start": 0.8, "end": 1.2}]


def fake_blender_clip(path: Path, seconds: float = 4):
    path.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", f"color=c=0x312e81:s=1080x1920:r=30:d={seconds}",
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", str(path)], check=True)


def test_job_key_changes_only_with_the_picture():
    job = render3d.build_job("educational_3d", SCENES, WORDS, 4.0)
    assert render3d.job_key(job) == render3d.job_key(render3d.build_job("educational_3d", SCENES, WORDS, 4.0))
    assert job["fps"] == 30 and (job["width"], job["height"]) == (1080, 1920) and job["duration_s"] == 4.0
    assert set(job["words"][0]) == {"start", "end"}  # the narration text never goes to Blender
    other = [{**SCENES[0], "emphasis": "Changed"}, SCENES[1]]
    assert render3d.job_key(render3d.build_job("educational_3d", other, WORDS, 4.0)) != render3d.job_key(job)
    assert render3d.job_key(render3d.build_job("cinematic", SCENES, WORDS, 4.0)) != render3d.job_key(job)


def test_request_is_idempotent_and_captions_are_added(tmp_path):
    job = render3d.build_job("educational_3d", SCENES, WORDS, 4.0)
    key = render3d.job_key(job)
    p = render3d.request(tmp_path, job, key)
    assert json.loads(p.read_text())["scenes"][0]["emphasis"] == "Hello"
    mtime = p.stat().st_mtime
    assert render3d.request(tmp_path, job, key) == p and p.stat().st_mtime == mtime
    clip = render3d.clip_path(tmp_path, key)
    fake_blender_clip(clip, 1.5)
    out = render3d.add_captions(clip, tmp_path / "captioned.mp4", WORDS, "educational_3d")
    info = probe(str(out))
    assert (info["width"], info["height"], info["fps"]) == (1080, 1920, 30.0) and abs(info["v_duration"] - 1.5) < 0.1
    # captions were drawn: a frame during a word differs from the plain clip
    a = subprocess.run(["ffmpeg", "-loglevel", "error", "-ss", "0.3", "-i", str(out), "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "gray", "-"],
                       capture_output=True).stdout
    b = subprocess.run(["ffmpeg", "-loglevel", "error", "-ss", "0.3", "-i", str(clip), "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "gray", "-"],
                       capture_output=True).stdout
    assert a != b


def test_production_waits_for_blender_then_finishes_with_the_3d_clip(db, media, monkeypatch):  # noqa: F811
    reg = production_registry(monkeypatch, p3_llm())
    settings_service.update(db, {"renderer": "3d"}, "test")
    idea = make_idea(db)
    run = engine.create_run(db, "production", video_idea_id=idea.id)
    db.commit()
    drain(db, reg)
    db.refresh(run)
    vp = next(e for e in run.executions if e.stage == "video_production")
    assert vp.status == "retrying" and "Waiting for the 3D renderer" in vp.error
    assert vp.attempt == 0  # waiting is not a failed attempt
    jobs = list((media / "render3d" / "jobs").glob("*.json"))
    assert len(jobs) == 1

    # The worker renders it (played here by a plain clip) and the next check picks it up.
    fake_blender_clip(media / "render3d" / "done" / f"{jobs[0].stem}.mp4", 12)
    vp.next_attempt_at = None
    db.commit()
    drain(db, reg)
    db.refresh(run)
    by = {e.stage: e for e in run.executions}
    assert by["video_production"].status == "succeeded" and by["video_production"].output["renderer"] == "3d"
    video = db.get(Video, run.video_id)
    assert any("3D" in a["source"] for a in video.assets if a["kind"] == "visuals")
    assert probe(video.file_path)["fps"] == 30.0


def test_production_falls_back_to_2d_when_the_worker_reports_failure(db, media, monkeypatch):  # noqa: F811
    reg = production_registry(monkeypatch, p3_llm())
    settings_service.update(db, {"renderer": "3d"}, "test")
    idea = make_idea(db)
    run = engine.create_run(db, "production", video_idea_id=idea.id)
    db.commit()
    drain(db, reg)
    job = next((media / "render3d" / "jobs").glob("*.json"))
    (media / "render3d" / "done" / f"{job.stem}.error").write_text("Blender crashed")
    vp = next(e for e in db.get(type(run), run.id).executions if e.stage == "video_production")
    vp.next_attempt_at = None
    db.commit()
    drain(db, reg)
    db.refresh(run)
    vp = next(e for e in run.executions if e.stage == "video_production")
    assert vp.status == "succeeded" and vp.output["renderer"] == "2d"


def test_scene_script_builds_and_animates_every_template(tmp_path):
    bpy = pytest.importorskip("bpy")
    job = {"fps": 30, "width": 270, "height": 480, "palette": {"accent": "#34d399", "secondary": "#f472b6", "text": "#ffffff",
           "mascot": "#34d399", "bg_top": "#1e1b4b", "bg_bottom": "#312e81"},
           "scenes": [{"start_s": i * 2, "end_s": i * 2 + 2, "template": t, "emphasis": "Test it", "number": "1,200",
                       "icon": ic, "camera": cam, "transition": tr} for i, (t, ic, cam, tr) in enumerate([
                           ("title", "planet", "zoom_in", "pop"), ("big_number", "clock", "static", "slide_up"),
                           ("mascot", "leaf", "drift_up", "fade"), ("icon", "atom", "zoom_out", "cut"), ("icon", "wave", "static", "pop"),
                           ("icon", "star", "static", "pop"), ("icon", "bolt", "static", "pop"), ("icon", "heart", "static", "pop"),
                           ("icon", "eye", "static", "pop"), ("icon", "mountain", "static", "pop"), ("icon", "drop", "static", "pop"),
                           ("icon", "question", "static", "pop")])],
           "words": [{"start": 0.1, "end": 0.6}]}
    (tmp_path / "job.json").write_text(json.dumps(job))
    script = Path(__file__).resolve().parents[2] / "tools" / "blender" / "scene3d.py"
    png = tmp_path / "f.png"
    import sys
    old = sys.argv
    sys.argv = ["blender", "--", "--job", str(tmp_path / "job.json"), "--still", "70", "--png", str(png), "--engine", "CYCLES",
                "--samples", "1", "--scale", "50"]
    try:
        exec(compile(script.read_text(), str(script), "exec"), {"__name__": "scene3d_test"})
    finally:
        sys.argv = old
    assert png.exists() and png.stat().st_size > 1000


def test_progress_reports_percent_and_eta_for_the_dashboard(tmp_path, client):
    import time
    job = render3d.build_job("educational_3d", SCENES, WORDS, 4.0)
    key = render3d.job_key(job)
    render3d.request(tmp_path, job, key, video_id=7)
    assert render3d.job_progress(tmp_path, key)["state"] == "queued"
    done = tmp_path / "render3d" / "done"
    now = time.time()
    (done / f"{key}.progress.json").write_text(json.dumps(
        {"phase": "rendering", "frames_done": 300, "total": 1200, "first_at": now - 60, "updated_at": now}))
    p = render3d.job_progress(tmp_path, key, now)
    assert (p["video_id"], p["state"], p["percent"], p["frame"], p["total"]) == (7, "rendering", 25, 300, 1200)
    assert 170 <= p["eta_s"] <= 190  # 60 s for 299 frames: about 180 s for the remaining 900
    assert render3d.progress(tmp_path, now)[0]["key"] == key
    assert render3d.job_progress(tmp_path, key, now + 700)["state"] == "stalled"
    fake_blender_clip(render3d.clip_path(tmp_path, key), 1)
    assert render3d.progress(tmp_path, now) == []  # finished jobs drop off the list


def test_progress_endpoint(client, tmp_path, monkeypatch):
    from app.config import get_settings
    monkeypatch.setattr(get_settings(), "media_root", str(tmp_path))
    assert client.get("/api/render3d/progress").json() == []
    job = render3d.build_job("educational_3d", SCENES, WORDS, 4.0)
    render3d.request(tmp_path, job, render3d.job_key(job), video_id=3)
    body = client.get("/api/render3d/progress").json()
    assert body[0]["video_id"] == 3 and body[0]["state"] == "queued" and body[0]["percent"] == 0
