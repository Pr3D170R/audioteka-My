"""Validation regressions that do not require downloading speech models."""

import json
from pathlib import Path
import tempfile
import unittest

from render import load_inputs


class ScriptValidationTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        self.script = self.root / "chapter.json"
        original = Path(__file__).with_name("voices.json")
        config = json.loads(original.read_text())
        for voice in config['voices'].values():
            if voice.get('reference'):
                voice['reference']=str((original.parent/voice['reference']).resolve())
            if voice.get('voice_path'):
                fixture=self.root/Path(voice['voice_path']).name
                fixture.write_bytes(b'voice parameter fixture, no synthesis')
                voice['voice_path']=str(fixture)
        self.config=self.root/'voices.json'
        self.config.write_text(json.dumps(config))

    def tearDown(self):
        self.temporary.cleanup()

    def test_existing_rows_keep_asides_and_resolve_aliases(self):
        rows = [[44, "E", "Ты готов?"], [44, "n", "спросил Е Сю."],
                [45, "B", "Да!"]]
        self.script.write_text(json.dumps(rows, ensure_ascii=False), encoding="utf-8-sig")
        prepared = load_inputs(self.script, self.config)
        self.assertEqual([row[:3] for row in prepared],
                         [(44, "Е Сю", "Ты готов?"), (44, "n", "спросил Е Сю."),
                          (45, "Булочка", "Да!")])
        self.assertTrue(Path(prepared[2][3]["reference"]).is_file())

    def test_unknown_character_does_not_silently_use_narrator(self):
        self.script.write_text(json.dumps([[1, "UNKNOWN", "Привет!"]]))
        with self.assertRaisesRegex(ValueError, "неизвестный голос"):
            load_inputs(self.script, self.config)

    def test_narrator_uses_saved_voice_from_previous_chapters(self):
        self.script.write_text(json.dumps([[0, "n", "Пробная озвучка."]]))
        voice = load_inputs(self.script, self.config)[0][3]
        self.assertEqual(voice["speaker"], "random")
        self.assertEqual(Path(voice["voice_path"]).name, "man10.pt")
        self.assertTrue(Path(voice["voice_path"]).is_file())

    def test_reference_paths_follow_custom_config_directory(self):
        config = self.root / "voices.json"
        config.write_text(json.dumps({"voices": {"test": {"speaker": "aidar",
                                          "reference": "missing.wav"}}}))
        self.script.write_text(json.dumps([[1, "test", "Привет!"]]))
        with self.assertRaisesRegex(ValueError, "Нет образца"):
            load_inputs(self.script, config)
        (self.root / "missing.wav").write_bytes(b"reference placeholder")
        prepared = load_inputs(self.script, config)
        self.assertEqual(prepared[0][3]["reference"], str(self.root / "missing.wav"))


if __name__ == "__main__":
    unittest.main()
