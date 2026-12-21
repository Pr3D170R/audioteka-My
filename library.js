const query=new URLSearchParams(location.search)
const book=query.get('book')||'king'
const endpoint=path=>path+'?book='+encodeURIComponent(book)
const catalog=await (await fetch('/catalog')).json()
const current=catalog.books.find(item=>item.id===book)
if(!current){if(book==='king')throw Error();location.replace('/');return}
const chapters=catalog.tracks.filter(item=>item.book===book)
const additions=STATIC_AUDIO
if(book==='king'){
 for(const [title,seconds] of additions){
  names.push(title)
  dur.push(seconds)
 }
}
const numbers=names.map((_,j)=>344+j)
if(book!=='king'){names.length=0;dur.length=0;numbers.length=0}
const originalCount=names.length
for(const track of chapters){
 names.push(track.title)
 dur.push(track.duration)
 numbers.push(track.num)
}
function file(j){
 return j<originalCount?(j?j+344+'.mp3':'Avatar-344.mp3'):'/track/'+chapters[j-originalCount].id
}
function escapeText(value){
 const el=document.createElement('span')
 el.textContent=value
 return el.innerHTML
}
const offline=query.has('offline')||!navigator.onLine
const registration='serviceWorker' in navigator?await navigator.serviceWorker.register('/sw.js').catch(()=>null):null
