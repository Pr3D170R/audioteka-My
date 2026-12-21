from pathlib import Path
import re
read=lambda n:Path(n).read_text()
s=read('before-library.html')
s=s[:s.index('<section id="library"')]+read('library.html').replace('<div id="cards"></div>','''<div id="cards"></div><form id="general"><label>Глав по умолчанию <input id="defaultLimit" required type="number" min="1" max="100"></label><button>Сохранить</button></form>''')+s[s.index('<button id="backToLibrary"'):]
s=s.replace('</style>',read('style.css')+'</style>').replace('</select>344–400','</select>').replace('<p id="visibleChapters"','''<button id="inherit">Вернуть общий лимит</button> <button id="batch">↓ Следующие 3 офлайн</button><div id="feedback" role="status">↓ у главы сохраняет её для прослушивания без сети</div><p id="visibleChapters"''')
s=s.replace(",file=j=>j?j+344+'.mp3':'Avatar-344.mp3',fmt=",",fmt=")
s=s[:s.index('function updateChapterList')]+read('controls.js')+s[s.index('function paint'):]
s=s.replace('344+i','numbers[i]').replace('344+j','numbers[j]').replace('344+next.i','numbers[next.i]').replace('+name+','+escapeText(name)+').replace("j===0?'Прежняя","book==='king'&&j===0?'Прежняя")
import json
extra=json.loads(read('extra.json'))
release_path=Path('release-assets.json')
release_assets=json.loads(release_path.read_text()) if release_path.exists() else {}
def audio_size(number):
 name=('Avatar-344' if number==344 else str(number))+'.mp3'
 local=Path('public')/name
 if name in release_assets:return release_assets[name]['size']
 if local.is_file():
  return local.stat().st_size
 return release_assets[name]['size']
sizes=[audio_size(n) for n in range(344,401+len(extra))]
def audio_version(number):
 name=('Avatar-344' if number==344 else str(number))+'.mp3'
 asset=release_assets.get(name,{})
 if asset.get('sha256'):
  return 'sha256:'+asset['sha256']
 local=Path('public')/name
 if local.is_file():
  import hashlib
  return 'sha256:'+hashlib.sha256(local.read_bytes()).hexdigest()
 if asset.get('parts'):
  return 'parts:'+'.'.join(str(part.get('sha256') or part['id']) for part in asset['parts'])
 return 'asset:'+str(asset['id']) if asset.get('id') is not None else ''
versions=[audio_version(n) for n in range(344,401+len(extra))]
from catalogue import build_catalogue
static_catalogue=build_catalogue(extra,release_assets)

s=s.replace("const resp=await fetch('/me',",read('library.js').replace('STATIC_AUDIO',json.dumps(extra,ensure_ascii=False).replace('<',r'\u003c'))+f"const sizes=(book==='king'?{sizes}:[]).concat(chapters.map(t=>t.size))\nconst resp=await fetch(endpoint('/me'),")
s=s.replace('const sizes=',read('audio-version.js').replace('export ', '')+'\nconst originalVersions=(book==="king"?'+json.dumps(versions)+':[]).concat(chapters.map(track=>"track:"+track.id))\nconst versionFor=j=>usesFilm(j)?filmVariants[numbers[j]].version||"":originalVersions[j]||""\nconst sizes=',1)
s=s.replace('const me=await resp.json()','const me=await resp.json()\n'+read('cards.js'))
s=s.replace("post('/sync',{rev,state:data})","post(endpoint('/sync'),{reader:me.id,rev,state:convert(data,true)})").replace("const localKey='shelf:'+me.id","const localKey='shelf:'+me.id+(book==='king'?'':':'+book)")
s=s.replace('draft?.pending&&draft.rev===rev','draft&&(draft.rev>rev||draft.pending&&(draft.rev===rev||!navigator.onLine||confirm("На другом устройстве есть изменения. Использовать позицию с этого устройства? Отмена загрузит серверную версию.")))').replace('data=draft.state;pending=true','data=draft.stable?convert(draft.state,false):draft.state;pending=draft.pending;rev=Math.max(rev,draft.rev)').replace('{state:data,rev,pending}','{state:convert(data,true),stable:true,rev,pending}')
s=re.sub(r'  if\(r.status===409\).*',"""  if(r.status===409){
   blocked=true;a.pause()
   const fresh=await (await fetch(endpoint('/me'))).json()
   if(confirm('Прогресс изменился на другом устройстве. Заменить его отметками с этого устройства? Отмена откроет серверную версию.')){
    rev=fresh.revision;blocked=false;setTimeout(flush,0)
   }else{active=false;pending=false;localStorage.removeItem(localKey);location.reload()}
   return
  }""",s)
s=s.replace("setInterval(flush,15000)","window.addEventListener('online',flush);if(!navigator.onLine)status('Без сети · сохранение на устройстве');setInterval(flush,15000)").replace("localStorage.removeItem(localKey);location.replace('/')","for(const key of Object.keys(localStorage))if(key.startsWith('shelf:'+me.id))localStorage.removeItem(key);if(window.caches)await Promise.all([caches.delete(cacheName),caches.delete('shelf-shell-v1')]);location.replace('/')")
s=s.replace(' people()\n}'," people().catch(()=>{$('access').hidden=true})\n}")
s=s.replace('let i=data.i??1',"""const chosen=numbers.indexOf(Number(location.hash.slice(1)))
const openPage=query.has('book')||chosen>=0
$('transfer').hidden=!openPage
$('library').hidden=openPage&&names.length>0
$('backToLibrary').hidden=$('library').hidden===false
document.querySelector('main').hidden=!$('library').hidden
$('defaultLimit').value=data.chapterLimit??me.globalLimit??50
$('general').hidden=offline||book!=='king'
$('general').onsubmit=e=>{e.preventDefault();data.chapterLimit=$('defaultLimit').valueAsNumber;save();flush()}
if(!$('library').hidden){
 active=true
 window.addEventListener("pagehide",flush)
 document.title='Аудиотека'
 if(!names.length)$('result').textContent='В этой книге пока нет глав.'
 if(data.i!=null&&names[data.i]&&!offline){
 const link=document.querySelector('#cards .cover[href*="book='+book+'"]')
 if(link){const mark=document.createElement('small');mark.textContent='Глава '+numbers[data.i]+(data[data.i]>0?' · '+fmt(data[data.i]):data[data.i]===-1?' · Прослушано':'');link.append(mark)}
 }
 if(pending)flush()
 return
}
let i=data.i??Math.max(0,names.length-(data.bookLimit??data.chapterLimit??me.globalLimit??50))""")
s=s.replace(" $('r'+j).firstChild.onclick", """ const dl=document.createElement('button');dl.className='dl';dl.id='dl'+j;dl.onclick=()=>download([j]);$('r'+j).lastChild.replaceWith(dl)
 $('r'+j).firstChild.onclick""")
s=s.replace("+' — Аватар Короля'","+' — '+current.title").replace("artist:'Аватар Короля'","artist:current.title").replace("a.src=file(i)+'?player=2'","a.src=audioPlayerSource(file(i),me.id,playSaved(i),versionFor(i),sizes[i])").replace("disabled=!i;","disabled=step(-1)<0;").replace("disabled=i===names.length-1","disabled=step(1)>=names.length").replace('load(i+1,','load(step(1),').replace('load(i-1,','load(step(-1),')
s=s[:s.index('const chosen=Number')]+"""if(offline&&book==='king'){
 const requested=names[chosen]?chosen:i
 if(!local(requested)){
  const previous=preferredVoice,currentAvailable=names.some((_,j)=>local(j))
  preferredVoice=previous==='film'?'old':'film'
  if(local(requested)||!currentAvailable&&names.some((_,j)=>local(j))){
   try{localStorage.setItem('audio-voice:'+book,preferredVoice)}catch{}
  }else preferredVoice=previous
 }
}
if(offline&&!local(i))i=names.findIndex((_,j)=>local(j))
if(i<0){location.replace('/?offline=1');return}
load(names[chosen]&&(!offline||local(chosen))?chosen:i,false)
if(names[chosen])history.replaceState(null,'','/?book='+book+(offline?'&offline=1':''))
"""+s[s.index('function getBackup'):]
s=s.replace("format:'king-player-1',state","format:book+'-player-1',state:convert(state,true)").replace('const {format,state}=JSON.parse(await f.text())','const {format,state:stored}=JSON.parse(await f.text());const state=convert(stored,false)').replace("format!=='king-player-1'","format!==book+'-player-1'")
s=s.replace("if(me.owner){\n $('access')","if(me.owner&&navigator.onLine&&!openInPlayer()){\n $('access')").replace('if(me.owner&&navigator.onLine&&!openInPlayer())',"if(me.owner&&navigator.onLine&&!query.has('book')&&!location.hash&&!offline)")
s=s.replace("const catalog=await (await fetch('/catalog')).json()", """const catalogResponse=await fetch('/catalog')
if(catalogResponse.status===401){location.reload();return}
const catalog=await catalogResponse.json()""")
s=s.replace("if(!resp.ok)throw Error()", """if(!resp.ok){if(!navigator.onLine){location.replace('/?offline=1');return}throw Error()}""")
s=s.replace("if(!navigator.onLine){location.replace('/?offline=1');return}", "if(!navigator.onLine&&book!=='king'){location.replace('/?offline=1');return}")
s=s.replace("const fresh=await (await fetch(endpoint('/me'))).json()", """blocked=false
   const fresh=await (await fetch(endpoint('/me'))).json()
   if(fresh.id!==me.id){blocked=true;status('Войди заново');return}
   blocked=true""")
s=s.replace("if(!r.ok)throw Error()","if(r.status===400){status('Сервер отклонил прогресс. Сохраните резервную копию.');return}\n  if(!r.ok)throw Error()")
s=s.replace("if(ready&&!a.ended&&state[i]!==-1)","if(ready&&!a.ended&&state[i]!==-1)").replace("let state={...data}","let state={...data,i}")
s=s.replace("if(!active)return;pending=true;stash()", "if(!active)return;pending=true;stash();status(navigator.onLine?'Сохранение…':'Без сети · сохранено на устройстве')")
s=s.replace("if(!pending||busy||blocked)return","if(!pending||busy||blocked||!navigator.onLine)return")
s=s.replace("if(ready&&!a.paused&&!a.ended&&!a.seeking)","if(ready&&!a.paused&&!a.ended&&!a.seeking)").replace("pending=true;stash();status(navigator.onLine?'Сохранение…':'Без сети · сохранено на устройстве')","pending=true;stash();if(!navigator.onLine)status('Без сети · сохранено на устройстве')")
s=s.replace('id="batch">↓ Следующие 3 офлайн','id="batch">↓ Следующие 3 главы').replace('↓ у главы сохраняет её для прослушивания без сети','Нажми ↓ рядом с главой, чтобы слушать без сети.').replace("+'  /  На устройстве '+(total/1e6).toFixed(1)+' МБ'","+' · '+(total/1e6).toFixed(1)+' МБ офлайн'")
s=s.replace("if(!navigator.onLine)status('Без сети · сохранено на устройстве')","if(!navigator.onLine)status('Без сети · сохранено на устройстве')")
s=s.replace('a.onended=()=>{remember(-1);','a.onended=()=>{remember(-1);removeFinishedDownload(i);').replace('const old=i;manual=false;',"$('play').disabled=false;const old=i;manual=false;")
s=s.replace('Глав в списке','Глав на странице').replace('Глав по умолчанию','Глав на странице по умолчанию')
s=s.replace('i=data.i=j;save()', 'i=data.i=j;followChapter();save()')
s=s.replace('if(j!==i)load(j,false);','if(j!==i)load(j,false);else followChapter();')
s=s.replace('let i=data.i??Math.max(0,names.length-(data.bookLimit??data.chapterLimit??me.globalLimit??50))','let i=data.i??0')
s=re.sub(r'<a download href="391-400.zip">.*?</a></header>',lambda _:read('archive.html'),s)
s=re.sub(r'(<div id="list"></div>).*?</section></main>',r'\1</section></main>',s)
s=s.replace('function paint(t)',read('archive.js')+'\nfunction paint(t)')

s=s.replace('</article>', '''<button type="button" id="textToggle" aria-expanded="false" aria-controls="textPanel" hidden>Текст главы</button>
<div id="textPanel" hidden><div id="textLines"></div><div id="textStatus" role="status"></div></div>
</article>''',1)
s=s.replace('function paint(t){',read('cue-layout.js').replace('export ', '')+'\n'+read('prompter.js')+'\nfunction paint(t){highlightLine(t);')
s=s.replace('row(old);row(i);if(run)', 'refreshText();row(old);row(i);if(run)')

from voice_variants import apply_variant_ui
from player_transform import apply as optimize_player
s=optimize_player(apply_variant_ui(s),static_catalogue)
for path,content in [(Path('static-catalog.json'),json.dumps(static_catalogue,ensure_ascii=False,indent=2)+'\n'),(Path('public/index.html'),s)]:
 temporary=path.with_suffix(path.suffix+'.tmp')
 temporary.write_text(content)
 temporary.replace(path)
