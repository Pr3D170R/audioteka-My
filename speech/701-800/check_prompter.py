"""Check new chapter cues in the current site's responsive player, without deployment.

Uses local HTTP fixtures, never Cloudflare, the live database or reader sessions.
Requires Playwright and Chromium. Run from repository root with chapter numbers.
"""
import argparse,json,re,shutil
from pathlib import Path
from playwright.sync_api import sync_playwright
ROOT=Path(__file__).resolve().parents[2];BATCH=Path(__file__).resolve().parent

def preview_html(chapters):
 entries=[]
 for n in chapters:
  folder=BATCH/str(n);report=json.loads((folder/'report.json').read_text());source=(folder/'source.txt').read_text().splitlines()[0]
  entries.append({'number':n,'title':re.sub(r'^Глава\s+\d+\.\s*','',source),'duration':report['duration'],'path':f'/{n}.mp3','size':1,'version':'sha256:'+report['audio_sha256'],'cues':f'/cues/{n}.json','cueVersion':report['prepared_sha256']})
 html=(ROOT/'public/index.html').read_text()
 html,count=re.subn(r'^const staticCatalogue=.*$',lambda _: 'const staticCatalogue='+json.dumps(entries,ensure_ascii=False),html,flags=re.M)
 assert count==1
 html=html.replace('cues=splitCaptionCues(sourceCues,duration,layout)','cues=splitCaptionCues(sourceCues,duration,layout);window.__checkedCues={cues,sourceCues}')
 return html,entries

def main():
 p=argparse.ArgumentParser(description=__doc__);p.add_argument('chapters',type=int,nargs='+');a=p.parse_args();html,entries=preview_html(a.chapters);durations={x['number']:x['duration'] for x in entries}
 with sync_playwright() as pw:
  browser=pw.chromium.launch(executable_path=shutil.which('chromium'),args=['--no-sandbox','--disable-dev-shm-usage']);context=browser.new_context(service_workers='block',reduced_motion='reduce');page=context.new_page();errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
  def route(handler):
   path=handler.request.url.split('localhost:9827',1)[-1].split('?',1)[0]
   if path=='/':handler.fulfill(status=200,content_type='text/html',body=html);return
   if path=='/catalog':data={'books':[{'id':'king','title':'Аватар Короля · проба'}],'tracks':[],'history':{}}
   elif path=='/me':data={'id':'local-layout-check','owner':False,'progress':{},'revision':0,'globalLimit':50}
   elif path=='/audio-variants':data={}
   elif path=='/sync':data={'rev':json.loads(handler.request.post_data)['rev']+1}
   elif re.fullmatch(r'/cues/\d+.json',path):data=json.loads((BATCH/path.split('/')[-1][:-5]/'cues.json').read_text())
   else:handler.fulfill(status=404,body='');return
   handler.fulfill(status=200,content_type='application/json',body=json.dumps(data,ensure_ascii=False))
  context.route('http://localhost:9827/**',route)
  cases=0
  for n in a.chapters:
   # Changing only the fragment is a same-document navigation; it does not
   # rerun the player's startup code. Load a fresh document for each fixture.
   page.goto('about:blank')
   page.goto(f'http://localhost:9827/?book=king#{n}');page.wait_for_function("n=>document.querySelector('#num').textContent==='ГЛАВА '+n",arg=n)
   page.evaluate("duration=>{const a=document.querySelector('#audio');for(const [k,v] of Object.entries({duration,currentTime:0,paused:true,ended:false,seeking:false}))Object.defineProperty(a,k,{value:v,writable:true,configurable:true});a.dispatchEvent(new Event('loadedmetadata'))}",durations[n])
   page.click('#textToggle');page.wait_for_selector('#textLines [aria-current]')
   for width,height,font in [(320,568,16),(390,844,16),(1280,720,16),(320,568,30),(844,390,24)]:
    previous=page.locator('#audio').evaluate('(a)=>a.currentTime');page.set_viewport_size({'width':width,'height':height});page.add_style_tag(content=f'#textLines p{{font-size:{font}px!important;line-height:1.38!important}}');page.evaluate("window.dispatchEvent(new Event('resize'))");page.wait_for_timeout(150)
    assert page.locator('#audio').evaluate('(a)=>a.currentTime')==previous,'Resize changed audio position'
    data=page.evaluate('window.__checkedCues');assert ' '.join(x[1] for x in data['cues']).split()==' '.join(x[1] for x in data['sourceCues']).split(),'Text lost during layout'
    for seconds in [0,durations[n]*.3,durations[n]*.65,durations[n]*.95]:
     page.evaluate("seconds=>{const s=document.querySelector('#seek');s.value=seconds;s.dispatchEvent(new Event('input'))}",seconds);page.wait_for_timeout(80)
     panel=page.locator('#textPanel').bounding_box();line=page.locator('#textLines [aria-current]').bounding_box();assert line and panel
     assert panel['width']>=120,(n,width,font,'player column collapsed',panel)
     assert line['height']<=panel['height']*.52+3,(n,width,font,'line too tall',line,panel)
     assert line['y']>=panel['y']-2 and line['y']+line['height']<=panel['y']+panel['height']+2,(n,width,font,'active text clipped')
     assert page.locator('#textLines p').count()<=11
     cases+=1
   print(n,'responsive cues passed',flush=True)
  assert not errors,errors;browser.close();print('PASS',cases,'phone/desktop/large-font/rotation cases; complete words and audio position preserved')
if __name__=='__main__':main()
