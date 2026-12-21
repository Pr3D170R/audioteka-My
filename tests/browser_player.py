"""Local browser fixtures. No production service or credentials are used."""
import json
from pathlib import Path
import unittest
import os,shutil
import time
from playwright.sync_api import sync_playwright

ROOT=Path(__file__).resolve().parents[1]

def child_memory_kib():
 # Linux PSS includes shared pages proportionally, rather than adding RSS twice.
 total=0;pending=[os.getpid()];seen=set()
 while pending:
  pid=pending.pop()
  if pid in seen:continue
  seen.add(pid)
  try:
   for children in Path(f'/proc/{pid}/task').glob('*/children'):pending.extend(map(int,children.read_text().split()))
   if pid!=os.getpid():
    total+=next((int(line.split()[1]) for line in Path(f'/proc/{pid}/smaps_rollup').read_text().splitlines() if line.startswith('Pss:')),0)
  except (OSError,ValueError):pass
 return total

class BrowserPlayerTests(unittest.TestCase):
 @classmethod
 def setUpClass(cls):
  cls.metrics={}
  cls.pw=sync_playwright().start()
  cls.browser=cls.pw.chromium.launch(executable_path=os.environ.get('CHROMIUM_PATH') or shutil.which('chromium'),args=['--no-sandbox','--disable-dev-shm-usage','--enable-precise-memory-info'])
 @classmethod
 def tearDownClass(cls):
  cls.browser.close();cls.pw.stop()
  if os.environ.get('AUDIO_MEASUREMENTS'):Path(os.environ['AUDIO_MEASUREMENTS']).write_text(json.dumps(cls.metrics,indent=2)+'\n')
 def setUp(self):
  self.context=self.browser.new_context(service_workers='block',accept_downloads=True)
  self.page=self.context.new_page();self.page.set_default_timeout(10000)
  self.errors=[];self.page.on('pageerror',lambda error:self.errors.append(str(error)))
  self.requests=[];self.tracks=[];self.owner=False;self.sync_conflict_once=False;self.revision=0;self.sync_requests=[];self.cue_rows=None
  def route(handler):
   path=handler.request.url.split('localhost:9827',1)[-1].split('?',1)[0];self.requests.append(path)
   if path=='/catalog':data={'books':[{'id':'king','title':'Аватар Короля'},{'id':'custom','title':'Другая книга'}],'tracks':self.tracks,'history':{}}
   elif path=='/me':data={'id':'fixture','label':'Reader','owner':self.owner,'progress':{},'revision':self.revision,'globalLimit':50}
   elif path=='/audio-variants':data={'500':{'size':4,'version':'asset:film'}}
   elif path=='/sync':
    self.sync_requests.append(json.loads(handler.request.post_data))
    if self.sync_conflict_once:
     self.sync_conflict_once=False;self.revision=7
     handler.fulfill(status=409,content_type='application/json',body='{}');return
    data={'rev':self.revision+1}
   elif path.startswith('/cues/'):
    data=self.cue_rows if self.cue_rows is not None else [[index*.5,'Строка '+str(index)] for index in range(500)]
   elif path in ('/','/index.html'):
    handler.fulfill(status=200,content_type='text/html',body=(ROOT/'public/index.html').read_text());return
   else:handler.fulfill(status=404,body='');return
   handler.fulfill(status=200,content_type='application/json',body=json.dumps(data))
  self.context.route('http://localhost:9827/**',route)
  self.page.add_init_script("window.writes=0;const set=Storage.prototype.setItem;Storage.prototype.setItem=function(k,v){if(k.startsWith('shelf:'))window.writes++;return set.call(this,k,v)}")
 def tearDown(self):
  self.context.close()
 def open(self,chapter,book='king'):
  self.page.goto('http://localhost:9827/?book='+book+'#'+str(chapter))
  self.page.wait_for_function("n=>document.querySelector('#num').textContent.includes(String(n))",arg=chapter)
  self.assertEqual(self.errors,[])
 def test_page_boundaries_far_navigation_and_variants(self):
  self.open(399)
  self.assertEqual(self.page.locator('#list .row').count(),50)
  self.metrics['chapter_rows']=50
  self.assertEqual(self.page.locator('#list .row b').last.text_content(),'399')
  self.page.click('#next')
  self.page.wait_for_function("document.querySelector('#num').textContent.includes('400')")
  self.assertEqual(self.page.locator('#list .row b').first.text_content(),'400')
  self.page.select_option('#jumpchapter',str(620-344))
  self.assertEqual(self.page.locator('#num').text_content(),'ГЛАВА 620')
  self.assertLessEqual(self.page.locator('#list .row').count(),50)
  self.page.select_option('#jumpchapter',str(500-344))
  self.page.select_option('#voiceVariant','film')
  self.assertIn('/film/500.mp3',self.page.locator('#audio').get_attribute('src'))
  self.assertEqual(self.errors,[])
 def test_long_chapter_option_does_not_collapse_landscape_player(self):
  last=json.loads((ROOT/'additional-chapters.json').read_text())[-1]['number']
  self.tracks=[{'id':'long','book':'king','num':last+1,'title':'Очень длинное название главы '*30,'duration':600,'size':4}]
  self.page.set_viewport_size({'width':844,'height':390})
  self.open(608)
  self.page.click('#textToggle');self.page.wait_for_selector('#textLines [aria-current]')
  self.assertGreater(self.page.locator('#textPanel').bounding_box()['width'],200)
  self.assertEqual(self.errors,[])
 def test_very_long_word_keeps_text_and_neighboring_lines_with_large_font(self):
  word='Ха-'*40+'ха!'
  self.cue_rows=[[0,'Строка перед'],[1,word],[50,'Строка после']]
  self.page.set_viewport_size({'width':320,'height':640})
  self.open(712)
  self.page.add_style_tag(content='#textLines p{font-size:36px!important;line-height:1.38!important}')
  self.page.evaluate("()=>{const a=document.querySelector('#audio');for(const [k,v] of Object.entries({duration:60,currentTime:5,paused:true,ended:false,seeking:false}))Object.defineProperty(a,k,{value:v,writable:true,configurable:true});a.dispatchEvent(new Event('loadedmetadata'))}")
  self.page.click('#textToggle');self.page.wait_for_selector('#textLines [aria-current]')
  self.page.evaluate("()=>{const s=document.querySelector('#seek');s.value=5;s.dispatchEvent(new Event('input'))}")
  self.page.wait_for_function("word=>document.querySelector('#textLines [aria-current]')?.textContent===word",arg=word)
  line=self.page.locator('#textLines [aria-current]');panel=self.page.locator('#textPanel').bounding_box()
  self.assertLessEqual(line.bounding_box()['height'],panel['height']/3+1)
  self.assertLess(line.evaluate('(p)=>parseFloat(getComputedStyle(p).fontSize)'),36)
  self.assertEqual(' '.join(self.page.locator('#textLines p').all_text_contents()).split(),' '.join(x[1] for x in self.cue_rows).split())
  self.assertEqual(self.errors,[])
 def test_sparse_chapters_keep_paths_prompter_and_stable_progress(self):
  last=json.loads((ROOT/'additional-chapters.json').read_text())[-1]
  gap=last['number']+1
  self.tracks=[{'id':'gap','book':'king','num':gap,'title':'Existing upload','duration':600,'size':4}]
  self.open(632)
  self.assertIn('/632.mp3',self.page.locator('#audio').get_attribute('src'))
  self.page.click('#textToggle');self.page.wait_for_selector('#textLines [aria-current]')
  self.assertIn('/cues/632.json',self.requests)
  self.page.evaluate("window.dispatchEvent(new PageTransitionEvent('pagehide'))")
  self.page.wait_for_function("JSON.parse(localStorage.getItem('shelf:fixture')).state.i===632-344")
  self.page.locator('#jumpchapter').select_option(label=f'{gap} · Existing upload')
  self.assertIn('/track/gap',self.page.locator('#audio').get_attribute('src'))
  self.page.locator('#jumpchapter').select_option(label=f'{last["number"]} · '+last['title'])
  self.assertIn(f'/{last["number"]}.mp3',self.page.locator('#audio').get_attribute('src'))
  self.assertEqual(self.errors,[])
 def test_owner_upload_uses_last_number_and_allows_gaps_without_overwriting_static(self):
  import subprocess
  last=json.loads((ROOT/'additional-chapters.json').read_text())[-1]['number']
  self.owner=True;self.open(632);uploads=[]
  audio=subprocess.check_output(['ffmpeg','-v','error','-f','lavfi','-i','sine=frequency=440:duration=0.1','-f','mp3','pipe:1'])
  def block_upload(route):
   uploads.append(route.request.url);route.fulfill(status=503,body='{}')
  self.page.route('**/upload?**',block_upload)
  def select(name):self.page.locator('#files').set_input_files({'name':name,'mimeType':'audio/mpeg','buffer':audio})
  select('700.mp3');self.page.wait_for_function("document.querySelector('#result').textContent.includes('занят')")
  self.assertEqual(uploads,[])
  select('sample.mp3');self.page.wait_for_function("document.querySelector('#result').textContent.includes('не загружена')")
  self.assertIn(f'num={last+1}',uploads[-1])
  gap=last+101
  select(f'{gap}.mp3');self.page.wait_for_function("n=>document.querySelector('#result').textContent.includes(n+' не загружена')",arg=gap)
  self.assertIn(f'num={gap}',uploads[-1]);self.assertEqual(self.errors,[])
 def test_throttled_progress_and_immediate_seek_snapshot(self):
  self.open(500)
  result=self.page.evaluate('''()=>{
   const audio=document.querySelector('#audio');for(const [key,value] of Object.entries({paused:false,ended:false,seeking:false,duration:650,currentTime:0}))Object.defineProperty(audio,key,{value,writable:true,configurable:true});
   audio.dispatchEvent(new Event('loadedmetadata'));window.writes=0;
   for(let index=1;index<=40;index++){audio.currentTime=index*.25;audio.dispatchEvent(new Event('timeupdate'))}
   const before=window.writes;const seek=document.querySelector('#seek');seek.value=123;seek.dispatchEvent(new Event('input'));
   return {before,after:window.writes,draft:JSON.parse(localStorage.getItem('shelf:fixture'))}
  }''')
  self.metrics['snapshot_writes_for_40_events']=result['before'];self.metrics['writes_after_seek']=result['after']
  self.assertEqual(result['before'],0)
  self.assertGreater(result['after'],0)
  self.assertEqual(result['draft']['state'][str(500-344)],123)
 def test_prompter_is_bounded_and_reuses_parsed_rows(self):
  self.open(500);self.page.click('#textToggle')
  self.page.wait_for_selector('#textLines [aria-current]')
  self.assertLessEqual(self.page.locator('#textLines p').count(),11)
  self.metrics['text_rows']=self.page.locator('#textLines p').count()
  before=self.requests.count('/cues/500.json')
  self.page.click('#textToggle');self.page.click('#textToggle')
  self.page.wait_for_selector('#textLines [aria-current]')
  self.assertEqual(self.requests.count('/cues/500.json'),before)
  self.page.evaluate("const seek=document.querySelector('#seek');seek.value=120;seek.dispatchEvent(new Event('input'))")
  self.assertEqual(self.page.locator('#textLines [aria-current]').text_content(),'Строка 240')
  self.assertEqual(self.errors,[])

 def test_real_608_long_cues_fit_phone_and_resize_without_losing_position(self):
  rows=json.loads((ROOT/'public/cues/608.json').read_text())
  longest=max(range(len(rows)),key=lambda i:len(rows[i][1]))
  self.page.emulate_media(reduced_motion='reduce')
  self.page.set_viewport_size({'width':320,'height':740})
  self.page.route('**/cues/608.json',lambda route:route.fulfill(status=200,content_type='application/json',body=json.dumps(rows)))
  self.open(608);self.page.click('#textToggle');self.page.wait_for_selector('#textLines [aria-current]')
  duration=next(row['duration'] for row in json.loads((ROOT/'static-catalog.json').read_text()) if row['number']==608)
  self.page.evaluate("""duration=>{const a=document.querySelector('#audio');for(const [key,value] of Object.entries({duration,currentTime:0,paused:true}))Object.defineProperty(a,key,{value,writable:true,configurable:true});a.dispatchEvent(new Event('loadedmetadata'))}""",duration)
  def geometry():
   return self.page.evaluate("""()=>{const p=document.querySelector('#textPanel').getBoundingClientRect(),line=document.querySelector('#textLines [aria-current]'),r=line.getBoundingClientRect();const visible=n=>{if(!n)return 0;const b=n.getBoundingClientRect();return Math.max(0,Math.min(p.bottom,b.bottom)-Math.max(p.top,b.top))};return {height:r.height,panel:p.height,top:r.top-p.top,bottom:p.bottom-r.bottom,before:visible(line.previousElementSibling),after:visible(line.nextElementSibling),text:line.textContent}}""")
  for fraction in [.05,.3,.6,.9]:
   t=rows[longest][0]+fraction*(rows[longest+1][0]-rows[longest][0])
   self.page.evaluate("t=>{const s=document.querySelector('#seek');s.value=t;s.dispatchEvent(new Event('input'))}",t)
   self.page.wait_for_timeout(30)
   g=geometry();self.assertLess(g['height'],g['panel']-32);self.assertGreater(g['before'],8);self.assertGreater(g['after'],8)
   self.assertIn(g['text'],rows[longest][1]);self.assertLessEqual(self.page.locator('#textLines p').count(),11)
  position=self.page.evaluate("document.querySelector('#audio').currentTime")
  snapshot=self.page.evaluate("localStorage.getItem('shelf:fixture')")
  before=self.requests.count('/cues/608.json')
  for width in [1024,353,320]:
   self.page.set_viewport_size({'width':width,'height':740});self.page.wait_for_timeout(50)
   self.assertEqual(self.page.evaluate("document.querySelector('#audio').currentTime"),position)
   self.assertEqual(self.page.evaluate("localStorage.getItem('shelf:fixture')"),snapshot)
   g=geometry();self.assertLess(g['height'],g['panel']-32);self.assertGreater(g['before'],8);self.assertGreater(g['after'],8)
  if os.environ.get('AUDIO_608_SCREENSHOT'):self.page.locator('#textPanel').screenshot(path=os.environ['AUDIO_608_SCREENSHOT'])
  self.page.add_style_tag(content='#textLines p{font-size:36px!important;line-height:1.38!important}')
  self.page.evaluate("window.dispatchEvent(new Event('resize'))");self.page.wait_for_timeout(50)
  g=geometry();self.assertLess(g['height'],g['panel']-32);self.assertGreater(g['before'],8);self.assertGreater(g['after'],8)
  self.assertEqual(self.requests.count('/cues/608.json'),before)
  self.assertEqual(self.errors,[])

 def test_legacy_offline_paragraphs_are_split_without_fetching_text_again(self):
  rows=json.loads((ROOT/'public/cues/608.json').read_text())
  self.page.emulate_media(reduced_motion='reduce');self.page.set_viewport_size({'width':320,'height':740})
  self.open(608)
  self.page.evaluate("""async rows=>{const cache=await caches.open('audio-fixture');await cache.put('/608.mp3',new Response('old',{headers:{'x-size':'3','x-audio-version':'legacy'}}));await cache.put('/cues/608.json',Response.json(rows))}""",rows)
  self.page.add_init_script("Object.defineProperty(navigator,'onLine',{get:()=>false})")
  self.page.route('**/cues/608.json',lambda route:route.abort('failed'))
  before=self.requests.count('/cues/608.json')
  self.page.goto('http://localhost:9827/?book=king&offline=1#608')
  self.page.wait_for_function("document.querySelector('#num').textContent==='ГЛАВА 608'")
  self.page.click('#textToggle');self.page.wait_for_selector('#textLines [aria-current]')
  longest=max(rows,key=lambda row:len(row[1]))
  self.page.evaluate("t=>{const s=document.querySelector('#seek');s.value=t;s.dispatchEvent(new Event('input'))}",longest[0]+.01)
  self.assertIn(self.page.locator('#textLines [aria-current]').text_content(),longest[1])
  self.assertLess(self.page.locator('#textLines [aria-current]').evaluate('p=>p.offsetHeight'),self.page.locator('#textPanel').evaluate('p=>p.clientHeight')-32)
  self.assertEqual(self.requests.count('/cues/608.json'),before)
  self.assertEqual(self.errors,[])

 def test_sparse_custom_chapters_use_correct_pages(self):
  self.tracks=[{'id':str(n),'book':'custom','num':n,'title':str(n),'duration':5,'size':4} for n in (49,50,99,100)]
  self.open(49,'custom')
  self.assertEqual(self.page.locator('#list .row').count(),1)
  self.page.click('#next')
  self.assertEqual(self.page.locator('#list .row b').all_text_contents(),['50','99'])
  self.page.select_option('#jumpchapter','3')
  self.assertEqual(self.page.locator('#list .row b').all_text_contents(),['100'])
  self.assertEqual(self.errors,[])
 def test_initial_requests_start_together_without_duplicate_profile_fetch(self):
  self.open(500)
  starts=self.page.evaluate("performance.getEntriesByType('resource').filter(e=>['/catalog','/me','/audio-variants'].includes(new URL(e.name).pathname)).map(e=>e.startTime)")
  self.assertEqual(len(starts),3)
  self.assertLess(max(starts)-min(starts),100)
  self.assertEqual(self.requests.count('/me'),1)
  self.metrics['initial_request_start_spread_ms']=max(starts)-min(starts)
 def test_zip_worker_creates_valid_archive(self):
  import zipfile
  size=json.loads((ROOT/'release-assets.json').read_text())['500.mp3']['size']
  self.page.add_init_script('window.showSaveFilePicker=undefined')
  self.open(500)
  self.page.route('**/500.mp3*',lambda route:route.fulfill(status=200,content_type='audio/mpeg',body=b'a'*size))
  self.page.click('#archive')
  self.page.select_option('#zipFrom',str(500-344));self.page.select_option('#zipTo',str(500-344))
  from threading import Event,Thread
  self.page.evaluate('window.zipHeapBefore=performance.memory.usedJSHeapSize;window.zipHeapPeak=window.zipHeapBefore;window.zipTickCount=0;window.zipLastTick=performance.now();window.zipMaxGap=0;window.zipTimer=setInterval(()=>{window.zipHeapPeak=Math.max(window.zipHeapPeak,performance.memory.usedJSHeapSize);window.zipTickCount++;const now=performance.now();window.zipMaxGap=Math.max(window.zipMaxGap,now-window.zipLastTick);window.zipLastTick=now},10)')
  stop=Event();memory=[child_memory_kib()]
  def sample():
   while not stop.wait(.02):memory.append(child_memory_kib())
  thread=Thread(target=sample,daemon=True);thread.start()
  try:
   with self.page.expect_download() as info:self.page.click('#zipSave')
  finally:stop.set();thread.join()
  self.metrics.update(self.page.evaluate('clearInterval(window.zipTimer);({zip_renderer_js_heap_before_bytes:window.zipHeapBefore,zip_renderer_js_heap_peak_bytes:window.zipHeapPeak,zip_event_loop_ticks:window.zipTickCount,zip_max_tick_gap_ms:window.zipMaxGap})'))
  self.metrics['zip_fixture_bytes']=size
  self.metrics['zip_browser_driver_pss_before_kib']=memory[0] or None
  self.metrics['zip_browser_driver_pss_peak_kib']=max(memory) or None

  with zipfile.ZipFile(info.value.path()) as archive:
   self.assertEqual(archive.testzip(),None)
   self.assertEqual(archive.getinfo('500.mp3').file_size,size)
  self.assertEqual(self.errors,[])

 def test_reduced_motion_and_hidden_text(self):
  self.open(500);self.page.emulate_media(reduced_motion='reduce');self.page.click('#textToggle')
  self.page.wait_for_selector('#textLines [aria-current]')
  self.assertEqual(self.page.locator('#textLines p').first.evaluate('node=>getComputedStyle(node).transitionDuration'),'0s')
  elapsed=self.page.evaluate("""()=>{const audio=document.querySelector('#audio');Object.defineProperty(audio,'currentTime',{value:0,writable:true,configurable:true});const start=performance.now();for(let index=0;index<1000;index++){audio.currentTime=(index%500)*.5;audio.dispatchEvent(new Event('seeked'))}return performance.now()-start}""")
  self.metrics['1000_highlights_ms']=elapsed
  self.page.click('#textToggle')
  self.assertEqual(self.page.locator('#textLines p').count(),0)

 def test_sync_conflict_keeps_local_position_when_reader_accepts(self):
  self.sync_conflict_once=True
  self.page.on('dialog',lambda dialog:dialog.accept())
  self.open(500)
  self.page.evaluate("""()=>{const audio=document.querySelector('#audio');for(const [key,value] of Object.entries({paused:false,ended:false,seeking:false,duration:650,currentTime:0}))Object.defineProperty(audio,key,{value,writable:true,configurable:true});audio.dispatchEvent(new Event('loadedmetadata'));const seek=document.querySelector('#seek');seek.value=123;seek.dispatchEvent(new Event('input'));audio.dispatchEvent(new Event('pause'))}""")
  self.page.wait_for_function("JSON.parse(localStorage.getItem('shelf:fixture')).rev===8")
  draft=self.page.evaluate("JSON.parse(localStorage.getItem('shelf:fixture'))")
  self.assertEqual(draft['state'][str(500-344)],123)
  self.assertFalse(draft['pending'])
  self.assertEqual(self.sync_requests[-1]['rev'],7)
 def test_metadata_failure_reopens_from_cached_profile_and_catalogue(self):
  self.open(500)
  self.page.evaluate("""async()=>{const store=await caches.open('shelf-shell-v1');for(const path of ['/catalog','/me?book=king','/audio-variants']){const response=await fetch(path);await store.put(path,response)}}""")
  for pattern in ('**/catalog','**/me?*','**/audio-variants'):
   self.page.route(pattern,lambda route:route.abort('failed'))
  self.page.reload()
  self.page.wait_for_function("document.querySelector('#num').textContent.includes('500')")
  self.assertLessEqual(self.page.locator('#list .row').count(),50)
  self.assertEqual(self.errors,[])

 def test_zip_disk_error_aborts_stream_and_restores_controls(self):
  size=json.loads((ROOT/'release-assets.json').read_text())['500.mp3']['size']
  self.open(500)
  self.page.route('**/500.mp3*',lambda route:route.fulfill(status=200,content_type='audio/mpeg',body=b'a'*size))
  self.page.evaluate("window.streamAborted=false;window.showSaveFilePicker=async()=>({createWritable:async()=>({write:async()=>{throw new DOMException('Full','QuotaExceededError')},abort:async()=>{window.streamAborted=true}})})")
  self.page.click('#archive')
  self.page.select_option('#zipFrom',str(500-344));self.page.select_option('#zipTo',str(500-344))
  self.page.click('#zipSave')
  self.page.wait_for_function('window.streamAborted')
  self.assertFalse(self.page.locator('#zipFrom').is_disabled())
  self.assertIn('место',self.page.locator('#zipInfo').text_content())
  self.assertEqual(self.errors,[])

 def test_remaining_film_voice_reopens_after_old_copy_is_completed(self):
  self.open(500)
  self.page.evaluate("""async()=>{const cache=await caches.open('audio-fixture');await cache.put('/film/500.mp3',new Response('film',{headers:{'x-size':'4','x-audio-version':'asset:film'}}));await cache.put('/cues/500.json',Response.json([[0,'Сохранённый текст']]));localStorage.setItem('audio-voice:king','old')}""")
  self.page.add_init_script("Object.defineProperty(navigator,'onLine',{get:()=>false})")
  self.page.goto('http://localhost:9827/?book=king&offline=1#500')
  self.page.wait_for_function("document.querySelector('#num').textContent.includes('500')")
  self.assertEqual(self.page.locator('#voiceVariant').input_value(),'film')
  self.assertIn('/film/500.mp3?local=fixture',self.page.locator('#audio').get_attribute('src'))
  self.assertEqual(self.page.locator('#list .row').count(),1)
  self.assertIn('offline=1',self.page.url)
  self.page.click('#textToggle');self.page.wait_for_selector('#textLines [aria-current]')
  self.assertEqual(self.page.locator('#textLines [aria-current]').text_content(),'Сохранённый текст')
  self.page.reload();self.page.wait_for_function("document.querySelector('#num').textContent.includes('500')")
  self.assertEqual(self.page.locator('#voiceVariant').input_value(),'film')
  self.assertEqual(self.errors,[])
 def test_offline_launch_without_explicit_flag_selects_saved_voice(self):
  self.open(500)
  self.page.evaluate("""async()=>{const cache=await caches.open('audio-fixture');await cache.put('/film/500.mp3',new Response('film',{headers:{'x-size':'4','x-audio-version':'asset:film'}}));localStorage.setItem('audio-voice:king','old')}""")
  self.page.add_init_script("Object.defineProperty(navigator,'onLine',{get:()=>false})")
  self.page.goto('http://localhost:9827/?book=king&restart=1#500')
  self.page.wait_for_function("document.querySelector('#num').textContent.includes('500')")
  self.assertIn('/film/500.mp3?local=fixture',self.page.locator('#audio').get_attribute('src'))
  self.assertEqual(self.page.locator('#list .row').count(),1)
  self.assertEqual(self.errors,[])

 def test_prompter_keeps_context_at_chapter_572_screenshot_position(self):
  rows=json.loads((ROOT/'public/cues/572.json').read_text())
  self.page.set_viewport_size({'width':353,'height':809})
  self.page.route('**/cues/572.json',lambda route:route.fulfill(status=200,content_type='application/json',body=json.dumps(rows)))
  self.open(572);self.page.click('#textToggle');self.page.wait_for_selector('#textLines [aria-current]')
  def seek(seconds):
   self.page.evaluate("seconds=>{const seek=document.querySelector('#seek');seek.value=seconds;seek.dispatchEvent(new Event('input'))}",seconds)
   self.page.wait_for_function("""()=>{const panel=document.querySelector('#textPanel').getBoundingClientRect(),line=document.querySelector('#textLines [aria-current]').getBoundingClientRect();return Math.abs((line.top+line.bottom-panel.top-panel.bottom)/2)<2}""")
  seek(rows[18][0]+.01)
  for index in range(19,31):
   seek(54 if index==23 else rows[index][0]+.01)
   current=self.page.locator('#textLines [aria-current]')
   self.assertIn(current.text_content(),rows[index][1])
   display_index=int(current.get_attribute('data-index'))
   visible=self.page.evaluate("""()=>{const panel=document.querySelector('#textPanel').getBoundingClientRect(),line=document.querySelector('#textLines [aria-current]');const height=node=>{if(!node)return 0;const r=node.getBoundingClientRect();return Math.max(0,Math.min(panel.bottom,r.bottom)-Math.max(panel.top,r.top))};return {before:height(line.previousElementSibling),after:height(line.nextElementSibling)}}""")
   self.assertGreater(visible['before'],8)
   self.assertGreater(visible['after'],8)
   self.assertEqual(self.page.locator('#textLines p').count(),11)
   self.assertEqual(int(self.page.locator('#textLines p').first.get_attribute('data-index')),display_index-5)
  seek(54)
  self.assertIn('ответ на вопрос',self.page.locator('#textLines [aria-current]').text_content())
  if os.environ.get('AUDIO_SCREENSHOT'):
   self.page.locator('#textPanel').screenshot(path=os.environ['AUDIO_SCREENSHOT'])
  self.page.set_viewport_size({'width':1365,'height':900});seek(54)
  self.page.evaluate('()=>new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)))')
  current=self.page.locator('#textLines [aria-current]').text_content()
  following=self.page.locator('#textLines [aria-current] + p').text_content()
  self.assertIn(current+' '+following,rows[23][1]+' '+rows[24][1])
  seek(0)
  self.assertEqual(self.page.locator('#textLines p').first.get_attribute('data-index'),'0')
  duration=next(row['duration'] for row in json.loads((ROOT/'static-catalog.json').read_text()) if row['number']==572)
  seek(duration-.01)
  self.assertEqual(self.page.locator('#textLines p').last.get_attribute('aria-current'),'true')
  self.assertIn(self.page.locator('#textLines p').last.text_content(),rows[-1][1])
  self.assertEqual(self.errors,[])

if __name__=='__main__':unittest.main()
