import json
import subprocess

from app import llm
from app.config import Settings


def test_extract_json_handles_fences_and_prose():
    assert json.loads(llm._extract_json('```json\n{"a": 1}\n```')) == {"a": 1}
    assert json.loads(llm._extract_json('Sure! {"a": 2} done')) == {"a": 2}


def test_cli_client_parses_envelope(monkeypatch):
    monkeypatch.setattr("shutil.which", lambda x: "/bin/claude")
    out = json.dumps({"result": '```json\n{"ok": true}\n```', "usage": {"input_tokens": 5, "output_tokens": 7}})
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: subprocess.CompletedProcess(a, 0, out, ""))
    c = llm.ClaudeCliClient(Settings(llm_provider="claude_cli"))
    text, i, o = c._call("sys", "hi", {"type": "object"})
    assert json.loads(text) == {"ok": True} and (i, o) == (5, 7)
    assert isinstance(llm.get_client(Settings(llm_provider="claude_cli")), llm.ClaudeCliClient)
