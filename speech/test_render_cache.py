"""Cache regressions without speech models or publication to external services."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from render_cache import (inputs_hash, file_hash, FileHashes, load_segment,
                          save_segment, valid_artifacts, write_manifest, pcm16_chunks)


class CacheTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def test_hash_is_canonical_and_tracks_all_render_inputs(self):
        data = {'text': 'зам+ок', 'role': 'E', 'prosody': 'quiet', 'model': 'v1',
                'sample': 'speaker1', 'processing': 1, 'algorithm': 1}
        self.assertEqual(inputs_hash(data), inputs_hash(dict(reversed(list(data.items())))))
        for key in data:
            with self.subTest(key=key):
                self.assertNotEqual(inputs_hash(data), inputs_hash({**data, key: 'changed'}))

    def test_segment_hash_rejects_corruption_and_missing_legacy_metadata(self):
        path = self.root / 'line.pcm'
        path.write_bytes(b'old')
        self.assertIsNone(load_segment(path, 'inputs'))
        save_segment(path, 'inputs', b'good')
        self.assertEqual(load_segment(path, 'inputs'), b'good')
        self.assertIsNone(load_segment(path, 'changed-inputs'))
        path.write_bytes(b'evil')
        self.assertIsNone(load_segment(path, 'inputs'))
        Path(str(path) + '.json').write_text('[]')
        self.assertIsNone(load_segment(path, 'inputs'))

    def test_chunked_pcm_is_byte_identical_at_clipping_and_rounding_boundaries(self):
        import numpy as np
        samples=np.concatenate([np.linspace(-1,1,10001),np.array([0,.5/32767,1.5/32767,-.5/32767])])
        for dtype in (np.float32,np.float64):
            values=samples.astype(dtype)
            baseline=np.round(np.clip(values,-.998,.998)*32767).astype('<i2').tobytes()
            self.assertEqual(b''.join(pcm16_chunks(values,103)),baseline)

    def test_final_manifest_checks_every_artifact(self):
        artifacts = {name: self.root / name for name in ('mp3', 'times', 'cues')}
        for path in artifacts.values():
            path.write_bytes(b'valid')
        manifest = self.root / 'audit.json'
        write_manifest(manifest, 'inputs', artifacts)
        self.assertTrue(valid_artifacts(manifest, 'inputs', artifacts))
        for path in artifacts.values():
            path.write_bytes(b'wrong')
            self.assertFalse(valid_artifacts(manifest, 'inputs', artifacts))
            path.write_bytes(b'valid')
        artifacts['cues'].unlink()
        self.assertFalse(valid_artifacts(manifest, 'inputs', artifacts))

    def test_large_resource_hash_is_reused_and_updated_after_same_size_edit(self):
        path = self.root / 'model'
        path.write_bytes(b'aaaa')
        hashes = FileHashes()
        with patch('render_cache.file_hash', wraps=file_hash) as digest:
            first = hashes(path)
            self.assertEqual(hashes(path), first)
            self.assertEqual(digest.call_count, 1)
            path.write_bytes(b'bbbb')
            self.assertNotEqual(hashes(path), first)
            self.assertEqual(digest.call_count, 2)


@unittest.skipUnless(shutil.which('ffmpeg'), 'ffmpeg required for integration fixtures')
class LegacyRendererTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.speech = self.root / 'speech'
        self.renderer = self.speech / '606-620'
        self.renderer.mkdir(parents=True)
        shutil.copyfile(Path(__file__).with_name('606-620') / 'render.py', self.renderer / 'render.py')
        shutil.copyfile(Path(__file__).with_name('render_cache.py'), self.speech / 'render_cache.py')
        self.models = self.root / 'models'
        self.models.mkdir()
        (self.models / 'redo').mkdir()
        (self.models / 'trial').mkdir()
        for name in ('ru.pt', 'man10.pt', 'man9.pt', 'emb.pt', 'trial/bun.pt'):
            (self.models / name).write_bytes(b'model fixture')
        (self.models / 'voices600.py').write_text('''from pathlib import Path
voices={'n':('man10.pt',1),'E':('man9.pt',1),'B':('trial/bun.pt',1)}
def chunks(text):return [text]
def synth(text,role,rate):
 with Path('calls.txt').open('a') as log:log.write(role+' '+text+'\\n')
 return b'\\x01\\x00'*2400
''')
        for folder in ('scripts', 'display', 'source'):
            (self.renderer / folder).mkdir()
        self.rows = [[0, 'n', 'Глава'], [1, 'E', 'зам+ок'], [2, 'B', 'Привет!']]
        self.write_rows()
        self.write_json('display/606.json', ['Глава', 'замок', 'Привет!'])
        self.write_json('scripts/606.prosody.json', [{'mood': 'normal'}] * 3)
        (self.renderer / 'source/606.txt').write_text('Глава 606\nТекст')
        self.output = self.root / 'output'

    def write_json(self, path, value):
        (self.renderer / path).write_text(json.dumps(value, ensure_ascii=False))

    def write_rows(self):
        self.write_json('scripts/606.json', self.rows)

    def render(self):
        result = subprocess.run([sys.executable, str(self.renderer / 'render.py'),
                                 '--model-root', str(self.models), '--output', str(self.output),
                                 '--chapters', '606'], capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout

    def calls(self):
        return (self.models / 'calls.txt').read_text().splitlines()

    def test_unchanged_run_skips_synthesis_but_accent_change_rebuilds_one_line(self):
        self.render()
        self.assertEqual(len(self.calls()), 3)
        first = json.loads((self.output / '606.json').read_text())
        self.assertIn('CACHED 606', self.render())
        self.assertEqual(len(self.calls()), 3)
        self.rows[1][2] = 'з+амок'
        self.write_rows()
        self.render()
        self.assertEqual(len(self.calls()), 4)
        self.assertEqual(self.calls()[-1], 'E з+амок')
        second = json.loads((self.output / '606.json').read_text())
        self.assertNotEqual(first['inputs_hash'], second['inputs_hash'])

    def test_role_sample_and_prosody_changes_only_resynthesize_affected_line(self):
        self.render()
        (self.models / 'man9.pt').write_bytes(b'changed sample')
        self.render()
        self.assertEqual(len(self.calls()), 4)
        self.assertTrue(self.calls()[-1].startswith('E '))
        self.rows[1][1] = 'B'
        self.write_rows()
        self.render()
        self.assertEqual(len(self.calls()), 5)
        self.assertTrue(self.calls()[-1].startswith('B '))
        self.write_json('scripts/606.prosody.json', [{'mood':'normal'}, {'mood':'quiet'}, {'mood':'normal'}])
        self.render()
        self.assertEqual(len(self.calls()), 6)

    def test_corrupt_output_reassembles_from_segments_and_refreshes_times_and_cues(self):
        self.render()
        (self.output / '606.mp3').write_bytes(b'broken mp3')
        self.render()
        self.assertEqual(len(self.calls()), 3)
        (self.output / '606.times.json').write_text('[]')
        self.render()
        self.assertEqual(len(self.calls()), 3)
        self.write_json('display/606.json', ['Глава', 'Новый текст суфлёра', 'Привет!'])
        self.render()
        self.assertEqual(len(self.calls()), 3)
        self.assertEqual(json.loads((self.output / '606.cues.json').read_text())[1][1], 'Новый текст суфлёра')

    def test_corrupt_segment_is_rebuilt_when_final_artifact_needs_recovery(self):
        self.render()
        path = next((self.output / 'segments/606').glob('*.pcm'))
        path.write_bytes(b'broken')
        (self.output / '606.mp3').unlink()
        self.render()
        self.assertEqual(len(self.calls()), 4)

    def test_model_and_algorithm_changes_invalidate_all_segments(self):
        self.render()
        (self.models / 'ru.pt').write_bytes(b'changed TTS model')
        self.render()
        self.assertEqual(len(self.calls()), 6)
        renderer=self.renderer / 'render.py'
        renderer.write_text(renderer.read_text()+'\n# algorithm revision\n')
        self.render()
        self.assertEqual(len(self.calls()), 9)

    def test_legacy_audit_without_inputs_hash_is_not_trusted(self):
        self.render()
        audit = self.output / '606.json'
        value = json.loads(audit.read_text())
        del value['inputs_hash']
        audit.write_text(json.dumps(value))
        output = self.render()
        self.assertIn('DONE 606', output)
        self.assertEqual(len(self.calls()), 3)


@unittest.skipUnless(shutil.which('ffmpeg'), 'ffmpeg required for integration fixtures')
class FilmRendererTests(unittest.TestCase):
    def setUp(self):
        import numpy as np
        self.np = np
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        for folder in ('film', 'voices600', 'shelf/public', 'castref'):
            (self.root / folder).mkdir(parents=True)
        (self.root / 'film/reference.wav').write_bytes(b'reference fixture')
        self.config = {'voices': {'Е Сю': {'reference':'reference.wav','speaker':'eugene'},
                                  'Булочка': {'speaker':'aidar'}}}
        self.save_config()
        self.rows = [[0,'n','Глава'], [1,'E','зам+ок'], [2,'B','Привет!']]
        self.save_rows()
        (self.root / 'voices600/500.times').write_text(json.dumps([[0,.25],[.25,.25],[.5,.25]]))
        (self.root / 'ru.pt').write_bytes(b'TTS fixture')
        (self.root / 'castref/converter.pth').write_bytes(b'converter fixture')
        (self.root / 'castref/config.json').write_text('{}')
        self.wave = (np.sin(np.arange(22050)*.05)*.1).astype('<f4')
        subprocess.run(['ffmpeg','-v','error','-y','-f','f32le','-ar','22050','-ac','1',
                        '-i','-','-b:a','96k',str(self.root / 'shelf/public/500.mp3')],
                       input=self.wave.tobytes(),check=True)
        self.calls = {'convert':0,'tts':0}

    def save_rows(self):
        (self.root / 'voices600/500.json').write_text(json.dumps(self.rows, ensure_ascii=False))

    def save_config(self):
        (self.root / 'film/voices.json').write_text(json.dumps(self.config, ensure_ascii=False))

    def render(self):
        import contextlib
        import io
        import os
        import runpy
        import types
        np=self.np
        calls=self.calls
        class Converter:
            def __init__(self):
                self.m=types.SimpleNamespace(requires_grad_=lambda value:None,modules=lambda:[])
            def embed(self,samples):return 1.0
            def convert(self,samples,*args):
                calls['convert']+=1
                return samples*.9
        class TTS:
            def apply_tts(self,**kwargs):
                calls['tts']+=1
                return types.SimpleNamespace(numpy=lambda:np.sin(np.arange(3000)*.05).astype('<f4')*.1)
        fake=types.ModuleType('voices')
        fake.__dict__.update({'Path':Path,'os':os,'json':json,'np':np,'sp':subprocess,'s':22050,
            'Converter':Converter,'clean':lambda samples:samples,'trim':lambda samples:samples,
            'get':lambda path:self.wave[:5000],
            'torch':types.SimpleNamespace(backends=types.SimpleNamespace(mkldnn=types.SimpleNamespace(enabled=True)),
                set_num_threads=lambda value:None,manual_seed=lambda value:None,
                _C=types.SimpleNamespace(_set_graph_executor_optimize=lambda value:None),
                package=types.SimpleNamespace(PackageImporter=lambda path:types.SimpleNamespace(load_pickle=lambda *args:TTS())))})
        cwd=Path.cwd()
        original_path=list(sys.path)
        output=io.StringIO()
        try:
            os.chdir(self.root / 'castref')
            with patch.dict(sys.modules,{'voices':fake}),patch.dict(os.environ,{'AUDIO_WORKSPACE':str(self.root)}),\
                 patch.object(sys,'argv',['film_batch.py','500']),contextlib.redirect_stdout(output):
                runpy.run_path(str(Path(__file__).resolve().with_name('film')/'film_batch.py'),run_name='__main__')
        finally:
            os.chdir(cwd)
            sys.path[:]=original_path
        return output.getvalue()

    def test_unchanged_run_and_accent_edit_reuse_other_voice(self):
        self.render()
        first=dict(self.calls)
        self.assertGreater(first['convert'],0)
        self.assertGreater(first['tts'],0)
        self.assertIn('CACHED 500',self.render())
        self.assertEqual(self.calls,first)
        self.rows[1][2]='з+амок'
        self.save_rows()
        self.render()
        self.assertGreater(self.calls['convert'],first['convert'])
        self.assertEqual(self.calls['tts'],first['tts'])

    def test_reference_edit_does_not_invalidate_synthetic_voice(self):
        self.render()
        first=dict(self.calls)
        (self.root / 'film/reference.wav').write_bytes(b'changed reference')
        self.render()
        self.assertGreater(self.calls['convert'],first['convert'])
        self.assertEqual(self.calls['tts'],first['tts'])

    def test_synthetic_text_edit_reuses_reference_voice(self):
        self.render()
        first=dict(self.calls)
        self.rows[2][2]='Другое слово!'
        self.save_rows()
        self.render()
        self.assertEqual(self.calls['convert'],first['convert'])
        self.assertGreater(self.calls['tts'],first['tts'])

    def test_corrupted_final_and_segment_are_validated(self):
        self.render()
        first=dict(self.calls)
        dest=self.root / 'film-output/500-film.mp3'
        dest.write_bytes(b'broken')
        self.render()
        self.assertEqual(self.calls,first)
        segment=next((self.root / 'film-output/segments/500').glob('2-*.npy'))
        segment.write_bytes(b'bad npy')
        dest.unlink()
        self.render()
        self.assertEqual(self.calls['convert'],first['convert'])
        self.assertGreater(self.calls['tts'],first['tts'])

    def test_failed_encoding_does_not_replace_previous_mp3_or_audit(self):
        self.render()
        dest=self.root / 'film-output/500-film.mp3'
        audit=self.root / 'film-output/500.json'
        previous_audio=dest.read_bytes()
        previous_audit=audit.read_bytes()
        self.rows[1][2]='Другая реплика'
        self.save_rows()
        with patch('render_cache.encode_pcm16',side_effect=subprocess.CalledProcessError(1,['ffmpeg'])):
            with self.assertRaises(subprocess.CalledProcessError):
                self.render()
        self.assertEqual(dest.read_bytes(),previous_audio)
        self.assertEqual(audit.read_bytes(),previous_audit)



if __name__ == '__main__':
    unittest.main()
