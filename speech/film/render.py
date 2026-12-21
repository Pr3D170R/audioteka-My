"""Render prepared [paragraph, role, text] rows with film voice references."""

import argparse
import hashlib
import io
import json
import math
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import textwrap

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from render_cache import inputs_hash,write_manifest,load_segment,save_segment

ROOT = Path(__file__).resolve().parent


def load_inputs(script_path, config_path):
    config = json.loads(config_path.read_text(encoding="utf-8-sig"))
    rows = json.loads(script_path.read_text(encoding="utf-8-sig"))
    if not isinstance(rows, list) or not rows:
        raise ValueError("Сценарий должен содержать непустой список реплик")
    prepared = []
    for index, row in enumerate(rows):
        if not isinstance(row, list) or len(row) != 3:
            raise ValueError(f"Строка {index}: нужны [абзац, роль, текст]")
        paragraph, role, text = row
        if not isinstance(paragraph, int) or paragraph < 0:
            raise ValueError(f"Строка {index}: неверный номер абзаца")
        if not isinstance(role, str) or not isinstance(text, str) or not text.strip():
            raise ValueError(f"Строка {index}: нужны роль и непустой текст")
        role = config.get("aliases", {}).get(role, role)
        if role not in config["voices"]:
            raise ValueError(f"Строка {index}: неизвестный голос {role!r}")
        voice = dict(config["voices"][role])
        if voice["speaker"] not in ("aidar", "eugene", "kseniya", "xenia", "baya", "random"):
            raise ValueError(f"Голос {role}: неизвестный speaker")
        if voice.get("voice_path"):
            path = (config_path.parent / voice["voice_path"]).resolve()
            if not path.is_file():
                raise ValueError(f"Нет параметров голоса {path}")
            voice["voice_path"] = str(path)
        if voice["speaker"] == "random" and not voice.get("voice_path"):
            raise ValueError(f"Голос {role}: для random нужен voice_path")
        strength = voice.get("strength", 0.72)
        if not isinstance(strength, (int, float)) or not math.isfinite(strength) or not 0 <= strength <= 1:
            raise ValueError(f"Голос {role}: strength должен быть от 0 до 1")
        if voice.get("reference"):
            reference = (config_path.parent / voice["reference"]).resolve()
            if not reference.is_file():
                raise ValueError(f"Нет образца {reference}")
            voice["reference"] = str(reference)
        for original, replacement in config.get("pronunciation", {}).items():
            text = text.replace(original, replacement)
        prepared.append((paragraph, role, text.strip(), voice))
    return prepared


def create_player(path):
    path.write_text('''<!doctype html><html lang="ru"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Пробная озвучка film</title><style>
body{font:18px system-ui;max-width:760px;margin:60px auto;padding:24px;
background:#14212b;color:#f5f2eb}audio{width:100%;margin:24px 0}
select,button{font:inherit;padding:8px}a{color:#a7e4ce}</style>
<h1>Пробная озвучка film</h1><label>Скорость <select id="speed">
<option>0.5</option><option>0.75</option><option selected>1</option>
<option>1.25</option><option>1.5</option><option>2</option></select></label>
<audio controls preload="metadata" src="chapter.mp3"></audio>
<button id="back">−10 с</button> <button id="forward">+10 с</button>
<p><a download href="chapter.mp3">Скачать MP3</a></p>
<script>const audio=document.querySelector('audio');
document.querySelector('#speed').onchange=e=>audio.playbackRate=Number(e.target.value);
document.querySelector('#back').onclick=()=>audio.currentTime=Math.max(0,audio.currentTime-10);
document.querySelector('#forward').onclick=()=>audio.currentTime=Math.min(audio.duration||0,audio.currentTime+10);
</script></html>''', encoding="utf-8")


def render(args, rows):
    # Import heavy dependencies only after validation and --check.
    import numpy as np
    import torch
    from scipy.io import wavfile
    from scipy.signal import resample_poly

    if args.openvoice_root:
        sys.path.insert(0, str(args.openvoice_root.resolve()))
    from openvoice.models import SynthesizerTrn

    for path in (args.tts, args.converter, args.converter_config):
        if not path.is_file():
            raise ValueError(f"Нет файла модели {path}. См. README.md")
    if not shutil.which("ffmpeg"):
        raise ValueError("Установите FFmpeg и добавьте его в PATH")
    torch.set_num_threads(1)
    torch.set_grad_enabled(False)
    torch.manual_seed(606)
    torch.backends.mkldnn.enabled = False
    tts = torch.package.PackageImporter(str(args.tts)).load_pickle("tts_models", "model")
    config = json.loads(args.converter_config.read_text())
    if config["data"]["sampling_rate"] != 22050:
        raise ValueError("Нужен converter OpenVoice V2 с частотой 22050 Гц")
    converter = SynthesizerTrn(0, 513, n_speakers=0, **config["model"]).eval()
    checkpoint = torch.load(args.converter, map_location="cpu", weights_only=True)
    converter.load_state_dict(checkpoint["model"], strict=True)

    def spectrogram(samples):
        signal = torch.tensor(samples, dtype=torch.float32)[None]
        signal = torch.nn.functional.pad(signal, (384, 384), mode="reflect")
        magnitude = torch.stft(signal, 1024, 256, 1024, torch.hann_window(1024),
                               center=False, return_complex=True).abs()
        return (magnitude.square() + 1e-6).sqrt()

    def embedding(samples):
        return converter.ref_enc(spectrogram(samples).transpose(1, 2)).unsqueeze(-1)

    references = {}
    hashes = {str(Path(__file__).resolve()):hashlib.sha256(Path(__file__).read_bytes()).hexdigest()}
    for path in (args.tts, args.converter, args.converter_config):
        hashes[str(path.resolve())] = hashlib.sha256(path.read_bytes()).hexdigest()
    for _, _, _, voice in rows:
        if voice.get("voice_path"):
            path = voice["voice_path"]
            hashes[path] = hashlib.sha256(Path(path).read_bytes()).hexdigest()
    for _, _, _, voice in rows:
        path = voice.get("reference")
        if not path or path in references:
            continue
        rate, samples = wavfile.read(path)
        if samples.dtype != np.int16 or samples.ndim != 1:
            raise ValueError(f"Образец должен быть mono PCM16 WAV: {path}")
        samples = resample_poly(samples.astype(np.float32) / 32768, 22050, rate)
        if len(samples) < 22050 or not np.isfinite(samples).all() or np.max(abs(samples)) < .001:
            raise ValueError(f"Слишком короткий или пустой образец: {path}")
        references[path] = embedding(samples)
        hashes[path] = hashlib.sha256(Path(path).read_bytes()).hexdigest()

    args.cache.mkdir(parents=True, exist_ok=True)
    timings = []
    total_samples = 0
    with tempfile.TemporaryDirectory(prefix="film-", dir=args.output.parent) as temp:
        staging = Path(temp)
        with (staging / "chapter.pcm").open("wb") as stream:
            for index, (paragraph, role, text, voice) in enumerate(rows):
                key = json.dumps([text, voice, hashes, 1], ensure_ascii=False, sort_keys=True)
                cache_key=hashlib.sha256(key.encode()).hexdigest()
                cache_path = args.cache / (cache_key + ".wav")
                cached=load_segment(cache_path,cache_key)
                samples=None
                if cached is not None:
                    try:
                        rate,samples=wavfile.read(io.BytesIO(cached))
                        if rate!=22050 or samples.ndim!=1 or not len(samples) or not np.isfinite(samples).all():samples=None
                    except (ValueError,OSError):samples=None
                if samples is None:
                    # Sentence boundaries preserve the original order and limit CPU memory.
                    import re
                    sentences = re.split(r"(?<=[.!?…])\s+", text)
                    pieces = []
                    for sentence in sentences:
                        pieces.extend(textwrap.wrap(sentence, width=240, break_long_words=False,
                                                    break_on_hyphens=False))
                    samples = []
                    for piece in pieces:
                        # TTS accepts + immediately before an accented vowel.
                        options = {"speaker": voice["speaker"]}
                        if voice.get("voice_path"):
                            options["voice_path"] = voice["voice_path"]
                        base = tts.apply_tts(text=piece, **options,
                                             sample_rate=24000, put_accent=True, put_yo=True).numpy()
                        base = resample_poly(base, 147, 160)
                        if len(base) < 1024:
                            base = np.pad(base, (0, 1024 - len(base)))
                        if voice.get("reference"):
                            spec = spectrogram(base)
                            source = embedding(base)
                            strength = voice.get("strength", .72)
                            target = strength * references[voice["reference"]] + (1 - strength) * source
                            base = converter.voice_conversion(spec, torch.tensor([spec.size(2)]),
                                                               source, target, tau=.26)[0].flatten().numpy()
                        samples.append(base)
                    samples = np.concatenate(samples).astype(np.float32)
                    with tempfile.NamedTemporaryFile(dir=args.cache, suffix=".wav", delete=False) as handle:
                        temporary = Path(handle.name)
                    try:
                        wavfile.write(temporary, 22050, samples)
                        save_segment(cache_path,cache_key,temporary.read_bytes())
                    finally:
                        temporary.unlink(missing_ok=True)
                if not np.isfinite(samples).all() or np.max(abs(samples)) < .0001:
                    raise ValueError(f"Пустая реплика {index}, {role}")
                samples = samples * min(.94 / np.max(abs(samples)), .09 / max(.001, np.sqrt(np.mean(samples ** 2))))
                timings.append({"paragraph": paragraph, "role": role, "text": text,
                                "start": total_samples / 22050, "duration": len(samples) / 22050})
                stream.write((samples * 32767).astype("<i2").tobytes())
                pause = 0.23
                if index + 1 < len(rows) and rows[index + 1][0] != paragraph:
                    pause = .45
                silence = int(22050 * pause)
                stream.write(bytes(silence * 2))
                total_samples += len(samples) + silence
                print(f"{index + 1}/{len(rows)} {role}", flush=True)
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "s16le", "-ar", "22050", "-ac", "1",
                        "-i", str(staging / "chapter.pcm"), "-af",
                        "highpass=f=85,bass=g=-3:f=175,loudnorm=I=-18:TP=-2:LRA=9",
                        "-ar", "44100", "-b:a", "128k", str(staging / "chapter.mp3")], check=True)
        subprocess.run(["ffmpeg", "-v", "error", "-xerror", "-i", str(staging / "chapter.mp3"),
                        "-f", "null", "-"], check=True)
        (staging / "chapter.pcm").unlink()
        (staging / "segments.json").write_text(json.dumps(timings, ensure_ascii=False, indent=2), encoding="utf-8")
        write_manifest(staging/'render.json',inputs_hash({'voices':rows,'models':hashes}),
                       {'audio':staging/'chapter.mp3','timings':staging/'segments.json'},
                       models=hashes,voices=rows,torch=torch.__version__)
        create_player(staging / "index.html")
        # Refuse an existing destination, including when another renderer finished first.
        staging.rename(args.output)
    print(f"Готово: {args.output / 'index.html'}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("script", type=Path, help="JSON с [абзац, роль, текст]")
    parser.add_argument("--voices", type=Path, default=ROOT / "voices.json")
    parser.add_argument("--output", type=Path, default=ROOT / "output" / "chapter")
    parser.add_argument("--tts", type=Path, default=ROOT.parent / "461-600" / "ru.pt")
    parser.add_argument("--converter", type=Path, default=ROOT / "models" / "checkpoint.pth")
    parser.add_argument("--converter-config", type=Path, default=ROOT / "converter.json")
    parser.add_argument("--openvoice-root", type=Path, help="Папка исходников OpenVoice с пакетом openvoice")
    parser.add_argument("--cache", type=Path, default=ROOT / ".cache")
    parser.add_argument("--limit", type=int, help="Число сегментов для короткой пробы")
    parser.add_argument("--check", action="store_true", help="Проверить сценарий и пути к WAV без синтеза")
    args = parser.parse_args()
    try:
        rows = load_inputs(args.script, args.voices)
        if args.limit is not None:
            if args.limit < 1:
                raise ValueError("--limit должен быть положительным")
            rows = rows[:args.limit]
        if args.check:
            print(f"Проверено {len(rows)} сегментов. Голоса: {', '.join(sorted({r[1] for r in rows}))}")
            return
        if args.output.exists():
            raise ValueError(f"Папка результата уже существует: {args.output}. Укажите новый --output")
        args.output.parent.mkdir(parents=True, exist_ok=True)
        render(args, rows)
    except (ValueError, KeyError, OSError, ImportError, subprocess.CalledProcessError) as error:
        parser.exit(1, f"Ошибка: {error}\n")


if __name__ == "__main__":
    main()
