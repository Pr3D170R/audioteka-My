"""Exercise the real upload CLI against a local fake gh, without credentials/network."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT=Path(__file__).resolve().parents[1]
FAKE_GH='''#!/usr/bin/env python3
import hashlib,json,os,sys
from pathlib import Path
assert os.environ['GH_TOKEN']=='test-only-credential'
p=Path(os.environ['FAKE_RELEASE_STATE']);state=json.loads(p.read_text());args=sys.argv[1:];url=args[1]
if '/releases/tags/' in url:result={'id':1}
elif '/assets?' in url and '--method' not in args:result=list(state.values())
elif url.startswith('https://uploads.github.com/'):
 name=url.split('name=')[1];assert name not in state
 blob=sys.stdin.buffer.read();assert len(blob)<=9_000_000
 result={'id':100+len(state),'name':name,'size':len(blob),'digest':'sha256:'+hashlib.sha256(blob).hexdigest()}
 state[name]=result;p.write_text(json.dumps(state))
else:raise RuntimeError('Unexpected API request '+url)
print(json.dumps(result))
'''

class ReleasePublicationTests(unittest.TestCase):
 def setUp(self):
  self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup);self.root=Path(self.temp.name)
  folder=self.root/'speech/606-620';folder.mkdir(parents=True)
  self.script=folder/'publish.py';shutil.copyfile(ROOT/'speech/606-620/publish.py',self.script)
  self.audio=self.root/'audio';self.audio.mkdir();self.state=self.root/'state.json';self.state.write_text('{}')
  self.assets=self.root/'release-assets.json';self.assets.write_text('{"previous.mp3":{"id":2}}')
  gh=self.root/'gh';gh.write_text(FAKE_GH);gh.chmod(0o755)
  self.env=os.environ.copy()
  for key in ('AUDIO_GITHUB_UPLOAD_TOKEN','AUDIO_GITHUB_TOKEN','GH_TOKEN','GITHUB_TOKEN'):self.env.pop(key,None)
  self.env.update(AUDIO_GITHUB_TOKEN='test-only-credential',FAKE_RELEASE_STATE=str(self.state),PATH=str(self.root)+os.pathsep+self.env['PATH'])
  self.manifest=self.root/'manifest.json'
 def prepare(self,blobs):
  rows=[]
  for number,blob in blobs.items():
   (self.audio/f'{number}.mp3').write_bytes(blob)
   rows.append({'chapter':number,'bytes':len(blob),'sha256':hashlib.sha256(blob).hexdigest()})
  self.manifest.write_text(json.dumps({'chapters':rows}))
 def run_upload(self):
  return subprocess.run([sys.executable,str(self.script),'--audio-dir',str(self.audio),'--manifest',str(self.manifest),'--upload'],env=self.env,capture_output=True,text=True)
 def test_whole_and_split_uploads_are_verified_and_idempotent(self):
  self.prepare({632:b'audio',633:b'x'*9_000_001});result=self.run_upload();self.assertEqual(result.returncode,0,result.stderr)
  assets=json.loads(self.assets.read_text());state=json.loads(self.state.read_text())
  self.assertIn('previous.mp3',assets);self.assertEqual(assets['632.mp3']['size'],5)
  self.assertEqual([p['size'] for p in assets['633.mp3']['parts']],[6_000_000,3_000_001])
  self.assertEqual(assets['633.mp3']['sha256'],hashlib.sha256(b'x'*9_000_001).hexdigest())
  result=self.run_upload();self.assertEqual(result.returncode,0,result.stderr)
  self.assertEqual(json.loads(self.state.read_text()),state)
  self.assertNotIn('test-only-credential',result.stdout+result.stderr)
 def test_remote_collision_cannot_replace_manifest(self):
  self.prepare({632:b'audio'});self.state.write_text(json.dumps({'632.mp3':{'id':9,'name':'632.mp3','size':5,'digest':'sha256:'+'0'*64}}))
  original=self.assets.read_bytes();result=self.run_upload();self.assertNotEqual(result.returncode,0)
  self.assertIn('SHA-256',result.stderr);self.assertEqual(self.assets.read_bytes(),original)
 def test_local_corruption_blocks_network_and_manifest_update(self):
  self.prepare({632:b'audio'});(self.audio/'632.mp3').write_bytes(b'other')
  original=self.assets.read_bytes();result=self.run_upload();self.assertNotEqual(result.returncode,0)
  self.assertEqual(self.state.read_text(),'{}');self.assertEqual(self.assets.read_bytes(),original)

if __name__=='__main__':unittest.main()
