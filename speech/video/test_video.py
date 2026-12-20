import http.client
from functools import partial
from http.server import ThreadingHTTPServer
import json
from pathlib import Path
import tempfile
from threading import Thread
import unittest

from build import ROOT, load_project, paginate, validate_segments, wrap_text, write_chapters
from serve import PlayerHandler


class VideoInputTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)

    def tearDown(self):
        self.temporary.cleanup()

    def test_project_paths_and_duplicate_chapters(self):
        project = json.loads((ROOT / "example.json").read_text())
        project["background"] = str(ROOT / "assets" / "background.png")
        project["channel"]["image"] = str(ROOT / "assets" / "channel.png")
        project["chapters"][0]["script"] = str(ROOT / "examples" / "chapter.json")
        path = self.root / "project.json"
        path.write_text(json.dumps(project))
        loaded = load_project(path)
        self.assertEqual(loaded["output"], self.root / "output" / "example")
        self.assertEqual(loaded["channel"]["seconds"], 1)
        project["chapters"].append(project["chapters"][0].copy())
        path.write_text(json.dumps(project))
        with self.assertRaisesRegex(ValueError, "уникальными"):
            load_project(path)

    def test_long_imported_text_keeps_every_word(self):
        text = "Длинная реплика должна оставаться целой по смыслу. " * 35
        pages = paginate(text)
        self.assertGreater(len(pages), 1)
        self.assertEqual(" ".join(pages).split(), text.split())
        self.assertTrue(all(wrap_text(page, 38).count(r"\N") < 4 for page in pages))

    def test_overlapping_and_nonfinite_timings_are_rejected(self):
        rows = [{"start": 0, "duration": 2, "role": "n"},
                {"start": 1, "duration": 1, "role": "n"}]
        with self.assertRaisesRegex(ValueError, "пересекающиеся"):
            validate_segments(rows, ["Раз", "Два"], 10)
        rows[1]["start"] = float("nan")
        with self.assertRaisesRegex(ValueError, "конечными"):
            validate_segments(rows, ["Раз", "Два"], 10)

    def test_branding_shifts_markers_and_preview_omits_later_chapters(self):
        timeline = {"chapters": [{"start": 4, "end": 12, "title": "Глава = один"},
                                 {"start": 14, "end": 20, "title": "Глава два"},
                                 {"start": 22, "end": 30, "title": "Глава три"}]}
        path = self.root / "chapters.ffmeta"
        write_chapters(path, "Проба", timeline, duration=18, offset=1)
        text = path.read_text()
        self.assertIn("START=0", text)
        self.assertIn("START=15000", text)
        self.assertIn("END=19000", text)
        self.assertIn(r"Глава \= один", text)
        self.assertEqual(text.count("[CHAPTER]"), 2)


class MediaRangeTests(unittest.TestCase):
    def test_audio_and_video_byte_ranges(self):
        with tempfile.TemporaryDirectory() as directory:
            payload = bytes(range(256)) * 4
            root = Path(directory)
            for name in ("chapter.mp3", "video.mp4"):
                (root / name).write_bytes(payload)
            handler = partial(PlayerHandler, directory=directory)
            server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
            worker = Thread(target=server.serve_forever, daemon=True)
            worker.start()
            try:
                for name, mime in (("chapter.mp3", "audio/mpeg"), ("video.mp4", "video/mp4")):
                    connection = http.client.HTTPConnection(*server.server_address)
                    connection.request("GET", "/" + name, headers={"Range": "bytes=50-99"})
                    response = connection.getresponse()
                    self.assertEqual(response.status, 206)
                    self.assertEqual(response.getheader("Content-Type"), mime)
                    self.assertEqual(response.read(), payload[50:100])
                    connection.close()
                connection = http.client.HTTPConnection(*server.server_address)
                connection.request("GET", "/video.mp4", headers={"Range": "bytes=9999-"})
                response = connection.getresponse()
                self.assertEqual(response.status, 416)
                self.assertEqual(response.getheader("Content-Range"), "bytes */1024")
                response.read()
                connection.close()
            finally:
                server.shutdown()
                server.server_close()
                worker.join()


if __name__ == "__main__":
    unittest.main()
