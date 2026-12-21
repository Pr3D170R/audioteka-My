import json
from pathlib import Path
import os
import shutil
import sys
import tempfile
import unittest
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from catalogue import build_catalogue
from player_transform import replace_once

class CatalogueTests(unittest.TestCase):
 def setUp(self):
  self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
  self.root=Path(self.temp.name);self.cwd=Path.cwd();self.addCleanup(os.chdir,self.cwd)
  for name in ('before-library.html','film-assets.json','additional-chapters.json'):shutil.copyfile(ROOT/name,self.root/name)
  shutil.copytree(ROOT/'public/cues',self.root/'public/cues')
  self.extra=json.loads((ROOT/'extra.json').read_text());self.assets=json.loads((ROOT/'release-assets.json').read_text())
  self.additional=json.loads((ROOT/'additional-chapters.json').read_text())
  os.chdir(self.root)
 def test_valid_catalogue_preserves_numbers_and_versions(self):
  result=build_catalogue(self.extra,self.assets)
  self.assertEqual([row['number'] for row in result],list(range(344,401+len(self.extra)))+[row['number'] for row in self.additional])
  self.assertEqual(result[500-344]['version'],'sha256:'+self.assets['500.mp3']['sha256'])
  self.assertTrue(result[500-344]['cueVersion'])
  last=self.additional[-1]['number']
  self.assertEqual(result[-1]['path'],f'/{last}.mp3')
  self.assertEqual(result[-1]['cues'],f'/cues/{last}.json')
 def test_missing_new_chapter_cues_are_rejected(self):
  (self.root/'public/cues/700.json').unlink()
  with self.assertRaises(FileNotFoundError):build_catalogue(self.extra,self.assets)
 def test_duplicate_or_out_of_order_additional_number_is_rejected(self):
  path=self.root/'additional-chapters.json';rows=json.loads(path.read_text())
  rows[1]['number']=rows[0]['number'];path.write_text(json.dumps(rows))
  with self.assertRaises(ValueError):build_catalogue(self.extra,self.assets)
 def test_corrupt_content_version_is_rejected(self):
  self.assets['500.mp3']['sha256']='bad'
  with self.assertRaises(ValueError):build_catalogue(self.extra,self.assets)
 def test_missing_cues_are_rejected(self):
  (self.root/'public/cues/500.json').unlink()
  with self.assertRaises(FileNotFoundError):build_catalogue(self.extra,self.assets)
 def test_invalid_times_are_rejected(self):
  (self.root/'public/cues/500.json').write_text('[[2,"a"],[1,"b"]]')
  with self.assertRaises(ValueError):build_catalogue(self.extra,self.assets)
 def test_missing_or_duplicate_template_anchor_is_rejected(self):
  for text in ('missing','anchor anchor'):
   with self.assertRaises(ValueError):replace_once(text,'anchor','new')
