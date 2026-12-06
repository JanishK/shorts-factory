"""The native render worker (tools/threejs/render_worker.py). Standard library only."""
import importlib.util
import tempfile
from pathlib import Path
from unittest import mock

_SPEC = importlib.util.spec_from_file_location(
    "render_worker", Path(__file__).resolve().parents[2] / "tools" / "threejs" / "render_worker.py")
worker = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(worker)


def test_ffmpeg_is_found_outside_the_bare_launchd_path():
    with mock.patch.object(worker.shutil, "which", return_value=None), \
         mock.patch.dict(worker.os.environ, {}, clear=True), \
         mock.patch.object(worker.Path, "exists", lambda self: self.as_posix() == "/opt/homebrew/bin/ffmpeg"):
        assert worker.find_ffmpeg() == "/opt/homebrew/bin/ffmpeg"


def test_render_is_told_where_ffmpeg_is():
    with tempfile.TemporaryDirectory() as d:
        job = Path(d) / "abc.json"
        job.write_text("{}")
        seen = []

        def fake_run(cmd, **kw):
            seen.append(cmd)
            Path(cmd[cmd.index("--output") + 1]).write_bytes(b"x")
            return mock.Mock(returncode=0, stdout="", stderr="")

        with mock.patch.object(worker.subprocess, "run", fake_run), \
             mock.patch.object(worker, "find_ffmpeg", return_value="/x/ffmpeg"):
            assert worker.render_job("node", job, Path(d), 60, False, None)
        assert seen[0][seen[0].index("--ffmpeg") + 1] == "/x/ffmpeg"


def test_backend_choice_defaults_to_threejs_and_ignores_old_values():
    with mock.patch.dict(worker.os.environ, {}, clear=True):
        assert worker.pick_backend(None) == "threejs"
        assert worker.pick_backend("blender") == "threejs"
        assert worker.pick_backend("Remotion") == "remotion"
    with mock.patch.dict(worker.os.environ, {"SHORTS_RENDER_BACKEND": "remotion"}, clear=True):
        assert worker.pick_backend(None) == "remotion"


def _run_remotion(fail_first):
    with tempfile.TemporaryDirectory() as d:
        job = Path(d) / "abc.json"
        job.write_text("{}")
        seen = []

        def fake_run(cmd, **kw):
            seen.append(cmd[1])
            if fail_first and "remotion" in cmd[1]:
                return mock.Mock(returncode=1, stdout="", stderr="boom")
            Path(cmd[cmd.index("--output") + 1]).write_bytes(b"x")
            return mock.Mock(returncode=0, stdout="", stderr="")

        with mock.patch.object(worker.subprocess, "run", fake_run), \
             mock.patch.object(worker, "chromium_for_remotion", return_value="/x/chrome"), \
             mock.patch.object(worker, "alert"):
            ok = worker.render_job("node", job, Path(d), 60, False, None, "remotion")
        return ok, seen


def test_remotion_backend_runs_the_remotion_script():
    ok, seen = _run_remotion(False)
    assert ok and len(seen) == 1 and "remotion" in seen[0]


def test_remotion_failure_falls_back_to_threejs():
    ok, seen = _run_remotion(True)
    assert ok and "remotion" in seen[0] and "threejs" in seen[1]
