"""Deterministic build and JavaScript syntax checks, without deployment."""
from pathlib import Path
import re
import subprocess
import sys
import tempfile
root=Path(__file__).resolve().parents[1]
subprocess.run([sys.executable,'build.py'],cwd=root,check=True)
first={name:(root/name).read_bytes() for name in ('public/index.html','static-catalog.json')}
subprocess.run([sys.executable,'build.py'],cwd=root,check=True)
for name,content in first.items():
 if (root/name).read_bytes()!=content:raise ValueError('Невоспроизводимая сборка '+name)
html=(root/'public/index.html').read_text()
with tempfile.TemporaryDirectory() as folder:
 script=Path(folder)/'player.mjs'
 script.write_text(re.search(r'<script[^>]*>(.*?)</script>',html,re.S).group(1))
 subprocess.run(['node','--check',str(script)],check=True)
for path in ('worker.js','release-audio.js','audio-version.js','audio-storage.js','public/sw.js'):
 subprocess.run(['node','--check',str(root/path)],check=True)
print('Catalogue, deterministic build and syntax passed')
