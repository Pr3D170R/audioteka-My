"""Compare current player with the pre-optimization commit on a delayed local server."""
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from pathlib import Path
from threading import Thread
import json
import shutil
import subprocess
import tempfile
import time
from playwright.sync_api import sync_playwright
ROOT=Path(__file__).resolve().parents[1]
class Handler(BaseHTTPRequestHandler):
 html='';audio=b''
 def log_message(self,*args):pass
 def do_GET(self):
  path=self.path.split('?')[0]
  if path=='/':content=self.html.encode();kind='text/html'
  elif path in ('/me','/catalog','/audio-variants'):
   time.sleep(.1);kind='application/json'
   content=json.dumps({'/me':{'id':'bench','owner':False,'label':'Benchmark','progress':{},'revision':0,'globalLimit':50},
    '/catalog':{'books':[{'id':'king','title':'Аватар Короля'}],'tracks':[],'history':{}},'/audio-variants':{}}[path]).encode()
  elif path.endswith('.mp3'):time.sleep(.1);content=self.audio;kind='audio/mpeg'
  else:self.send_response(404);self.end_headers();return
  self.send_response(200);self.send_header('Content-Type',kind);self.send_header('Content-Length',str(len(content)));self.end_headers()
  try:self.wfile.write(content)
  except (BrokenPipeError,ConnectionResetError):pass
 def do_POST(self):
  self.rfile.read(int(self.headers.get('Content-Length',0)))
  self.send_response(200);self.send_header('Content-Type','application/json');self.end_headers();self.wfile.write(b'{"rev":1}')
with tempfile.TemporaryDirectory() as temp:
 path=Path(temp)/'fixture.mp3'
 subprocess.run(['ffmpeg','-v','error','-y','-f','lavfi','-i','sine=frequency=440:sample_rate=24000','-t','1','-b:a','96k',str(path)],check=True)
 Handler.audio=path.read_bytes()
 server=ThreadingHTTPServer(('127.0.0.1',0),Handler);Thread(target=server.serve_forever,daemon=True).start()
 result={'scope':'Local Chromium, fresh storage, 100 ms response delay for each API and MP3, one-second synthetic tone, no bandwidth limit','baseline_commit':'f56d8a3'}
 with sync_playwright() as pw:
  browser=pw.chromium.launch(executable_path=shutil.which('chromium'),args=['--no-sandbox','--disable-dev-shm-usage'])
  for name in ('baseline','optimized'):
   Handler.html=subprocess.check_output(['git','show','f56d8a3:public/index.html'],cwd=ROOT,text=True) if name=='baseline' else (ROOT/'public/index.html').read_text()
   context=browser.new_context(service_workers='block');page=context.new_page()
   page.add_init_script("window.playingAt=0;document.addEventListener('playing',()=>window.playingAt=performance.now(),true)")
   page.goto(f'http://127.0.0.1:{server.server_port}/?book=king#500')
   page.wait_for_function("document.querySelector('#num').textContent.includes('500')")
   ready=page.evaluate('performance.now()');page.click('#play');page.wait_for_function('window.playingAt>0')
   result[name]={'controls_ready_ms':ready,'playing_ms':page.evaluate('window.playingAt'),'chapter_rows':page.locator('#list .row').count()}
   context.close()
  browser.close()
 server.shutdown();server.server_close()
 (ROOT/'docs/optimization/STARTUP-MEASUREMENTS.json').write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n')
 print(json.dumps(result,indent=2))
