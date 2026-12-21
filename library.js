const query=new URLSearchParams(location.search)
const book=query.get('book')||'king'
const endpoint=path=>path+'?book='+encodeURIComponent(book)
const catalog=await (await fetch('/catalog')).json()
const current=catalog.books.find(item=>item.id===book)
if(!current){if(book==='king')throw Error();location.replace('/');return}
const chapters=catalog.tracks.filter(item=>item.book===book&&!(book==='king'&&staticCatalogue.some(entry=>entry.number===item.num)))
const entries=(book==='king'?staticCatalogue:[]).concat(chapters.map(track=>({number:track.num,title:track.title,duration:track.duration,path:'/track/'+track.id,size:track.size,version:'track:'+track.id}))).sort((a,b)=>a.number-b.number)
names.splice(0,names.length,...entries.map(entry=>entry.title))
dur.splice(0,dur.length,...entries.map(entry=>entry.duration))
const numbers=entries.map(entry=>entry.number)
function file(j){
 return entries[j].path
}
function escapeText(value){
 const el=document.createElement('span')
 el.textContent=value
 return el.innerHTML
}
const offline=query.has('offline')||!navigator.onLine
const registration='serviceWorker' in navigator?await navigator.serviceWorker.register('/sw.js').catch(()=>null):null
