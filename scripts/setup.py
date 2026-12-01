#!/usr/bin/env python3
"""One-step setup for Windows, macOS and Linux:  python scripts/setup.py [--remote]

Checks Docker, creates .env (random SECRET_KEY, dashboard password), then starts the stack.
Standard library only.
"""
import platform, secrets, shutil, subprocess, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ENV, EXAMPLE = ROOT / ".env", ROOT / ".env.example"


def sh(*cmd, check=True):
    return subprocess.run(cmd, cwd=ROOT, check=check)


def set_env(text: str, key: str, value: str) -> str:
    lines, done = text.splitlines(), False
    for i, ln in enumerate(lines):
        if ln.split("=", 1)[0].strip() == key:
            lines[i], done = f"{key}={value}", True
    if not done:
        lines.append(f"{key}={value}")
    return "\n".join(lines) + "\n"


def main() -> int:
    remote = "--remote" in sys.argv
    if not shutil.which("docker"):
        print("Docker is not installed. Install Docker Desktop (Windows/Mac) or Docker Engine (Linux), then re-run.")
        return 1
    if sh("docker", "info", check=False).returncode != 0:
        print("Docker is installed but not running. Start Docker Desktop and re-run.")
        return 1
    if not ENV.exists():
        text = EXAMPLE.read_text()
        password = secrets.token_urlsafe(12)
        text = set_env(text, "SECRET_KEY", secrets.token_urlsafe(48))
        text = set_env(text, "DASHBOARD_PASSWORD", password)
        ENV.write_text(text)
        print(f"Created .env. Dashboard password: {password}  (change it in .env any time)")
    env = ENV.read_text()
    if remote and "TUNNEL_TOKEN=" in env and not [l for l in env.splitlines() if l.startswith("TUNNEL_TOKEN=") and l.split("=", 1)[1].strip()]:
        print("Remote mode needs TUNNEL_TOKEN in .env (see docs/REMOTE_ACCESS.md). Starting locally only.")
        remote = False
    mac_arm = platform.system() == "Darwin" and platform.machine() == "arm64"
    if platform.system() == "Darwin":
        print("Mac tip: for speed run Ollama natively (brew install ollama) and set "
              "OLLAMA_BASE_URL=http://host.docker.internal:11434 in .env; see docs/REMOTE_ACCESS.md." + (" (Apple Silicon detected.)" if mac_arm else ""))
    cmd = ["docker", "compose"] + (["--profile", "remote"] if remote else []) + ["up", "-d", "--build"]
    sh(*cmd)
    print("\nDashboard: http://localhost:8080")
    return 0


if __name__ == "__main__":
    sys.exit(main())
