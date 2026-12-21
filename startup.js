let metadataUnauthorized=false
async function metadataFetch(path,timeout=8000){
 const controller=new AbortController(),timer=setTimeout(()=>controller.abort(),timeout)
 try{
  const response=await fetch(path,{cache:'no-store',signal:controller.signal})
  if(response.status===401){
   metadataUnauthorized=true
   if(window.caches)await Promise.all(['shelf-shell-v1','film-catalog-v1'].map(name=>caches.delete(name)))
   return response
  }
  if(metadataUnauthorized)return new Response('{}',{status:401})
  if(response.ok){
   if(window.caches){const store=await caches.open('shelf-shell-v1').catch(()=>null);if(store&&!metadataUnauthorized)await store.put(path,response.clone()).catch(()=>{})}
   return response
  }
  if(response.status<500)return response
 }catch{}finally{clearTimeout(timer)}
 if(metadataUnauthorized)return new Response('{}',{status:401})
 if(window.caches){
  const cache=await caches.open('shelf-shell-v1').catch(()=>null)
  const hit=cache&&await cache.match(path).catch(()=>null)
  if(hit)return hit
 }
 return new Response('{}',{status:503})
}
