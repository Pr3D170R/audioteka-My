import {test} from 'node:test'
import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import vm from 'node:vm'
test('offline shell and metadata use existing cache; unauthenticated responses clear shell',async()=>{
 const handlers=[],deleted=[]
 const context=vm.createContext({URL,Request,Response,setTimeout,clearTimeout,AbortController,Error,
  location:{origin:'https://shelf.test'},self:{addEventListener:(name,handler)=>{if(name==='fetch')handlers.push(handler)}},
  caches:{open:async()=>({match:async()=>new Response('<div id="library">cached</div>'),put:async()=>{}}),delete:async name=>deleted.push(name)},
  fetch:async()=>{throw Error('offline')}})
 vm.runInContext(readFileSync(new URL('../public/sw.js',import.meta.url),'utf8'),context)
 async function request(path){let response;handlers[0]({request:new Request('https://shelf.test'+path),respondWith:promise=>response=promise});return await response}
 assert.match(await (await request('/')).text(),/cached/)
 assert.match(await (await request('/me?book=king')).text(),/cached/)
 context.fetch=async()=>new Response('{}',{status:401})
 assert.equal((await request('/me?book=king')).status,401)
 assert.deepEqual(deleted,['shelf-shell-v1'])
})
