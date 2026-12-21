import {test} from 'node:test'
import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import {webcrypto} from 'node:crypto'
import vm from 'node:vm'

const helpers=readFileSync(new URL('../audio-version.js',import.meta.url),'utf8')
const controls=readFileSync(new URL('../controls.js',import.meta.url),'utf8')
const {audioVersion,outdatedAudio,audioPlayerSource,versionedAudioResponse}=await import('data:text/javascript,'+encodeURIComponent(helpers))
globalThis.crypto??=webcrypto
const sha=async blob=>'sha256:'+Buffer.from(await webcrypto.subtle.digest('SHA-256',await blob.arrayBuffer())).toString('hex')

function player({blob,version,cachedSize=blob.size,cachedVersion='',online=true}){
 const store=new Map(),feedback={textContent:''}
 const progress={i:0,0:193.5,bookLimit:50}
 const context=vm.createContext({
  Blob,Response,crypto:webcrypto,URL,Map,Number,Error,encodeURIComponent,
  staticCatalogue:[{number:500,cues:'/cues/500.json'}],
  navigator:{onLine:online,serviceWorker:{controller:{}}},
  saved:new Map([['/500.mp3',cachedSize]]),savedVersions:new Map([['/500.mp3',cachedVersion]]),
  sizes:[blob.size],numbers:[500],staticCatalogue:[{number:500,cues:'/cues/500.json'},{number:700,cues:'/cues/700.json'}],keyFor:()=>'/500.mp3',versionFor:()=>version,
  data:progress,me:{globalLimit:50},$:()=>feedback,
  cache:{put:async(key,response)=>store.set(key,response),delete:async key=>store.delete(key)},
  fetch:async()=>new Response(blob),updateChapterList:()=>{},cueUrl:()=>null,
  confirm:()=>false,offline:false,
 })
 vm.runInContext(helpers.replaceAll('export ','')+'\n'+controls.slice(0,controls.indexOf('const allowed='))+'\n'+controls.slice(controls.indexOf('let saving=false'),controls.indexOf("$('batch').onclick")),context)
 return {context,store,feedback,progress,run:code=>vm.runInContext(code,context)}
}

test('SHA versions detect different content of the same size',async()=>{
 const first=new Blob(['aaaa']),second=new Blob(['bbbb'])
 const a=await sha(first),b=await sha(second)
 assert.notEqual(a,b)
 assert.equal(outdatedAudio(4,a,4,b),true)
 assert.equal(outdatedAudio(4,b,4,b),false)
 assert.notEqual(audioPlayerSource('/500.mp3','reader',false,a,4),audioPlayerSource('/500.mp3','reader',false,b,4))
})

test('catalogue versions support whole, split and legacy release assets',()=>{
 assert.equal(audioVersion({sha256:'abc',parts:[{id:1}]}),'sha256:abc')
 assert.notEqual(audioVersion({parts:[{id:1},{id:2}]}),audioVersion({parts:[{id:1},{id:3}]}))
 assert.equal(audioVersion({id:42}),'asset:42')
 assert.equal(audioVersion({}), '')
 assert.equal(outdatedAudio(4,'',4,''),false)
 assert.equal(outdatedAudio(3,'',4,''),true)
})

test('actual download handler replaces equal-sized audio and preserves progress',async()=>{
 const old=new Blob(['aaaa']),next=new Blob(['bbbb']),version=await sha(next)
 const p=player({blob:next,version,cachedVersion:await sha(old)})
 const progress=JSON.stringify(p.progress)
 assert.equal(p.run('outdated(0)'),true)
 assert.equal(p.run('playSaved(0)'),false)
 await p.run('download([0])')
 assert.equal(await p.store.get('/500.mp3').text(),'bbbb')
 assert.equal(p.store.get('/500.mp3').headers.get('x-audio-version'),version)
 assert.equal(p.run('outdated(0)'),false)
 assert.equal(p.run('playSaved(0)'),true)
 assert.equal(JSON.stringify(p.progress),progress)
 assert.match(audioPlayerSource('/500.mp3','reader',true,version,4),/\?local=reader$/)
})

test('legacy cache without version is playable offline and can be upgraded online',async()=>{
 const blob=new Blob(['aaaa']),version=await sha(blob)
 const p=player({blob,version,online:false})
 assert.equal(p.run('local(0)'),true)
 assert.equal(p.run('outdated(0)'),true)
 assert.equal(p.run('playSaved(0)'),true)
 p.context.navigator.onLine=true
 assert.equal(p.run('playSaved(0)'),false)
 await p.run('download([0])')
 assert.equal(p.run('outdated(0)'),false)
})

test('wrong content of the correct size cannot replace an existing offline copy',async()=>{
 const blob=new Blob(['bbbb']),version=await sha(new Blob(['cccc']))
 const p=player({blob,version,cachedVersion:'previous'})
 await p.run('download([0])')
 assert.equal(p.store.size,0)
 assert.equal(p.context.savedVersions.get('/500.mp3'),'previous')
 assert.equal(p.context.saved.get('/500.mp3'),4)
 assert.match(p.feedback.textContent,/Загрузка не завершена/)
})

test('incomplete file is rejected before caching',async()=>{
 await assert.rejects(versionedAudioResponse(new Blob(['a']),4,''),/Файл неполный/)
})

test('actual controls keep voice variants independent',async()=>{
 const p=player({blob:new Blob(['aaaa']),version:'sha256:old',cachedVersion:'sha256:old'})
 p.context.saved.set('/film/500.mp3',4)
 p.context.savedVersions.set('/film/500.mp3','sha256:film-before')
 let voice='old'
 p.context.keyFor=()=>voice==='old'?'/500.mp3':'/film/500.mp3'
 p.context.versionFor=()=>voice==='old'?'sha256:old':'sha256:film-after'
 assert.equal(p.run('outdated(0)'),false)
 voice='film'
 assert.equal(p.run('outdated(0)'),true)
 assert.equal(p.run('playSaved(0)'),false)
 p.context.navigator.onLine=false
 assert.equal(p.run('playSaved(0)'),true)
 voice='old'
 assert.equal(p.run('outdated(0)'),false)
})

test('authenticated Worker catalogue exposes film content versions',async()=>{
 let source=readFileSync(new URL('../worker.js',import.meta.url),'utf8')
 source=source.replace(/^import .*$/gm,'').replace('export default','globalThis.worker=')
 const assets={'500':{size:4,duration:12,sha256:'film-content'}}
 const context=vm.createContext({
  Request,Response,URL,TextEncoder,Uint8Array,Date,JSON,Number,Array,Object,crypto:webcrypto,
  staticCatalogue:[{number:620}],filmAssets:assets,releaseAssets:{},bundles:{},audioVersion,
 })
 vm.runInContext(source,context)
 const req=new Request('https://example.test/audio-variants',{headers:{cookie:'__Host-shelf='+'a'.repeat(48)}})
 const env={DB:{prepare:()=>({bind:()=>({first:async()=>({id:'reader',progress:'{}'})})})}}
 const response=await context.worker.fetch(req,env)
 assert.equal(response.status,200)
 const metadata=await response.json()
 assert.equal(metadata['500'].version,'sha256:film-content')
 assert.equal(metadata['500'].size,4)
})

test('cache write failure retains previous version and saved progress',async()=>{
 const blob=new Blob(['bbbb']),version=await sha(blob)
 const p=player({blob,version,cachedVersion:'previous'})
 p.context.cache.put=async()=>{throw new Error('disk full')}
 const progress=JSON.stringify(p.progress)
 await p.run('download([0])')
 assert.equal(p.context.savedVersions.get('/500.mp3'),'previous')
 assert.equal(JSON.stringify(p.progress),progress)
 assert.equal(p.run('outdated(0)'),true)
})

test('actual cache index restores both legacy and versioned downloads',async()=>{
 const entries=new Map([
  ['https://example.test/500.mp3',new Response('aaaa',{headers:{'x-size':'4'}})],
  ['https://example.test/film/500.mp3',new Response('bbbb',{headers:{'x-size':'4','x-audio-version':'sha256:film'}})],
 ])
 const cache={keys:async()=>[...entries.keys()].map(url=>({url})),match:async request=>entries.get(request.url)}
 const context=vm.createContext({me:{id:'reader'},window:{caches:{}},caches:{open:async()=>cache},Map,Number,URL})
 const cards=readFileSync(new URL('../cards.js',import.meta.url),'utf8')
 await vm.runInContext('(async()=>{'+cards.slice(0,cards.indexOf('const keyFor='))+';globalThis.result={saved,savedVersions}})()',context)
 assert.equal(context.result.saved.get('/500.mp3'),4)
 assert.equal(context.result.savedVersions.get('/500.mp3'),'')
 assert.equal(context.result.savedVersions.get('/film/500.mp3'),'sha256:film')
})
