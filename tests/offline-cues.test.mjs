import {test} from 'node:test'
import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import vm from 'node:vm'

const controls=readFileSync(new URL('../controls.js',import.meta.url),'utf8')
const prompter=readFileSync(new URL('../prompter.js',import.meta.url),'utf8')
const versionHelpers=readFileSync(new URL('../audio-version.js',import.meta.url),'utf8').replaceAll('export ','')
const rows=[[0,'Первая строка'],[5,'Вторая строка']]

function player({voice='old',failDelete=null,failKeys=false}={}){
 const entries=new Map([
  ['/500.mp3',new Response('old')],
  ['/film/500.mp3',new Response('film')],
  ['/cues/500.json',Response.json(rows)],
  ['/501.mp3',new Response('other')],
  ['/cues/501.json',Response.json([[0,'Другая глава']])],
  ['/track/upload-id',new Response('uploaded')],
 ])
 const cache={
  keys:async()=>{
   if(failKeys)throw Error('cache index unavailable')
   return [...entries.keys()].map(path=>new Request('https://example.test'+path))
  },
  match:async key=>entries.get(key)?.clone(),
  put:async(key,response)=>entries.set(key,response.clone()),
  delete:async key=>{
   if(key===failDelete)throw Error('cache deletion failed')
   return entries.delete(key)
  },
 }
 const saved=new Map([['/500.mp3',3],['/film/500.mp3',4]])
 const savedVersions=new Map([['/500.mp3','asset:old'],['/film/500.mp3','asset:film']])
 const feedback={textContent:''},play={disabled:false}
 const data={i:0,0:193.5}
 let activeVoice=voice,networkCalls=0
 const context=vm.createContext({
  URL,Request,Response,Map,Number,Array,Error,encodeURIComponent,
  staticCatalogue:[500,501,620,631,700].map(number=>({number,cues:'/cues/'+number+'.json'})),
  parsedCues:new Map(),book:'king',numbers:[500],names:['Глава'],data,cache,saved,savedVersions,
  navigator:{onLine:false,serviceWorker:{controller:{}}},me:{globalLimit:50},
  keyFor:()=>activeVoice==='old'?'/500.mp3':'/film/500.mp3',
  versionFor:()=>activeVoice==='old'?'asset:old':'asset:film',
  sizes:new Proxy([],{get:()=>activeVoice==='old'?3:4}),
  cueUrl:()=>'/cues/500.json',
  $:id=>id==='play'?play:feedback,
  updateChapterList:()=>{},confirm:()=>true,
  offline:false,i:0,ready:true,
  a:{ended:false,pause(){},removeAttribute(){},load(){}},
  fetch:async()=>{networkCalls++;throw Error('offline')},
 })
 const code=versionHelpers+'\n'+controls.slice(0,controls.indexOf('const allowed='))+'\n'+
  controls.slice(controls.indexOf('let saving=false'),controls.indexOf("$('batch').onclick"))+'\n'+
  controls.slice(controls.indexOf('async function removeFinishedDownload'))+'\n'+
  prompter.slice(prompter.indexOf('async function readCues'),prompter.indexOf('function centerLine'))
 vm.runInContext(code,context)
 return {entries,context,cache,data,feedback,play,setVoice:value=>{activeVoice=value},
         networkCalls:()=>networkCalls,run:code=>vm.runInContext(code,context)}
}

test('cue dependencies use published chapter numbers including sparse additions',()=>{
 const p=player()
 assert.equal(p.run("cuePathForAudio('/700.mp3')"),'/cues/700.json')
 assert.equal(p.run("cuePathForAudio('/621.mp3')"),null)
 assert.equal(p.run("cuePathForAudio('/track/upload-id')"),null)
})

for(const method of ['manual','finished']){
 for(const first of ['old','film']){
  test(`${method} deletion of ${first} retains the other voice and its offline text`,async()=>{
   const p=player({voice:first}),progress=JSON.stringify(p.data)
   const remove=()=>p.run(method==='manual'?'download([0])':'removeFinishedDownload(0)')
   await remove()
   assert.equal(p.entries.has(first==='old'?'/500.mp3':'/film/500.mp3'),false)
   assert.equal(p.entries.has('/cues/500.json'),true)
   p.setVoice(first==='old'?'film':'old')
   assert.equal(p.run('local(0)'),true)
   assert.equal(p.run('playSaved(0)'),true)
   const audio=await p.cache.match(p.context.keyFor())
   assert.ok(await audio.text())
   assert.deepEqual(await p.run('readCues(0)'),rows)
   assert.equal(p.networkCalls(),0)
   assert.equal(JSON.stringify(p.data),progress)
   await remove()
   assert.equal(p.entries.has('/cues/500.json'),false)
   assert.equal(p.entries.has('/501.mp3'),true)
   assert.equal(p.entries.has('/cues/501.json'),true)
   assert.equal(p.entries.has('/track/upload-id'),true)
   assert.equal(p.context.savedVersions.size,0)
   assert.equal(JSON.stringify(p.data),progress)
  })
 }
}

test('dependency check uses persisted cache even when the other voice is absent from the UI index',async()=>{
 const p=player()
 p.context.saved.delete('/film/500.mp3')
 await p.run('removeFinishedDownload(0)')
 assert.equal(p.entries.has('/cues/500.json'),true)
})

test('failure to remove audio retains metadata and shared text',async()=>{
 const p=player({failDelete:'/500.mp3'})
 await p.run('removeFinishedDownload(0)')
 assert.equal(p.entries.has('/500.mp3'),true)
 assert.equal(p.entries.has('/cues/500.json'),true)
 assert.equal(p.context.saved.has('/500.mp3'),true)
 assert.match(p.feedback.textContent,/Не удалось удалить/)
})

test('failed text cleanup does not leave a deleted audio marked as downloaded',async()=>{
 const p=player({failDelete:'/cues/500.json'})
 p.entries.delete('/film/500.mp3')
 p.context.saved.delete('/film/500.mp3')
 await p.run('removeFinishedDownload(0)')
 assert.equal(p.entries.has('/500.mp3'),false)
 assert.equal(p.entries.has('/cues/500.json'),true)
 assert.equal(p.context.saved.has('/500.mp3'),false)
})

test('failure to inspect dependencies retains text conservatively',async()=>{
 const p=player({failKeys:true})
 await p.run('removeFinishedDownload(0)')
 assert.equal(p.entries.has('/cues/500.json'),true)
})

test('late text response is not stored for a removed or changed audio variant',async()=>{
 const p=player()
 p.entries.delete('/cues/500.json')
 let finish
 p.context.fetch=async()=>new Promise(resolve=>{finish=resolve})
 const request=p.run('readCues(0,true)')
 await new Promise(resolve=>setImmediate(resolve))
 p.entries.delete('/500.mp3')
 p.context.saved.delete('/500.mp3')
 p.setVoice('film')
 finish(Response.json(rows))
 await request
 assert.equal(p.entries.has('/cues/500.json'),false)
})

test('completion in offline mode still stops the removed audio',async()=>{
 const p=player()
 p.context.offline=true
 p.context.a.ended=true
 await p.run('removeFinishedDownload(0)')
 assert.equal(p.play.disabled,true)
 assert.equal(p.context.ready,false)
 assert.equal(p.entries.has('/cues/500.json'),true)
})

test('offline legacy cues are not mistaken for the current online version',async()=>{
 const p=player()
 p.context.cueVersionFor=()=> 'new-version'
 await p.run('readCues(0,true)')
 p.context.navigator.onLine=true
 p.context.fetch=async()=>Response.json([[0,'Обновлённый текст']])
 assert.deepEqual(await p.run('readCues(0,true)'),[[0,'Обновлённый текст']])
 assert.equal(p.entries.get('/cues/500.json').headers.get('x-cue-version'),'new-version')
})

test('new chapters get offline cues from the catalogue without a hardcoded upper bound',()=>{
 const p=player()
 assert.equal(p.run("cuePathForAudio('/631.mp3')"),'/cues/631.json')
 assert.equal(p.run("cuePathForAudio('/632.mp3')"),null)
 assert.equal(p.run("cuePathForAudio('/track/upload-id')"),null)
})
