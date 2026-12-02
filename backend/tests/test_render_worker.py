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
