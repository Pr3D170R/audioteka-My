const textToggle=$('textToggle'),textPanel=$('textPanel'),textLines=$('textLines')
const cueUrl=j=>book==='king'?cuePathForAudio(keyFor(j)):null
const parsedCues=new Map()
let cues=[],activeLine=-1,textRequest=0,textController=null,windowStart=-1

async function readCues(j,store=false,signal){
 const url=cueUrl(j),audioKey=keyFor(j)
 if(!url)return []
 const version=typeof cueVersionFor==='function'?cueVersionFor(j):''
 let cached=cache&&await cache.match(url)
 if(cached&&navigator.onLine&&version&&cached.headers.get('x-cue-version')!==version)cached=null
 const actualVersion=cached&&!navigator.onLine?(cached.headers.get('x-cue-version')||'legacy'):version
 const memoryKey=url+'@'+actualVersion
 let rows=parsedCues.get(memoryKey)
 if(!rows){
  const response=cached||await fetch(url,{signal,cache:'no-store'})
  if(!response.ok)throw Error('Текст недоступен')
  rows=await response.json()
  if(!Array.isArray(rows)||!rows.length||rows.some((row,index)=>!Array.isArray(row)||!Number.isFinite(row[0])||typeof row[1]!=='string'||index>0&&row[0]<rows[index-1][0]))throw Error('Неверные метки текста')
  parsedCues.set(memoryKey,rows)
  while(parsedCues.size>8)parsedCues.delete(parsedCues.keys().next().value)
 }
 if(!cached&&store&&cache&&await cache.match(audioKey)){
  await cache.put(url,Response.json(rows,{headers:{'x-cue-version':version}})).catch(()=>{})
 }
 return rows
}

function centerLine(){
 const line=textLines.querySelector('[data-index="'+activeLine+'"]')
 if(!line||textPanel.hidden)return
 textLines.style.transform='translateY('+((textPanel.clientHeight-line.offsetHeight)/2-line.offsetTop)+'px)'
}
function renderTextWindow(){
 windowStart=Math.max(0,activeLine-5)
 const fragment=document.createDocumentFragment()
 for(let index=windowStart;index<Math.min(cues.length,windowStart+11);index++){
  const line=document.createElement('p')
  line.textContent=cues[index][1];line.dataset.index=index
  line.onclick=()=>move(cues[index][0])
  fragment.append(line)
 }
 textLines.replaceChildren(fragment)
}
function highlightLine(seconds){
 if(textPanel.hidden||!cues.length)return
 let left=0,right=cues.length
 while(left+1<right){const mid=Math.floor((left+right)/2);if(cues[mid][0]<=seconds)left=mid;else right=mid}
 if(left===activeLine)return
 textLines.querySelector('[aria-current]')?.removeAttribute('aria-current')
 activeLine=left
 if(windowStart<0||left<windowStart||left>=windowStart+11)renderTextWindow()
 textLines.querySelector('[data-index="'+left+'"]')?.setAttribute('aria-current','true')
 centerLine()
}
async function refreshText(){
 const request=++textRequest
 textController?.abort();textController=new AbortController()
 textToggle.hidden=!cueUrl(i)
 textPanel.hidden=textToggle.hidden||textToggle.getAttribute('aria-expanded')!=='true'
 cues=[];activeLine=-1;windowStart=-1;textLines.replaceChildren()
 if(textPanel.hidden)return
 $('textStatus').textContent='Загружаю текст…'
 try{
  const rows=await readCues(i,local(i),textController.signal)
  if(request!==textRequest)return
  cues=rows;$('textStatus').textContent='';textLines.style.transition='none'
  highlightLine(ready?a.currentTime:target)
  requestAnimationFrame(()=>{if(request===textRequest)textLines.style.transition=''})
 }catch(error){
  if(request===textRequest&&error.name!=='AbortError')$('textStatus').textContent='Текст недоступен. Открой суфлёр повторно при подключении к сети.'
 }
}
textToggle.onclick=()=>{
 const open=textPanel.hidden
 textToggle.setAttribute('aria-expanded',String(open));textToggle.textContent=open?'Скрыть текст':'Текст главы';refreshText()
}
new ResizeObserver(centerLine).observe(textPanel)
a.addEventListener('seeked',()=>highlightLine(a.currentTime))
