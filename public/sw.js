const shell='shelf-shell-v1'
self.addEventListener('install',event=>event.waitUntil(self.skipWaiting()))
self.addEventListener('activate',event=>event.waitUntil(self.clients.claim()))
self.addEventListener('fetch',event=>{
 const req=event.request,url=new URL(req.url)
 if(req.method!=='GET'||url.origin!==location.origin)return
 const page=['/','/chapters.html','/index.html'].includes(url.pathname)
 if(!page&&!['/me','/catalog','/audio-variants'].includes(url.pathname))return
 event.respondWith((async()=>{
  const store=await caches.open(shell)
  const key=page?'/':req
  try{
   const controller=new AbortController(),timer=setTimeout(()=>controller.abort(),8000)
   let res
   try{res=await fetch(req,{signal:controller.signal})}finally{clearTimeout(timer)}
   if(res.status>=500)throw Error('Сеть временно недоступна')
   if(res.status===401||page&&!(await res.clone().text()).includes('id="library"')){
    await caches.delete(shell)
    return res
   }
   if(res.ok)await store.put(key,res.clone()).catch(()=>{})
   return res
  }catch{
   return await store.match(key)||new Response('Открой аудиотеку с подключением к сети',{status:503})
  }
 })())
})
self.addEventListener('fetch',event=>{
 const req=event.request,u=new URL(req.url),id=u.searchParams.get('local')
 if(!id||u.origin!==location.origin||req.method!=='GET'||!(/\.mp3$|^\/track\//.test(u.pathname)))return
 event.respondWith((async()=>{
  const hit=await caches.match(u.pathname,{cacheName:'audio-'+id})
  if(!hit)return fetch(req)
  const range=/^bytes=(\d*)-(\d*)$/.exec(req.headers.get('range')||'')
  if(!range)return hit
  const blob=await hit.blob(),size=blob.size
  const start=range[1]?+range[1]:Math.max(0,size-Number(range[2]))
  const end=range[1]&&range[2]?Math.min(+range[2],size-1):size-1
  if(start>end)return new Response(null,{status:416})
  return new Response(blob.slice(start,end+1),{status:206,headers:{'Content-Type':'audio/mpeg','Content-Length':end-start+1,'Accept-Ranges':'bytes','Content-Range':'bytes '+start+'-'+end+'/'+size}})
 })())
})
