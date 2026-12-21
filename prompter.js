const textToggle=$('textToggle'),textPanel=$('textPanel'),textLines=$('textLines')
const cueUrl=j=>book==='king'?cuePathForAudio(keyFor(j)):null
const parsedCues=new Map()
let cues=[],sourceCues=[],activeLine=-1,textRequest=0,textController=null,windowStart=-1,textLayoutKey='',textLayoutFrame=0,textLayoutRevision=0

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

function captionLayout(){
 const probe=document.createElement('p')
 probe.style.cssText='position:absolute;visibility:hidden';probe.textContent='М'
 textLines.append(probe)
 const style=getComputedStyle(probe),fontSize=parseFloat(style.fontSize)
 const font=style.fontStyle+' '+style.fontWeight+' '+style.fontSize+' '+style.fontFamily
 const width=Math.max(1,textPanel.clientWidth-parseFloat(style.paddingLeft)-parseFloat(style.paddingRight)-2)
 const lineHeight=parseFloat(style.lineHeight)||fontSize*1.38
 const padding=parseFloat(style.paddingTop)+parseFloat(style.paddingBottom)
 const maxLines=Math.max(1,Math.min(2,Math.floor((textPanel.clientHeight/3-padding)/lineHeight)))
 probe.remove()
 const context=document.createElement('canvas').getContext('2d')
 if(context)context.font=font
 return {key:[width,font,lineHeight,maxLines].join('|'),width,maxLines,
  measure:text=>context?context.measureText(text).width:Array.from(text).length*fontSize*.7}
}
function layoutText(force=false){
 if(textPanel.hidden||!sourceCues.length)return
 const layout=captionLayout()
 if(!force&&layout.key===textLayoutKey){centerLine();return}
 textLayoutKey=layout.key
 const duration=Number(dur[i])||sourceCues.at(-1)[0]
 cues=splitCaptionCues(sourceCues,duration,layout)
 activeLine=-1;windowStart=-1;textLines.replaceChildren()
 const revision=++textLayoutRevision
 textLines.style.transition='none'
 highlightLine(ready?a.currentTime:target)
 requestAnimationFrame(()=>{if(revision===textLayoutRevision)textLines.style.transition=''})
}
function scheduleTextLayout(){
 if(textLayoutFrame)return
 textLayoutFrame=requestAnimationFrame(()=>{textLayoutFrame=0;layoutText()})
}

function centerLine(){
 const line=textLines.querySelector('[data-index="'+activeLine+'"]')
 if(!line||textPanel.hidden)return
 textLines.style.transform='translateY('+((textPanel.clientHeight-line.offsetHeight)/2-line.offsetTop)+'px)'
}
function textWindowStart(){
 return Math.max(0,Math.min(activeLine-5,cues.length-11))
}
function renderTextWindow(){
 const anchor=textLines.querySelector('[data-index="'+activeLine+'"]')
 const oldOffset=anchor?.offsetTop
 const transform=anchor?getComputedStyle(textLines).transform:'none'
 const oldY=transform==='none'?0:new DOMMatrixReadOnly(transform).m42
 const transition=textLines.style.transition
 const existing=new Map(Array.from(textLines.children,line=>[Number(line.dataset.index),line]))
 windowStart=textWindowStart()
 const fragment=document.createDocumentFragment()
 for(let index=windowStart;index<Math.min(cues.length,windowStart+11);index++){
  let line=existing.get(index)
  if(!line){
   line=document.createElement('p')
   line.textContent=cues[index][1];line.dataset.index=index
   line.onclick=()=>move(cues[index][0])
  }
  fragment.append(line)
 }
 textLines.replaceChildren(fragment)
 for(const line of textLines.children)fitCaptionLine(line,textPanel.clientHeight/3)
 const current=textLines.querySelector('[data-index="'+activeLine+'"]')
 // Rebase the moving window without moving its existing text on screen.
 // The following centerLine call then animates only the actual line change.
 textLines.style.transition='none'
 const y=anchor?oldY+oldOffset-current.offsetTop:(textPanel.clientHeight-current.offsetHeight)/2-current.offsetTop
 textLines.style.transform='translateY('+y+'px)'
 void textLines.offsetHeight
 textLines.style.transition=transition
}

function highlightLine(seconds){
 if(textPanel.hidden||!cues.length)return
 let left=0,right=cues.length
 while(left+1<right){const mid=Math.floor((left+right)/2);if(cues[mid][0]<=seconds)left=mid;else right=mid}
 if(left===activeLine)return
 textLines.querySelector('[aria-current]')?.removeAttribute('aria-current')
 activeLine=left
 if(windowStart!==textWindowStart())renderTextWindow()
 textLines.querySelector('[data-index="'+left+'"]')?.setAttribute('aria-current','true')
 centerLine()
}
async function refreshText(){
 const request=++textRequest
 textController?.abort();textController=new AbortController()
 textToggle.hidden=!cueUrl(i)
 textPanel.hidden=textToggle.hidden||textToggle.getAttribute('aria-expanded')!=='true'
 cues=[];sourceCues=[];activeLine=-1;windowStart=-1;textLayoutKey='';textLayoutRevision++;textLines.replaceChildren()
 if(textPanel.hidden)return
 $('textStatus').textContent='Загружаю текст…'
 try{
  const rows=await readCues(i,local(i),textController.signal)
  if(request!==textRequest)return
  sourceCues=rows;$('textStatus').textContent='';layoutText(true)
 }catch(error){
  if(request===textRequest&&error.name!=='AbortError')$('textStatus').textContent='Текст недоступен. Открой суфлёр повторно при подключении к сети.'
 }
}
textToggle.onclick=()=>{
 const open=textPanel.hidden
 textToggle.setAttribute('aria-expanded',String(open));textToggle.textContent=open?'Скрыть текст':'Текст главы';refreshText()
}
new ResizeObserver(scheduleTextLayout).observe(textPanel)
window.addEventListener('resize',scheduleTextLayout)
document.fonts?.addEventListener('loadingdone',scheduleTextLayout)
a.addEventListener('seeked',()=>highlightLine(a.currentTime))
