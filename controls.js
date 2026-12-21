// Both current voices share the same timeline. Only these static audio paths
// get cue availability from the versioned catalogue; uploads are independent.
function cuePathForAudio(path){
 const match=/^\/(?:film\/)?(\d+)\.mp3$/.exec(path)
 const number=Number(match?.[1])
 return staticCatalogue.find(entry=>entry.number===number)?.cues||null
}
async function deleteSavedChapter(index){
 const key=keyFor(index),text=cuePathForAudio(key)
 await cache.delete(key)
 saved.delete(key)
 savedVersions.delete(key)
 if(!text)return
 try{
  const requests=await cache.keys()
  const needed=requests.some(request=>cuePathForAudio(new URL(request.url).pathname)===text)
  if(!needed)await cache.delete(text)
 }catch{
  // Retaining an unused text is safer than losing another voice's offline text.
 }
}
const limited=()=>data.bookLimit??data.chapterLimit??me.globalLimit??50
const local=j=>saved.has(keyFor(j))
const outdated=j=>local(j)&&outdatedAudio(saved.get(keyFor(j)),savedVersions.get(keyFor(j)),sizes[j],versionFor(j))
const playSaved=j=>local(j)&&(!outdated(j)||!navigator.onLine)
function showDownloadHelp(){
 const needsUpdate=numbers.some((_,j)=>outdated(j)&&!$('r'+j).hidden)
 if(needsUpdate){
  $('feedback').textContent=navigator.onLine?'↻ Обновить сохранённую озвучку главы':'↻ Для обновления озвучки подключитесь к сети'
 }else if($('feedback').textContent.startsWith('↻'))$('feedback').textContent=''
}
const allowed=j=>!offline||local(j)
const pageStart=j=>Math.floor(numbers[j]/limited())*limited()
let currentPage=pageStart(i)
const pagers=['before','after'].map(position=>{
 const bar=document.createElement('div')
 bar.className='pages'
 bar.innerHTML='<button aria-label="Предыдущая страница">←</button><select aria-label="Диапазон глав"></select><button aria-label="Следующая страница">→</button>'
 $('list')[position](bar)
 const [back,range,next]=bar.children
 function change(index){
  currentPage=Number(range.options[index].value)
  updateChapterList()
  if(position==='after')$('visibleChapters').scrollIntoView({block:'start'})
 }
 back.onclick=()=>change(range.selectedIndex-1)
 next.onclick=()=>change(range.selectedIndex+1)
 range.onchange=()=>change(range.selectedIndex)
 return pages=>{
  bar.hidden=pages.length<2
  range.replaceChildren()
  for(const start of pages)range.add(new Option(start+'–'+(start+limited()-1),start))
  range.value=currentPage
  back.disabled=range.selectedIndex<=0
  next.disabled=range.selectedIndex>=pages.length-1
 }
})
function followChapter(){
 currentPage=pageStart(i)
 updateChapterList()
}

function step(d){
 let j=i+d
 while(offline&&j>=0&&j<names.length&&!allowed(j))j+=d
 return j
}
function updateChapterList(){
 const available=numbers.map((_,j)=>j).filter(allowed)
 const pages=[...new Set(available.map(pageStart))]
 if(!pages.includes(currentPage))currentPage=pages.find(start=>start>currentPage)??pages.at(-1)
 pagers.forEach(render=>render(pages))
 $('chapterLimit').value=limited()
 $('inherit').hidden=offline||!data.bookLimit
 $('jumpchapter').length=1
 let total=0
 names.forEach((name,j)=>{
  $('r'+j).hidden=!allowed(j)||pageStart(j)!==currentPage
  if(allowed(j)){$('jumpchapter').add(new Option(numbers[j]+' · '+name,j))}
  if(local(j))total+=saved.get(keyFor(j))
  const b=$('dl'+j)
  b.textContent=outdated(j)?'↻':local(j)?'✓':'↓'
  b.title=b.ariaLabel=(outdated(j)?'Обновить озвучку':local(j)?'Удалить загрузку':'Сохранить офлайн')+' · '+numbers[j]
 })
 showDownloadHelp()
 $('visibleChapters').textContent=(offline?'Загружено':'Всего глав')+' · '+available.length+'  /  На устройстве '+(total/1e6).toFixed(1)+' МБ'
 $('prev').disabled=step(-1)<0;$('next').disabled=step(1)>=names.length
}
let saving=false
async function download(indices,batch=false){
 if(saving)return
 if(!indices.length){$('feedback').textContent='Нет следующих глав для загрузки.';return}
 saving=true
 try{
  if(!cache||!navigator.serviceWorker?.controller)throw Error('Для загрузки обновите страницу при подключённом интернете.')
  for(const j of indices){
   const key=keyFor(j)
   if(local(j)&&!outdated(j)){
    if(!batch&&confirm('Удалить главу '+numbers[j]+' с устройства? Отметка сохранится.')){
     await deleteSavedChapter(j);updateChapterList()
     if(offline){a.pause();await flush();location.reload()}
    }
    continue
   }
   $('feedback').textContent='Загружаю главу '+numbers[j]+'…'
   const r=await fetch(key+'?version='+encodeURIComponent(versionFor(j)),{cache:'no-store'})
   if(r.status!==200)throw Error('Не удалось получить аудио.')
   const blob=await r.blob()
   const version=versionFor(j)
   const response=await versionedAudioResponse(blob,sizes[j],version)
   await cache.put(key,response)
   savedVersions.set(key,version)
   saved.set(key,blob.size);updateChapterList()
   if(cueUrl(j))await readCues(j,true).catch(()=>{})
  }
  $('feedback').textContent='Готово'
  showDownloadHelp()
 }catch(e){$('feedback').textContent=e.name==='QuotaExceededError'?'Недостаточно места на устройстве.':'Загрузка не завершена. Проверьте подключение и свободное место.'}
 finally{saving=false}
}
$('batch').onclick=()=>download(names.map((_,j)=>j).filter(j=>j>i&&!local(j)&&allowed(j)).slice(0,3) ,true)
$('batch').hidden=offline
$('chapterSettings').hidden=offline
$('chapterSettings').onsubmit=e=>{e.preventDefault();data.bookLimit=$('chapterLimit').valueAsNumber;followChapter();save();flush()}
$('inherit').onclick=()=>{delete data.bookLimit;followChapter();save();flush()}
$('backToLibrary').onclick=async()=>{a.pause();await flush();location.href=offline?'/?offline=1':'/'}
updateChapterList()

async function removeFinishedDownload(index){
 if(!local(index))return
 try{
  await deleteSavedChapter(index)
 }catch{
  $('feedback').textContent='Не удалось удалить офлайн-копию главы '+numbers[index]
  return
 }
 updateChapterList()
 $('feedback').textContent='Глава '+numbers[index]+' прослушана. Офлайн-копия удалена.'
 if(offline && i===index && a.ended){
  ready=false
  a.removeAttribute('src')
  a.load()
  $('play').disabled=true
 }
}
