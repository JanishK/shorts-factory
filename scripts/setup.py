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


def setup_mac_ollama() -> None:
    """Docker on a Mac cannot use the GPU, so run Ollama natively and skip the container."""
    if not shutil.which("ollama") and shutil.which("brew"):
        print("Installing Ollama with Homebrew...")
        sh("brew", "install", "ollama", check=False)
    if not shutil.which("ollama"):
        print("Ollama not found. Install it from https://ollama.com/download or `brew install ollama`, then re-run. "
              "Continuing with the (slower, CPU-only) Ollama container.")
        return
    if subprocess.run(["curl", "-sf", "http://localhost:11434/api/tags"], capture_output=True).returncode != 0:
        subprocess.Popen(["ollama", "serve"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        import time; time.sleep(5)
    ENV.write_text(set_env(ENV.read_text(), "OLLAMA_BASE_URL", "http://host.docker.internal:11434"))
    (ROOT / "docker-compose.override.yml").write_text('services:\n  ollama:\n    profiles: ["container-ollama"]\n')
    sh("ollama", "pull", "qwen2.5:7b", check=False)
    print("Using native Ollama (GPU accelerated).")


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
    if platform.system() == "Darwin":
        setup_mac_ollama()
    cmd = ["docker", "compose"] + (["--profile", "remote"] if remote else []) + ["up", "-d", "--build"]
    sh(*cmd)
    print("\nDashboard: http://localhost:8080")
    print("Keep it running unattended:  python ops/watchdog.py --install")
    return 0


if __name__ == "__main__":
    sys.exit(main())
