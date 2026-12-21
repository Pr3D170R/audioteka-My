import {test} from 'node:test'
import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import vm from 'node:vm'
test('snapshot scheduler coalesces events but flushes immediately',async()=>{
 const context=vm.createContext({setTimeout,clearTimeout,count:0})
 vm.runInContext(readFileSync(new URL('../progress.js',import.meta.url),'utf8')+';globalThis.schedule=createSnapshotScheduler(()=>count++,10)',context)
 for(let index=0;index<40;index++)context.schedule(false)
 assert.equal(context.count,0)
 await new Promise(resolve=>setTimeout(resolve,20));assert.equal(context.count,1)
 context.schedule(false);context.schedule(true);assert.equal(context.count,2)
 await new Promise(resolve=>setTimeout(resolve,20));assert.equal(context.count,2)
})
test('ZIP CRC matches known vector and aborts cooperative fallback',async()=>{
 const context=vm.createContext({Uint32Array,Blob,setTimeout,Error,DOMException})
 vm.runInContext(readFileSync(new URL('../zip-crc.js',import.meta.url),'utf8')+';globalThis.calculate=blobCRC',context)
 assert.equal(await context.calculate(new Blob(['123456789']),new AbortController().signal),0xcbf43926)
 const abort=new AbortController();abort.abort()
 await assert.rejects(context.calculate(new Blob(['x']),abort.signal))
})
test('metadata timeout falls back to shell cache and 401 clears both metadata caches',async()=>{
 let deleted=[]
 const context=vm.createContext({AbortController,setTimeout,clearTimeout,Response,Error,Promise,
  window:{caches:{}},caches:{open:async()=>({match:async()=>Response.json({cached:true})}),delete:async name=>deleted.push(name)},
  fetch:async(path,options)=>new Promise((resolve,reject)=>options.signal.addEventListener('abort',()=>reject(Error('timeout'))))})
 vm.runInContext(readFileSync(new URL('../startup.js',import.meta.url),'utf8')+';globalThis.load=metadataFetch',context)
 assert.deepEqual(await (await context.load('/me',10)).json(),{cached:true})
 context.fetch=async()=>new Response('{}',{status:401})
 assert.equal((await context.load('/me',10)).status,401)
 assert.deepEqual(deleted,['shelf-shell-v1','film-catalog-v1'])
})
test('cancelling CRC stops its Worker and rejects the pending operation',async()=>{
 let terminated=0,revoked=0
 class FakeWorker{terminate(){terminated++}postMessage(){}}
 const context=vm.createContext({Worker:FakeWorker,Blob,Uint32Array,DOMException,Error,URL:{createObjectURL:()=> 'blob:fixture',revokeObjectURL:()=>revoked++}})
 vm.runInContext(readFileSync(new URL('../zip-crc.js',import.meta.url),'utf8')+';globalThis.calculate=blobCRC',context)
 const abort=new AbortController(),pending=context.calculate(new Blob(['data']),abort.signal)
 abort.abort()
 await assert.rejects(pending)
 assert.ok(terminated>0);assert.equal(revoked,1)
})
