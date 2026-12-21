import {test} from 'node:test'
import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import {webcrypto} from 'node:crypto'
import vm from 'node:vm'
const helper=readFileSync(new URL('../audio-storage.js',import.meta.url),'utf8')
const {readLimitedAudio}=await import('data:text/javascript,'+encodeURIComponent(helper))
test('streamed bodies enforce actual size even with a false Content-Length',async()=>{
 let cancelled=false
 const body=new ReadableStream({start(controller){controller.enqueue(new Uint8Array(4));controller.enqueue(new Uint8Array(4))},cancel(){cancelled=true}})
 await assert.rejects(readLimitedAudio(new Request('https://x.test',{method:'POST',body,duplex:'half',headers:{'Content-Length':'2'}}),6))
 assert.equal(cancelled,true)
})
function worker(record,owner=true){
 let reads=0,batch=[]
 const source=readFileSync(new URL('../worker.js',import.meta.url),'utf8').replace(/^import .*$/gm,'').replace('export default','globalThis.worker=')
 const context=vm.createContext({Request,Response,URL,Headers,ReadableStream,Uint8Array,TextEncoder,ArrayBuffer,Number,Object,JSON,Date,atob,btoa,crypto:webcrypto,
  staticCatalogue:[{number:620},{number:700,cues:'/cues/700.json'}],readLimitedAudio,filmAssets:{},releaseAssets:{},bundles:{}})
 vm.runInContext(source,context)
 const DB={prepare(sql){return {bind(...args){return {sql,args,
  async first(){if(sql.includes('JOIN sessions'))return owner===null?null:{id:'reader',owner,progress:'{}'};if(sql.includes('SELECT size'))return {size:6};return {id:'book'}},
  async raw(){reads++;return [[record]]}}}}},async batch(writes){batch=writes}}
 const ASSETS={fetch:async()=>new Response('[[0,"line"]]')}
 return {fetch:request=>context.worker.fetch(request,{DB,ASSETS}),reads:()=>reads,batch:()=>batch}
}
const headers={cookie:'__Host-shelf='+'a'.repeat(48)}
test('old base64 and new binary audio support Range, HEAD and revoked sessions',async()=>{
 for(const record of [btoa('abcdef'),new Uint8Array([97,98,99,100,101,102]).buffer]){
  const app=worker(record)
  const response=await app.fetch(new Request('https://x.test/track/id',{headers:{...headers,Range:'bytes=2-4'}}))
  assert.equal(response.status,206);assert.equal(await response.text(),'cde')
  const count=app.reads()
  await app.fetch(new Request('https://x.test/track/id',{method:'HEAD',headers}))
  assert.equal(app.reads(),count)
 }
 const revoked=worker(btoa('abcdef'),null)
 assert.equal((await revoked.fetch(new Request('https://x.test/track/id',{headers}))).status,401)
 assert.equal(revoked.reads(),0)
})
test('new uploads bind BLOB bytes without base64 expansion',async()=>{
 const app=worker(null)
 const bytes=new Uint8Array(64);bytes.set([73,68,51])
 const response=await app.fetch(new Request('https://x.test/upload?book=custom&num=1&title=One&duration=5',{
  method:'POST',headers:{...headers,Origin:'https://x.test','Content-Type':'audio/mpeg'},body:bytes}))
 assert.equal(response.status,200)
 const audio=app.batch().find(write=>write.sql.includes('audio_parts'))
 assert.ok(audio.args[2] instanceof ArrayBuffer)
 assert.equal(audio.args[2].byteLength,64)
})
test('sparse static chapters reject collisions but permit missing chapter uploads',async()=>{
 const app=worker(null),bytes=new Uint8Array(64);bytes.set([73,68,51])
 const upload=num=>app.fetch(new Request('https://x.test/upload?book=king&num='+num+'&title=One&duration=5',{
  method:'POST',headers:{...headers,Origin:'https://x.test','Content-Type':'audio/mpeg'},body:bytes}))
 assert.equal((await upload(700)).status,409)
 assert.equal((await upload(625)).status,200)
})
test('published new cues retain reader authorization and unpublished gaps return 404',async()=>{
 const response=await worker(null).fetch(new Request('https://x.test/cues/700.json',{headers}))
 assert.equal(response.status,200)
 assert.match(response.headers.get('content-type'),/application\/json/)
 assert.deepEqual(await response.json(),[[0,'line']])
 assert.equal((await worker(null).fetch(new Request('https://x.test/cues/621.json',{headers}))).status,404)
 assert.equal((await worker(null,null).fetch(new Request('https://x.test/cues/700.json',{headers}))).status,401)
})
