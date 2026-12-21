"""Build a Full HD teleprompter video from film chapter renders."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import math
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from threading import Lock

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from render_cache import valid_artifacts,write_manifest,inputs_hash,runtime_versions
ROOT = Path(__file__).resolve().parent
FILM = ROOT.parent / "film"
FONT = ROOT / "assets" / "fonts" / "OpenSans-Regular.ttf"
sys.path.insert(0, str(FILM))
from render import load_inputs


from functools import lru_cache
@lru_cache(maxsize=1)
def encoder_version():
    return subprocess.check_output(['ffmpeg','-version'],text=True).splitlines()[0]


def fingerprint(value):
    encoded = json.dumps([value,runtime_versions(['Pillow']),encoder_version()], ensure_ascii=False, sort_keys=True).encode()
    return hashlib.sha256(encoded).hexdigest()


def file_hash(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as file:
        while chunk := file.read(1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def write_json(path, value):
    with tempfile.NamedTemporaryFile(dir=path.parent, mode="w", encoding="utf-8", delete=False) as file:
        temporary = Path(file.name)
        json.dump(value, file, ensure_ascii=False, indent=2)
    try:
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def stage_valid(path,key):
    valid=valid_artifacts(str(path)+'.json',key,{'output':path})
    if valid:os.utime(path.parent,None)
    return valid


def record_stage(path,key):
    write_manifest(str(path)+'.json',key,{'output':path})


def prune_cache(root,days):
    import time,re
    if days<1:raise ValueError('Возраст кэша должен быть положительным')
    cutoff=time.time()-days*86400
    removed=0
    for category in ('speech','audio','video','soundtrack','final'):
        parent=root/category
        if parent.is_symlink() or not parent.is_dir():continue
        for folder in parent.iterdir():
            if not folder.is_symlink() and folder.is_dir() and re.fullmatch('[a-f0-9]{64}',folder.name) and folder.stat().st_mtime<cutoff:
                shutil.rmtree(folder);removed+=1
    return removed


def load_project(path):
    config = read_json(path)
    if not isinstance(config, dict):
        raise ValueError("Проект должен быть JSON-объектом")
    parent = path.resolve().parent

    def resolve(value):
        return (parent / value).resolve()

    if not isinstance(config.get("title"), str) or not config["title"].strip():
        raise ValueError("Нужно название title")
    fps = config.get("fps", 10)
    if type(fps) is not int or not 1 <= fps <= 30:
        raise ValueError("fps должен быть целым числом от 1 до 30")
    config["fps"] = fps
    config.setdefault('preset','ultrafast');config.setdefault('crf',22)
    if config['preset'] not in ('ultrafast','superfast','veryfast','faster','fast','medium'):raise ValueError('Неверный preset')
    if type(config['crf']) is not int or not 0<=config['crf']<=40:raise ValueError('Неверный crf')
    names = config.get("characters", [])
    if not isinstance(names, list) or len(names) > 2 or not all(isinstance(name, str) for name in names):
        raise ValueError("characters должен быть списком из одного или двух имён")
    config["background"] = resolve(config["background"])
    config["output"] = resolve(config.get("output", "output/video"))
    config["cache"] = parent / ".video-cache"
    config["voices"] = resolve(config["voices"]) if config.get("voices") else FILM / "voices.json"
    if not config["background"].is_file():
        raise ValueError(f"Нет фона {config['background']}")
    chapters = config.get("chapters")
    if not isinstance(chapters, list) or not chapters:
        raise ValueError("chapters должен содержать хотя бы одну главу")
    numbers = set()
    for chapter in chapters:
        number = chapter["number"]
        if type(number) is not int or number < 0 or number in numbers:
            raise ValueError("Номера глав должны быть неотрицательными и уникальными")
        numbers.add(number)
        chapter["title"] = chapter.get("title", f"Глава {number}")
        if not isinstance(chapter["title"], str) or not chapter["title"].strip():
            raise ValueError(f"Глава {number}: нужно название")
        chapter["render"] = resolve(chapter.get("render", f"output/audio/{number}"))
        if chapter.get("script"):
            chapter["script"] = resolve(chapter["script"])
            load_inputs(chapter["script"], config["voices"])
        elif not all((chapter["render"] / name).is_file() for name in ("chapter.mp3", "segments.json")):
            raise ValueError(f"Глава {number}: укажите script или готовую папку render")
        if chapter.get("display"):
            chapter["display"] = resolve(chapter["display"])
            if not chapter["display"].is_file():
                raise ValueError(f"Нет текста суфлёра {chapter['display']}")
    channel = config.get("channel")
    if channel is not None:
        if not isinstance(channel, dict):
            raise ValueError("channel должен быть объектом или null")
        channel["image"] = resolve(channel["image"])
        if not channel["image"].is_file():
            raise ValueError(f"Нет иконки {channel['image']}")
        seconds = channel.get("seconds", 1)
        if not isinstance(seconds, (float, int)) or not math.isfinite(seconds) or not 0 < seconds <= 10:
            raise ValueError("Длительность заставки seconds должна быть от 0 до 10 секунд")
        channel["seconds"] = max(1, round(seconds * fps)) / fps
        if channel.get("mode", "icon") not in ("icon", "background"):
            raise ValueError("Режим заставки mode должен быть icon или background")
        if not isinstance(channel.get("name"), str) or not channel["name"].strip():
            raise ValueError("Нужно название канала channel.name")
    return config


def prepare_chapters(config, args):
    """Reuse matching film renders or generate a new content-addressed render."""
    generation_locks = {}
    generation_guard = Lock()

    def prepare(chapter):
        result = dict(chapter)
        if not chapter.get("script"):
            return result
        rows = load_inputs(chapter["script"], config["voices"])
        rows = json.loads(json.dumps(rows))
        dependencies = {str(FILM / "render.py"): file_hash(FILM / "render.py")}
        for _, _, _, voice in rows:
            if voice.get("reference"):
                dependencies[voice["reference"]] = file_hash(voice["reference"])
            if voice.get("voice_path"):
                dependencies[voice["voice_path"]] = file_hash(voice["voice_path"])
        defaults = {"tts": FILM.parent / "461-600" / "ru.pt",
                    "converter": FILM / "models" / "checkpoint.pth",
                    "converter_config": FILM / "converter.json"}
        for name, default in defaults.items():
            supplied = getattr(args, name)
            path = supplied or default
            if supplied and not path.is_file():
                raise ValueError(f"Нет модели или конфигурации {path}")
            if path.is_file():
                dependencies[str(path.resolve())] = file_hash(path)
        existing = chapter["render"] / "render.json"
        if existing.is_file() and (chapter["render"] / "chapter.mp3").is_file() and (chapter["render"] / "segments.json").is_file():
            recorded = read_json(existing)
            hashes_match = all(recorded.get("models", {}).get(path) == digest
                               for path, digest in dependencies.items())
            if recorded.get("voices") == rows and hashes_match and valid_artifacts(existing,inputs_hash({'voices':rows,'models':dependencies}),{'audio':chapter['render']/'chapter.mp3','timings':chapter['render']/'segments.json'}):
                return result
        key = fingerprint([rows, dependencies])
        output = config["cache"] / "speech" / key
        with generation_guard:
            generation_lock = generation_locks.setdefault(key, Lock())
        with generation_lock:
            if not valid_artifacts(output/'render.json',inputs_hash({'voices':rows,'models':dependencies}),{'audio':output/'chapter.mp3','timings':output/'segments.json'}):
                if output.is_symlink():raise ValueError('Кэш озвучки не должен быть символьной ссылкой')
                if output.exists():shutil.rmtree(output)
                command = [sys.executable, str(FILM / "render.py"), str(chapter["script"]),
                           "--voices", str(config["voices"]), "--output", str(output)]
                for name in ("tts", "converter", "converter_config", "openvoice_root"):
                    value = getattr(args, name)
                    if value:
                        command.extend(["--" + name.replace("_", "-"), str(value.resolve())])
                subprocess.run(command, check=True)
        os.utime(output,None)
        print(f"Глава {chapter['number']}: озвучка {output}", flush=True)
        result["render"] = output
        return result

    if args.preview_seconds:
        prepared = []
        elapsed = 4.0
        for chapter in config["chapters"]:
            result = prepare(chapter)
            prepared.append(result)
            elapsed += float(subprocess.check_output(["ffprobe", "-v", "error", "-show_entries",
                                                       "format=duration", "-of", "csv=p=0",
                                                       str(result["render"] / "chapter.mp3")])) + 2
            if elapsed >= args.preview_seconds:
                break
        return prepared
    with ThreadPoolExecutor(max_workers=args.jobs) as pool:
        return list(pool.map(prepare, config["chapters"]))


def validate_segments(rows, display, duration):
    if not isinstance(rows, list) or not rows or len(rows) != len(display):
        raise ValueError("Количество реплик и строк суфлёра не совпадает")
    previous_end = 0
    for row, text in zip(rows, display):
        if not isinstance(row.get("role"), str) or not row["role"].strip():
            raise ValueError("У каждого сегмента должна быть роль")
        start, length = row["start"], row["duration"]
        if not all(isinstance(value, (int, float)) and math.isfinite(value) for value in (start, length)):
            raise ValueError("Временные метки должны быть конечными числами")
        if start < previous_end - .02 or length <= 0 or start + length > duration + .1:
            raise ValueError("Неверные или пересекающиеся временные метки")
        if not isinstance(text, str) or not text.strip():
            raise ValueError("В суфлёре найдена пустая строка")
        previous_end = start + length


def prepare_audio(config, chapters):
    inputs = []
    for chapter in chapters:
        folder = chapter["render"]
        inputs.append([chapter["number"], chapter["title"], file_hash(folder / "chapter.mp3"),
                       file_hash(folder / "segments.json"),
                       file_hash(chapter["display"]) if chapter.get("display") else None])
    key = fingerprint([inputs, "pcm22050-intro4-gap2-pages-v2", file_hash(FONT), file_hash(Path(__file__))])
    folder = config["cache"] / "audio" / key
    folder.mkdir(parents=True, exist_ok=True)
    manifest = folder / "timeline.json"
    if valid_artifacts(folder/'audio-cache.json',key,{'pcm':folder/'audio.pcm','timeline':manifest}):
        timeline = read_json(manifest)
        if (folder / "audio.pcm").stat().st_size == timeline["samples"] * 2:
            print("Звук и временные метки взяты из кэша", flush=True)
            os.utime(folder,None)
            return folder, timeline
    timeline = {"chapters": [], "segments": []}
    temporary = folder / "audio.partial"
    samples = 4 * 22050
    with temporary.open("wb") as output:
        output.write(bytes(samples * 2))
        for chapter in chapters:
            start = samples / 22050
            count = 0
            process = subprocess.Popen(["ffmpeg", "-v", "error", "-i", str(chapter["render"] / "chapter.mp3"),
                                        "-ac", "1", "-ar", "22050", "-f", "s16le", "-"], stdout=subprocess.PIPE)
            while chunk := process.stdout.read(65536):
                output.write(chunk)
                count += len(chunk)
            if process.wait() or not count or count % 2:
                raise ValueError(f"Не удалось декодировать главу {chapter['number']}")
            duration = count / 44100
            rows = read_json(chapter["render"] / "segments.json")
            display = read_json(chapter["display"]) if chapter.get("display") else [row["text"].replace("+", "") for row in rows]
            validate_segments(rows, display, duration)
            timeline["chapters"].append({"number": chapter["number"], "title": chapter["title"],
                                          "start": start, "end": start + duration})
            for index, (row, text) in enumerate(zip(rows, display)):
                end = rows[index + 1]["start"] if index + 1 < len(rows) else duration
                pages = paginate(text)
                total_weight = sum(len(page) for page in pages)
                elapsed_weight = 0
                for page_index, page in enumerate(pages):
                    page_start = start + row["start"] + row["duration"] * elapsed_weight / total_weight
                    elapsed_weight += len(page)
                    page_end = start + row["start"] + row["duration"] * elapsed_weight / total_weight
                    if page_index == len(pages) - 1:
                        page_end = start + end
                    timeline["segments"].append({"chapter": chapter["number"], "role": row["role"],
                                                  "text": page, "start": page_start, "end": page_end})
            samples += count // 2
            output.write(bytes(2 * 22050 * 2))
            samples += 2 * 22050
    os.replace(temporary, folder / "audio.pcm")
    timeline["samples"] = samples
    timeline["duration"] = samples / 22050
    write_json(manifest, timeline)
    write_manifest(folder/'audio-cache.json',key,{'pcm':folder/'audio.pcm','timeline':manifest})
    return folder, timeline


def ass_time(seconds):
    centiseconds = round(seconds * 100)
    return f"{centiseconds // 360000}:{centiseconds // 6000 % 60:02}:{centiseconds // 100 % 60:02}.{centiseconds % 100:02}"


def wrap_text(text, size, width=790, context=False, last=False):
    from PIL import ImageFont
    font = ImageFont.truetype(str(FONT), size)
    words = text.replace("\\", "／").replace("{", "(").replace("}", ")").split()
    lines = []
    line = ""
    for word in words:
        candidate = (line + " " + word).strip()
        if line and font.getlength(candidate) > width:
            lines.append(line)
            line = word
        else:
            line = candidate
    if line:
        lines.append(line)
    if context and len(lines) > 2:
        lines = lines[-2:] if last else lines[:2]
        if last:
            lines[0] = "… " + lines[0]
        else:
            lines[-1] += " …"
    if not context and len(lines) > 5:
        raise ValueError("Фраза не помещается на экран. Разделите её на более короткие реплики")
    return r"\N".join(lines)


def paginate(text):
    """Keep every word while fitting imported, long segments onto four-line pages."""
    from PIL import ImageFont
    font = ImageFont.truetype(str(FONT), 38)
    lines = []
    line = ""
    for word in text.split():
        candidate = (line + " " + word).strip()
        if line and font.getlength(candidate) > 790:
            lines.append(line)
            line = word
        else:
            line = candidate
    if line:
        lines.append(line)
    return [" ".join(lines[index:index + 4]) for index in range(0, len(lines), 4)]


def write_subtitles(path, config, timeline, duration):
    events = []

    def add(start, end, style, text, position):
        end = min(end, duration)
        if end > start:
            events.append(f"Dialogue: 0,{ass_time(start)},{ass_time(end)},{style},,0,0,0,,{{{position}}}{text}")

    add(0, duration, "Book", wrap_text(config["title"].upper(), 42, 900), r"\pos(960,100)")
    add(0, min(4, duration), "Active", "Озвучка film", r"\an8\pos(960,460)\fs56\fad(500,200)")
    names = config.get("characters", [])
    for name, x in zip(names, (220, 1700)):
        add(0, duration, "Heading", wrap_text(name, 24), fr"\pos({x},1000)")
    for chapter in timeline["chapters"]:
        add(chapter["start"], chapter["end"], "Heading", wrap_text(chapter["title"], 24, 820), r"\pos(960,195)")
        add(chapter["start"], chapter["end"], "Speaker", str(chapter["number"]), r"\an8\pos(960,910)")
    rows = timeline["segments"]
    for index, row in enumerate(rows):
        start, end = row["start"], row["end"]
        role = {"n": "Рассказчик", "extra": "Игрок", "reception": "Регистратор"}.get(row["role"], row["role"])
        add(start, end, "Speaker", wrap_text(role, 18), r"\pos(565,395)")
        add(start, end, "Active", wrap_text(row["text"], 38), r"\pos(565,445)\fad(100,80)")
        if index and rows[index - 1]["chapter"] == row["chapter"]:
            add(start, end, "Context", wrap_text(rows[index - 1]["text"], 25, context=True, last=True), r"\pos(565,290)")
        if index + 1 < len(rows) and rows[index + 1]["chapter"] == row["chapter"]:
            add(start, end, "Context", wrap_text(rows[index + 1]["text"], 25, context=True), r"\pos(565,765)")
    if duration >= timeline["duration"]:
        add(duration - 2, duration, "Heading", "Продолжение следует", r"\pos(960,480)")
    styles = (ROOT / "assets" / "styles.ass").read_text(encoding="utf-8")
    path.write_text(styles + "\n".join(events), encoding="utf-8-sig")


def encode_base(config, audio, timeline, preview):
    duration = min(preview, timeline["duration"]) if preview else timeline["duration"]
    key = fingerprint([file_hash(audio / "timeline.json"), file_hash(config["background"]),
                       config["title"], config.get("characters", []), config["fps"], config["preset"], config["crf"], duration,
                       file_hash(Path(__file__)), file_hash(ROOT / "assets" / "styles.ass"), file_hash(FONT)])
    folder = config["cache"] / "video" / key
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / "body.mp4"
    if stage_valid(target,key):
        print("Основное видео взято из кэша", flush=True)
        return target, duration
    (folder / "fonts").mkdir(exist_ok=True)
    shutil.copy2(FONT, folder / "fonts" / "font.ttf")
    write_subtitles(folder / "teleprompter.ass", config, timeline, duration)
    temporary = folder / "body.partial.mp4"
    print(f"Кодирование основного видео, {duration / 60:.1f} мин. Прогресс: {folder / 'progress.txt'}", flush=True)
    subprocess.run(["ffmpeg", "-v", "warning", "-y", "-loop", "1", "-framerate", "1",
                    "-i", str(config["background"]), "-map", "0:v", "-an", "-vf",
                    f"scale=1920:1080,setsar=1,fps={config['fps']},ass=teleprompter.ass:fontsdir=fonts",
                    "-t", str(duration), "-c:v", "libx264", "-preset", config["preset"], "-tune", "stillimage",
                    "-crf", str(config["crf"]), "-pix_fmt", "yuv420p", "-threads", "2", "-filter_threads", "1",
                    "-movflags", "+faststart", "-progress", "progress.txt",
                    "-nostats", str(temporary)], cwd=folder, check=True)
    os.replace(temporary, target)
    record_stage(target,key)
    return target, duration


def metadata_value(value):
    return value.replace("\\", "\\\\").replace("\n", " ").replace("=", "\\=").replace(";", "\\;").replace("#", "\\#")


def write_chapters(path, title, timeline, duration, offset):
    text = ";FFMETADATA1\ntitle=" + metadata_value(title) + "\n"
    first = True
    for chapter in timeline["chapters"]:
        if chapter["start"] >= duration:
            continue
        # MP4 chapter tracks and YouTube include the opening in the first chapter.
        start = 0 if first else round((chapter["start"] + offset) * 1000)
        first = False
        end = round((min(chapter["end"], duration) + offset) * 1000)
        text += f"\n[CHAPTER]\nTIMEBASE=1/1000\nSTART={start}\nEND={end}\ntitle={metadata_value(chapter['title'])}\n"
    path.write_text(text, encoding="utf-8")


def encode_audio(config, audio, duration, offset):
    key = fingerprint([file_hash(audio / "audio.pcm"), duration, offset, file_hash(Path(__file__))])
    folder = config["cache"] / "soundtrack" / key
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / "audio.m4a"
    if stage_valid(target,key):
        return target
    filters = f"atrim=duration={duration},asetpts=N/SR/TB"
    if offset:
        filters = f"atrim=duration={duration},adelay={round(offset * 1000)}:all=1,apad=pad_dur={offset},asetpts=N/SR/TB"
    temporary = folder / "audio.partial.m4a"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "s16le", "-ar", "22050", "-ac", "1",
                    "-i", str(audio / "audio.pcm"), "-af", filters, "-c:a", "aac", "-ar", "48000",
                    "-b:a", "128k", str(temporary)], check=True)
    os.replace(temporary, target)
    record_stage(target,key)
    return target


def finalize(config, body, audio, timeline, duration):
    channel = config.get("channel")
    key = fingerprint([file_hash(body),file_hash(Path(__file__)),config["title"],config["fps"],config["preset"],config["crf"],duration,file_hash(audio / "timeline.json"),
                       {**channel, "image": file_hash(channel["image"])} if channel else None])
    folder = config["cache"] / "final" / key
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / "video.mp4"
    offset = channel["seconds"] if channel else 0
    if stage_valid(target,key):
        print("Итоговое видео взято из кэша", flush=True)
        return target, duration + offset * 2
    shutil.copy2(FONT, folder / "font.ttf")
    write_chapters(folder / "chapters.ffmeta", config["title"], timeline, duration, offset)
    # Local, fixed filenames keep FFmpeg filter and concat paths portable on Windows.
    local_body=folder / "body.mp4"
    local_body.unlink(missing_ok=True)
    try:os.link(body,local_body)
    except OSError:shutil.copyfile(body,local_body)
    if channel:
        (folder / "channel.txt").write_text(channel["name"], encoding="utf-8")
        if channel.get("mode", "icon") == "background":
            scale = "scale=1920:1080:force_original_aspect_ratio=decrease,pad=1920:1080:(ow-iw)/2:(oh-ih)/2:color=0x07121d"
        else:
            scale = "scale=720:720:force_original_aspect_ratio=decrease,pad=1920:1080:(ow-iw)/2:(oh-ih)/2:color=0x07121d"
        filters = scale + f",setsar=1,drawtext=fontfile=font.ttf:textfile=channel.txt:expansion=none:fontcolor=white:fontsize=42:x=(w-tw)/2:y=970,fps={config['fps']},format=yuv420p"
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-loop", "1", "-framerate", "1", "-i", str(channel["image"]),
                        "-vf", filters, "-t", str(offset), "-an", "-c:v", "libx264", "-preset", config["preset"],
                        "-tune", "stillimage", "-crf", str(config["crf"]), "-threads", "2", "-filter_threads", "1", "card.mp4"], cwd=folder, check=True)
        inputs = "file 'card.mp4'\nfile 'body.mp4'\nfile 'card.mp4'\n"
    else:
        inputs = "file 'body.mp4'\n"
    (folder / "video.concat").write_text(inputs)
    temporary = folder / "video.partial.mp4"
    soundtrack = encode_audio(config, audio, duration, offset)
    subprocess.run(["ffmpeg", "-v", "warning", "-y", "-f", "concat", "-safe", "0", "-i", "video.concat",
                    "-i", str(soundtrack),
                    "-i", "chapters.ffmeta", "-map", "0:v", "-map", "1:a", "-map_metadata", "2", "-map_chapters", "2",
                    "-c", "copy",
                    "-movflags", "+faststart", str(temporary)], cwd=folder, check=True)
    probe = json.loads(subprocess.check_output(["ffprobe", "-v", "error", "-show_format", "-show_streams",
                                               "-show_chapters", "-of", "json", str(temporary)]))
    expected = duration + offset * 2
    if abs(float(probe["format"]["duration"]) - expected) > max(.3, 2 / config["fps"]):
        raise ValueError("Длительность итогового файла отличается от таймлайна")
    expected_chapters = sum(chapter["start"] < duration for chapter in timeline["chapters"])
    if len(probe.get("chapters", [])) != expected_chapters:
        raise ValueError("В итоговом MP4 потерялись метки глав")
    os.replace(temporary, target)
    record_stage(target,key)
    (folder / "body.mp4").unlink()
    return target, expected


def publish(config, video, timeline, duration, offset):
    output = config["output"]
    output.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=output, suffix=".mp4", delete=False) as handle:
        temporary = Path(handle.name)
    try:
        shutil.copyfile(video, temporary)
        os.replace(temporary, output / "video.mp4")
    finally:
        temporary.unlink(missing_ok=True)
    lines = []
    for chapter in timeline["chapters"]:
        if chapter["start"] >= duration:
            continue
        seconds = 0 if not lines else round(chapter["start"] + offset)
        lines.append(f"{seconds // 3600:02}:{seconds // 60 % 60:02}:{seconds % 60:02} — {chapter['title']}")
    (output / "chapters.txt").write_text("\n".join(lines), encoding="utf-8")
    import html
    player = (ROOT / "assets" / "player.html").read_text(encoding="utf-8")
    (output / "index.html").write_text(player.replace("__TITLE__", html.escape(config["title"])), encoding="utf-8")
    write_json(output / "build.json", {"title": config["title"], "duration": duration + offset * 2,
                                       "source": str(video), "chapter_count": len(lines)})
    print(f"Готово: {output / 'video.mp4'}\nПлеер: {output / 'index.html'}", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project", type=Path)
    parser.add_argument("--check", action="store_true", help="Проверить проект без синтеза и кодирования")
    parser.add_argument("--preview-seconds", type=float, help="Собрать начало видео для проверки оформления")
    parser.add_argument("--jobs", type=int, default=1, help="Число параллельных задач синтеза глав")
    parser.add_argument("--prune-cache-days",type=int,help="Удалить неиспользуемые стадии старше заданного числа дней")
    parser.add_argument("--verify", action="store_true", help="Проверить декодирование всего итогового MP4")
    for option in ("tts", "converter", "converter-config", "openvoice-root"):
        parser.add_argument("--" + option, type=Path)
    args = parser.parse_args()
    lock = None
    try:
        if args.prune_cache_days is not None and args.prune_cache_days<1:raise ValueError('Возраст кэша должен быть положительным')
        if args.jobs < 1:
            raise ValueError("--jobs должен быть положительным")
        if args.preview_seconds is not None and (not math.isfinite(args.preview_seconds) or args.preview_seconds <= 0):
            raise ValueError("--preview-seconds должен быть положительным")
        config = load_project(args.project)
        if args.preview_seconds:
            config["output"] = config["output"].with_name(config["output"].name + "-preview")
        if args.check:
            print(f"Проект проверен. Глав: {len(config['chapters'])}. Результат: {config['output']}")
            return
        for tool in ("ffmpeg", "ffprobe"):
            if not shutil.which(tool):
                raise ValueError(f"Установите {tool} и добавьте его в PATH")
        config["cache"].mkdir(parents=True, exist_ok=True)
        lock_path = config["cache"] / "build.lock"
        try:
            lock = lock_path.open("x")
        except FileExistsError:
            raise ValueError(f"Уже идёт сборка проекта. После аварийного завершения удалите {lock_path}") from None
        lock.write(str(os.getpid()))
        lock.flush()
        if args.prune_cache_days:prune_cache(config['cache'],args.prune_cache_days)
        chapters = prepare_chapters(config, args)
        audio, timeline = prepare_audio(config, chapters)
        body, duration = encode_base(config, audio, timeline, args.preview_seconds)
        video, total = finalize(config, body, audio, timeline, duration)
        if args.verify:
            subprocess.run(["ffmpeg", "-v", "error", "-xerror", "-threads", "2", "-i", str(video),
                            "-f", "null", "-"], check=True)
        publish(config, video, timeline, duration, (total - duration) / 2)
    except (ValueError, KeyError, TypeError, OSError, subprocess.CalledProcessError) as error:
        parser.exit(1, f"Ошибка: {error}\n")
    finally:
        if lock is not None:
            lock.close()
            lock_path.unlink(missing_ok=True)


if __name__ == "__main__":
    main()
