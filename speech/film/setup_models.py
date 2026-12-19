"""Restore the repository's TTS model and download the OpenVoice V2 converter."""

import hashlib
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import urllib.request

ROOT = Path(__file__).resolve().parent
URL = "https://huggingface.co/myshell-ai/OpenVoiceV2/resolve/main/converter/checkpoint.pth"
SHA256 = "9652c27e92b6b2a91632590ac9962ef7ae2b712e5c5b7f4c34ec55ee2b37ab9e"


def main():
    tts_root = ROOT.parent / "461-600"
    if not (tts_root / "ru.pt").exists():
        subprocess.run([sys.executable, str(tts_root / "restore_model.py")],
                       cwd=tts_root, check=True)
    models = ROOT / "models"
    models.mkdir(exist_ok=True)
    target = models / "checkpoint.pth"
    if target.exists() and hashlib.sha256(target.read_bytes()).hexdigest() == SHA256:
        print("Модели уже подготовлены")
        return
    with tempfile.NamedTemporaryFile(dir=models, delete=False) as handle:
        temporary = Path(handle.name)
    try:
        digest = hashlib.sha256()
        with urllib.request.urlopen(URL, timeout=120) as response, temporary.open("wb") as output:
            while chunk := response.read(1024 * 1024):
                digest.update(chunk)
                output.write(chunk)
        if digest.hexdigest() != SHA256:
            raise ValueError("Контрольная сумма converter не совпала. Проверьте версию модели")
        os.replace(temporary, target)
    finally:
        temporary.unlink(missing_ok=True)
    print("Модели подготовлены")


if __name__ == "__main__":
    main()
