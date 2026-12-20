"""Exercise the normal CLI with ready audio, without speech models."""

import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from build import ROOT


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "Нужны FFmpeg и ffprobe")
class CachedMovieTests(unittest.TestCase):
    def test_branding_reuses_body_and_soundtrack(self):
        with tempfile.TemporaryDirectory() as temporary:
            folder = Path(temporary)
            audio = folder / "ready"
            audio.mkdir()
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i",
                            "anullsrc=r=22050:cl=mono", "-t", "1", "-b:a", "128k",
                            str(audio / "chapter.mp3")], check=True)
            (audio / "segments.json").write_text(json.dumps([
                {"start": 0, "duration": .8, "role": "n", "text": "Пробная озвучка."}
            ], ensure_ascii=False))
            project = {"title": "Проверка сборки", "fps": 5,
                       "background": str(ROOT / "assets" / "background.png"),
                       "channel": {"name": "@Test", "image": str(ROOT / "assets" / "channel.png"),
                                   "mode": "background", "seconds": 1},
                       "output": "result", "chapters": [
                           {"number": number, "title": f"Глава {number}", "render": "ready"}
                           for number in (1, 2)]}
            path = folder / "project.json"

            def run():
                path.write_text(json.dumps(project, ensure_ascii=False), encoding="utf-8")
                result = subprocess.run([sys.executable, str(ROOT / "build.py"), str(path), "--verify"],
                                        capture_output=True, text=True)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                return result.stdout

            def cached_media():
                return {str(p): (p.stat().st_size, p.stat().st_mtime_ns)
                        for p in (folder / ".video-cache").rglob("*")
                        if p.is_file() and p.suffix in (".pcm", ".m4a", ".mp4")}

            run()
            probe = json.loads(subprocess.check_output(["ffprobe", "-v", "error", "-show_chapters",
                                                       "-show_streams", "-of", "json",
                                                       str(folder / "result" / "video.mp4")]))
            self.assertEqual(len(probe["chapters"]), 2)
            self.assertEqual(float(probe["chapters"][0]["start_time"]), 0)
            self.assertAlmostEqual(float(probe["chapters"][1]["start_time"]), 8, delta=.1)
            video = next(stream for stream in probe["streams"] if stream["codec_type"] == "video")
            self.assertEqual((video["width"], video["height"]), (1920, 1080))
            before = cached_media()
            self.assertIn("Итоговое видео взято из кэша", run())
            self.assertEqual(before, cached_media())
            project["channel"]["name"] = "@Test 100%: voice's"
            self.assertIn("Основное видео взято из кэша", run())
            after = cached_media()
            self.assertTrue(all(after.get(path) == metadata for path, metadata in before.items()))
            new_paths = set(after) - set(before)
            self.assertTrue(new_paths)
            self.assertTrue(all("final" in Path(path).parts for path in new_paths))


if __name__ == "__main__":
    unittest.main()
