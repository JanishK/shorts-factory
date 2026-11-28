"""Download the narrator voices (run once).

    python -m app.media.download_voices            # locally
    docker compose exec worker python -m app.media.download_voices

Kokoro (the default narrator, about 115 MB) comes from the kokoro-onnx
project's release files; the Piper fallback voices (about 60-120 MB each)
from the official rhasspy/piper-voices repository on Hugging Face. Files go
to PIPER_VOICES_DIR.
"""
import subprocess
import sys
import urllib.request
from pathlib import Path

from app.config import get_settings
from app.media.tts import KOKORO_LICENSE, KOKORO_URLS, REQUIRED_VOICES, VOICE_LICENSES, kokoro_files, missing_voices


def download_kokoro(target: str) -> None:
    for path in kokoro_files(target):
        if path.exists():
            continue
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(path.suffix + ".part")
        print(f"Downloading {path.name} ...")
        urllib.request.urlretrieve(KOKORO_URLS[path.name], tmp)
        tmp.replace(path)
    print(f"kokoro: {KOKORO_LICENSE}")


def main() -> int:
    target = get_settings().piper_voices_dir
    Path(target).mkdir(parents=True, exist_ok=True)
    download_kokoro(target)
    todo = missing_voices(target)
    if not todo:
        print(f"All Piper voices present in {target}")
        return 0
    code = subprocess.call([sys.executable, "-m", "piper.download_voices", *todo, "--data-dir", target])
    for v in REQUIRED_VOICES:
        print(f"{v}: {VOICE_LICENSES.get(v, 'check the MODEL_CARD')}")
    return code


if __name__ == "__main__":
    sys.exit(main())
