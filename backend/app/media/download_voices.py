"""Download the Piper voices the voice personalities use (run once).

    python -m app.media.download_voices            # locally
    docker compose exec worker python -m app.media.download_voices

Files go to PIPER_VOICES_DIR (about 60-120 MB per voice), from the official
rhasspy/piper-voices repository on Hugging Face.
"""
import subprocess
import sys
from pathlib import Path

from app.config import get_settings
from app.media.tts import REQUIRED_VOICES, VOICE_LICENSES, missing_voices


def main() -> int:
    target = get_settings().piper_voices_dir
    Path(target).mkdir(parents=True, exist_ok=True)
    todo = missing_voices(target)
    if not todo:
        print(f"All voices present in {target}")
        return 0
    code = subprocess.call([sys.executable, "-m", "piper.download_voices", *todo, "--data-dir", target])
    for v in REQUIRED_VOICES:
        print(f"{v}: {VOICE_LICENSES.get(v, 'check the MODEL_CARD')}")
    return code


if __name__ == "__main__":
    sys.exit(main())
