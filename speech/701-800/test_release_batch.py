"""Backup failures and resume must not silently replace another asset."""
import hashlib
import io
import json
from pathlib import Path
import tarfile
import tempfile
import unittest
from unittest.mock import patch
import run_release_batch as batch


class ReleaseTests(unittest.TestCase):
    def test_lossless_archive_is_reproducible_and_complete(self):
        with tempfile.TemporaryDirectory() as name:
            root = Path(name)
            cache = root/'cache'
            cache.mkdir()
            raw = b'\x00\x01'*100
            (cache/'chunk.pcm').write_bytes(raw)
            (cache/'chunk.json').write_text(json.dumps({'bytes':len(raw), 'sha256':hashlib.sha256(raw).hexdigest()}))
            for f in ('manifest.json','report.json','timings.json','takes.json'):
                (root/f).write_text('{}')
            blob = batch.archive(cache,root)
            self.assertEqual(blob,batch.archive(cache,root))
            with tarfile.open(fileobj=io.BytesIO(blob),mode='r:gz') as tar:
                self.assertEqual(tar.extractfile('cache/chunk.pcm').read(),raw)
                self.assertEqual(len(tar.getmembers()),6)

    def test_existing_asset_hash_or_size_mismatch_is_rejected(self):
        r = object.__new__(batch.Releases)
        for item in ({'id':1,'size':3,'digest':'sha256:'+'b'*64}, {'id':1,'size':4,'digest':'sha256:'+'a'*64}):
            with self.assertRaises(ValueError):
                r.check(item,3,'a'*64)

    def test_parts_have_exact_bytes_hash_and_order(self):
        r = object.__new__(batch.Releases)
        seen = []
        def asset(tag,name,blob):
            seen.append((name,blob))
            return {'id':len(seen),'size':len(blob),'sha256':hashlib.sha256(blob).hexdigest()}
        r.asset = asset
        with patch.object(batch,'PART',3):
            result = r.blob('tag','chapter.mp3',b'abcdefgh')
        self.assertEqual(seen,[('chapter.mp3.part000',b'abc'),('chapter.mp3.part001',b'def'),('chapter.mp3.part002',b'gh')])
        self.assertEqual(sum(p['size'] for p in result['parts']),result['size'])
        self.assertEqual(result['sha256'],hashlib.sha256(b'abcdefgh').hexdigest())


if __name__ == '__main__':
    unittest.main()
