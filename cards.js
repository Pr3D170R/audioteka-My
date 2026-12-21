const cacheName='audio-'+me.id
const cache=window.caches?await caches.open(cacheName).catch(()=>null):null
const saved=new Map()
const savedVersions=new Map()
if(cache)for(const request of await cache.keys()){
 const response=await cache.match(request)
 const path=new URL(request.url).pathname
 saved.set(path,Number(response.headers.get('x-size')))
 savedVersions.set(path,response.headers.get('x-audio-version')||'')
}
const keyFor=j=>new URL(file(j),location.href).pathname
const linkFor=id=>'/?book='+id+(offline?'&offline=1':'')
$('offlineTab').textContent=offline?'Все книги':'Загруженное'
$('offlineTab').onclick=()=>location.href=offline?'/':'/?offline=1'
document.querySelector('h1').textContent=query.has('book')||location.hash?current.title:'Аудиотека'
for(const item of catalog.books){
 const tracks=catalog.tracks.filter(t=>t.book===item.id&&!(item.id==='king'&&staticCatalogue.some(entry=>entry.number===t.num)))
 const count=tracks.length+(item.id==='king'?staticCatalogue.length:0)
 const downloads=[...saved.keys()].filter(path=>item.id==='king'&&path.endsWith('.mp3')||tracks.some(t=>path==='/track/'+t.id))
 const option=new Option(item.title,item.id)
 $('destination').add(option)
 if(offline&&!downloads.length)continue
 const card=document.createElement('a')
 card.href=linkFor(item.id)
 card.className='cover'
 const title=document.createElement('strong')
 title.textContent=item.title
 const detail=document.createElement('span')
 detail.textContent=[item.author,'Глав · '+count,'На устройстве · '+downloads.length].filter(Boolean).join('   /   ')
 card.append(title,detail)
 const last=catalog.history?.[item.id]
 if(last&&item.id!==book&&!offline){
  const mark=document.createElement('small')
  mark.textContent='Глава '+last.num+(last.time>0?' · '+fmt(last.time):last.time===-1?' · Прослушано':'')
  card.append(mark)
 }
 $('cards').append(card)
}
if(!$('cards').children.length)$('cards').textContent='Здесь появятся главы, сохранённые на этом устройстве.'
if(me.owner&&!offline){
 $('manage').hidden=false; $('createSection').hidden=false
 $('newbook').onsubmit=async e=>{
  e.preventDefault()
  const form=e.target
  const r=await post('/books',{title:form[0].value,author:form[1].value})
  if(!r.ok){$('result').textContent='Проверь название книги и подключение.';return}
  location.href='/?add='+(await r.json()).id
 }
 $('destination').value=book
 if(query.has('add')){$('destination').value=query.get('add');$('manage').open=true}
 let queue=[]
 $('files').onchange=()=>{
  $('queue').replaceChildren()
  queue=Array.from($('files').files).sort((a,b)=>a.name.localeCompare(b.name,'ru',{numeric:true})).map((audio,index)=>{
   const line=document.createElement('div')
   const number=document.createElement('input'),title=document.createElement('input')
   number.type='number';number.min=1;number.max=999999
   number.value=audio.name.replace(/\.mp3$/i,'').match(/\d+/)?.[0]||(Math.max(0,...catalog.tracks.filter(t=>t.book===$('destination').value).map(t=>t.num),$('destination').value==='king'?staticCatalogue.at(-1).number:0)+index+1)
   title.value=audio.name.replace(/\.mp3$/i,'').replace(/^(глава\s*)?\d+[\s. –_-]*/i,'')||'Глава '+number.value
   number.readOnly=true;title.readOnly=true;line.append(number,title);$('queue').append(line)
   return {number,title,audio,line}
  })
  if(queue.length)uploadFiles()
 }
 async function uploadFiles(){
  const dest=$('destination').value
  const seen=new Set(catalog.tracks.filter(t=>t.book===dest).map(t=>t.num))
  $('files').disabled=true; $('destination').disabled=true
  try{
   for(const entry of queue.filter(e=>!e.done)){
    const n=entry.number.valueAsNumber
    if(!Number.isInteger(n)||n<1||n>999999||!entry.title.value.trim()||seen.has(n)||dest==='king'&&staticCatalogue.some(chapter=>chapter.number===n))throw Error('Проверь номер и название главы '+entry.number.value+'. Такой номер может быть занят.')
    if(entry.audio.size>20000000)throw Error('Файл превышает 20 МБ.')
    seen.add(n)
   }
   for(const entry of queue.filter(e=>!e.done)){
    const {audio,number,title}=entry
    $('result').textContent='Загрузка · '+audio.name
    const probe=new Audio(),src=URL.createObjectURL(audio)
    try{
     await new Promise((resolve,reject)=>{probe.onloadedmetadata=resolve;probe.onerror=()=>reject(Error('Не удалось прочитать MP3'));probe.src=src})
     const params=new URLSearchParams({book:dest,num:number.value,title:title.value,duration:Math.ceil(probe.duration)})
     const r=await fetch('/upload?'+params,{method:'POST',headers:{'Content-Type':'audio/mpeg'},body:audio})
     if(!r.ok)throw Error('Глава '+number.value+' не загружена. Проверь номер, размер и доступное место.')
     entry.done=true;entry.line.textContent='✓ '+title.value
    }finally{URL.revokeObjectURL(src)}
   }
   location.href='/?book='+dest
  }catch(error){$('result').textContent=error.message}finally{$('files').disabled=false; $('destination').disabled=false; $('files').value=''}
 }
}
if(registration&&navigator.onLine){
 const warm=()=>Promise.all(['/',endpoint('/me'),'/me?book=king','/catalog'].map(path=>fetch(path))).catch(()=>{})
 if(!navigator.serviceWorker.controller)navigator.serviceWorker.addEventListener('controllerchange',warm,{once:true})
 else if(book!=='king')fetch('/me?book=king').catch(()=>{})
}
const stable=numbers.map(n=>book==='king'?n-344:n)
function convert(obj,encode){
 const result={}
 const map=n=>encode?stable[n]:stable.indexOf(+n)
 for(const [k,v] of Object.entries(obj)){
  if(k==='i'){if(map(v)>=0)result.i=map(v)}
  else if(/^\d+$/.test(k)){if(map(k)>=0)result[map(k)]=v}
  else result[k]=v
 }
 return result
}
me.progress=convert(me.progress,false)
