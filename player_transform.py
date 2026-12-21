"""Checked final transformations, shared by builds and fixture tests."""
from pathlib import Path
import json,re


def replace_once(html,old,new):
    if html.count(old)!=1:raise ValueError(f'Нарушен шаблон плеера: {old[:80]} ({html.count(old)})')
    return html.replace(old,new,1)


def apply(html,catalogue=None):
    html=replace_once(html,"const catalogResponse=await fetch('/catalog')",Path('startup.js').read_text()+"\nconst initialCatalog=metadataFetch('/catalog'),initialMe=metadataFetch(endpoint('/me')),initialVariants=metadataFetch('/audio-variants')\nconst catalogResponse=await initialCatalog")
    html=replace_once(html,"let variantsResponse=await fetch('/audio-variants',{cache:'no-store'}).catch(()=>null)","let variantsResponse=await initialVariants")
    html=replace_once(html,"const resp=await fetch(endpoint('/me'),{cache:'no-store'})","const resp=await initialMe")
    html=replace_once(html,'function save(){if(!active)return;pending=true;stash();',Path('progress.js').read_text()+'\nconst persistSnapshot=createSnapshotScheduler(stash)\nfunction save(immediate=true){if(!active)return;pending=true;persistSnapshot(immediate);')
    html=replace_once(html,'function remember(t){if(t>0&&t<1)t=0;data[i]=t;save();row(i)}',"let lastRowIndex=-1,lastRowSecond=-1\nfunction remember(t,immediate=true){if(t>0&&t<1)t=0;data[i]=t;save(immediate);const second=Math.floor(t);if(immediate||lastRowIndex!==i||lastRowSecond!==second){lastRowIndex=i;lastRowSecond=second;row(i)}}")
    html=replace_once(html,'a.ontimeupdate=()=>{if(ready&&!a.paused&&!a.ended&&!a.seeking){paint(a.currentTime);remember(a.currentTime)}}','a.ontimeupdate=()=>{if(ready&&!a.paused&&!a.ended&&!a.seeking){paint(a.currentTime);remember(a.currentTime,false)}}')
    html=replace_once(html,"document.addEventListener('visibilitychange',()=>{if(document.hidden)flush()})","document.addEventListener('visibilitychange',()=>{if(document.hidden){if(a.src&&ready&&!a.ended&&data[i]!==-1)remember(a.currentTime);persistSnapshot(true);flush()}})")
    # Render one page. The full catalogue remains available to navigation and backups.
    start=html.index('names.forEach((name,j)=>{')
    end=html.index('// Both current voices',start)
    block=html[start:end].rstrip()
    if not block.endswith('})'):raise ValueError('Нарушен шаблон строк глав')
    html=html[:start]+block.replace('names.forEach((name,j)=>{','function renderChapterRow(name,j){',1)[:-2]+'}\n'+html[end:]
    html=replace_once(html," el.className=cls;el.textContent=label||(book==='king'&&j===0?'Прежняя озвучка':'')"," if(el){el.className=cls;el.textContent=label||(book==='king'&&j===0?'Прежняя озвучка':'')}")
    html=html.replace("$('r'+j).classList.toggle", "$('r'+j)?.classList.toggle").replace("$('r'+i).classList", "$('r'+i)?.classList").replace("$('r'+j).scrollIntoView", "$('r'+j)?.scrollIntoView")
    html=html.replace("outdated(j)&&!$('r'+j).hidden", "outdated(j)&&!!$('r'+j)")
    html=replace_once(html," let total=0\n names.forEach((name,j)=>{", " $('list').replaceChildren()\n for(const j of available)if(pageStart(j)===currentPage)renderChapterRow(names[j],j)\n let total=0\n names.forEach((name,j)=>{")
    html=replace_once(html,"  $('r'+j).hidden=!allowed(j)||pageStart(j)!==currentPage\n",'')
    html=replace_once(html,"  b.textContent=outdated(j)?'↻':local(j)?'✓':'↓'", "  if(!b)return\n  b.textContent=outdated(j)?'↻':local(j)?'✓':'↓'")
    html=replace_once(html,'const archiveDialog=',Path('zip-crc.js').read_text()+'\nconst archiveDialog=')
    html=replace_once(html,'let variantsResponse=await initialVariants','let variantsResponse=await initialVariants\nif(variantsResponse?.status===401){location.reload();return}')
    if catalogue is None:catalogue=json.loads(Path('static-catalog.json').read_text())
    html=replace_once(html,'(async()=>{','(async()=>{\nconst staticCatalogue='+json.dumps(catalogue,ensure_ascii=False).replace('<',r'\u003c')+'\nconst cueVersionFor=j=>staticCatalogue.find(entry=>entry.number===numbers[j])?.cueVersion||""')
    html,count=re.subn(r'names=\[.*?\],dur=\[.*?\],fmt=',"names=staticCatalogue.slice(0,57).map(entry=>entry.title),dur=staticCatalogue.slice(0,57).map(entry=>entry.duration),fmt=",html,count=1,flags=re.S)
    if count!=1:raise ValueError('Не найден базовый каталог в плеере')
    html,count=re.subn(r'const originalVersions=.*?\n',"const originalVersions=(book==='king'?staticCatalogue.map(entry=>entry.version):[]).concat(chapters.map(track=>'track:'+track.id))\n",html,count=1)
    if count!=1:raise ValueError('Не найдены версии глав')
    html,count=re.subn(r'const originalSizes=.*?\n',"const originalSizes=(book==='king'?staticCatalogue.map(entry=>entry.size):[]).concat(chapters.map(track=>track.size))\n",html,count=1)
    if count!=1:raise ValueError('Не найдены размеры глав')
    html,count=re.subn(r'const additions=.*?\n',"const additions=staticCatalogue.slice(57).map(entry=>[entry.title,entry.duration])\n",html,count=1)
    if count!=1:raise ValueError('Не найдены дополнительные главы')
    html=replace_once(html,"active=true\nwindow.addEventListener('pagehide',flush)","active=true;save()\nwindow.addEventListener('pagehide',flush)")
    start=html.index('if(registration&&navigator.onLine){')
    end=html.index('const stable=',start)
    html=html[:start]+"if(registration&&!navigator.serviceWorker.controller)navigator.serviceWorker.addEventListener('controllerchange',()=>fetch('/').catch(()=>{}),{once:true})\n"+html[end:]
    return html
