import staticCatalogue from './static-catalog.json'
import { readLimitedAudio } from './audio-storage.js'
import { audioVersion } from './audio-version.js'
import filmAssets from './film-assets.json'
import { releaseAudio } from './release-audio.js'
import releaseAssets from './release-assets.json'
function decodePart(data){
 if(typeof data!=='string')return new Uint8Array(data)
 if(Uint8Array.fromBase64)return Uint8Array.fromBase64(data)
 const raw=atob(data),bytes=new Uint8Array(raw.length)
 for(let i=0;i<raw.length;i++)bytes[i]=raw.charCodeAt(i)
 return bytes
}
const staticNumbers=new Set(staticCatalogue.map(entry=>entry.number))
const staticCues=new Set(staticCatalogue.map(entry=>entry.cues).filter(Boolean))
import bundles from './zips.json'
const headers={'Strict-Transport-Security':'max-age=31536000','cache-control':'private, no-store','X-Content-Type-Options':'nosniff','referrer-policy':'no-referrer','X-Frame-Options':'DENY'}
const json=(value,status=200,extra={})=>Response.json(value,{status,headers:{...headers,...extra}})
const hex=b=>Array.from(new Uint8Array(b),v=>v.toString(16).padStart(2,'0')).join('')
const random=()=>hex(crypto.getRandomValues(new Uint8Array(24)))
const digest=async s=>hex(await crypto.subtle.digest('SHA-256',new TextEncoder().encode(s)))
const cookie=(s,t)=>'__Host-shelf='+s+'; Path=/; HttpOnly; Secure; SameSite=Lax; Max-Age='+t
export default {async fetch(req,env){
 const url=new URL(req.url),p=url.pathname,now=Math.floor(Date.now()/1000)
 if(url.protocol!=='https:'&&!['localhost','127.0.0.1'].includes(url.hostname)){
  url.protocol='https:'
  return Response.redirect(url.toString(),308)
 }
 const db=(q,...args)=>env.DB.prepare(q).bind(...args)
 if(['/sw.js','/app.webmanifest','/crown192.png','/crown512.png'].includes(p))return env.ASSETS.fetch(req)
 const post=req.method==='POST'
 const upload=post&&p==='/upload'&&req.headers.get('content-type')==='audio/mpeg'&&req.headers.get('origin')===url.origin
 if(post && !upload && (req.headers.get('origin')!==url.origin||req.headers.get('content-type')!=='application/json'||Number(req.headers.get('content-length'))>20000))return json({},403)
 if(!post&&!['GET','HEAD'].includes(req.method))return json({},405)
 const body=post&&!upload?await req.json().catch(()=>null):{}
 if(!body)return json({},400)
 if(p==='/login'&&post){
  if(!/^[a-zA-Z0-9_-]{32,48}$/.test(body.key))return json({},401)
  const u=await db('SELECT id FROM readers WHERE keyhash=?',await digest(body.key)).first()
  if(!u)return json({},401)
  const token=random(),ttl=2592000
  await env.DB.batch([db('DELETE FROM sessions WHERE expires<?',now),db('INSERT INTO sessions VALUES (?,?,?)',await digest(token),u.id,now+ttl)])
  return json({ok:true},200,{'set-cookie':cookie(token,ttl)})
 }
 const token=(req.headers.get('cookie')||'').match(/(?:^|; *)__Host-shelf=([a-f0-9]{48})(?:;|$)/)?.[1]
 const hash=token?await digest(token):''
 const user=hash?await db('SELECT id,label,owner,progress,revision FROM readers JOIN sessions ON reader=id WHERE hash=? AND expires>?',hash,now).first():null
 const page=p==='/'||p==='/chapters.html'||p==='/index.html'
 if(!user&&!page)return json({},401)
 if(page&&!post){
  const res=await env.ASSETS.fetch(new URL(user?'/':'/login',url))
  return new Response(res.body,{status:res.status,headers:{...headers,'content-type':'text/html;charset=utf-8'}})
 }
 if(!user)return json({},401)
 if(p==='/logout'&&post){
  await db('DELETE FROM sessions WHERE hash=?',hash).run()
  return json({},200,{'set-cookie':cookie('',0)})
 }
 if(p==='/audio-variants'&&!post)return json(Object.fromEntries(Object.entries(filmAssets).map(([number,asset])=>[number,{size:asset.size,duration:asset.duration,version:audioVersion(asset)}])))
 const filmMatch=/^\/film\/(5\d\d|60[0-5])\.mp3$/.exec(p)
 if(filmMatch&&!post){
  const asset=filmAssets[filmMatch[1]]
  if(!asset)return json({},404)
  if(!env.AUDIO_GITHUB_TOKEN)return json({},503)
  try{return await releaseAudio(req,env,asset)}
  catch{return json({error:'Озвучка film временно недоступна'},503)}
 }
 const book=url.searchParams.get('book')||'king'
 if(p==='/catalog'){
  const history={}
  for(const entry of [{book:'king',progress:user.progress},...(await db('SELECT book,progress FROM reading WHERE reader=?',user.id).all()).results]){
   const state=JSON.parse(entry.progress)
   if(state.i!=null)history[entry.book]={num:state.i+(entry.book==='king'?344:0),time:state[state.i]||0}
  }
  return json({history,books:(await db('SELECT * FROM books').all()).results,
   tracks:(await db('SELECT * FROM tracks ORDER BY num').all()).results})
 }
 if(p==='/books' && user.owner && post){
  const title=String(body.title||'').trim().slice(0,120)
  if(!title)return json({},400)
  const id=random()
  const result=await db('INSERT OR IGNORE INTO books VALUES(?,?,?)',id,title,String(body.author||'').trim().slice(0,90)).run()
  return result.meta.changes?json({id}):json({},409)
 }
 if(upload && user.owner){
  let raw
  try{raw=await readLimitedAudio(req)}catch{return json({error:'Максимум 20 МБ'},413)}
  const bytes=raw.buffer
  const signature=raw.subarray(0,3)
  if(!(signature[0]===73&&signature[1]===68&&signature[2]===51||signature[0]===255&&(signature[1]&224)===224))return json({},400)
  const num=Number(url.searchParams.get('num'))
  const duration=Number(url.searchParams.get('duration'))
  const title=(url.searchParams.get('title')||'').trim().slice(0,160)
  if(!title||!Number.isSafeInteger(num)||num<1||num>999999||!Number.isInteger(duration)||duration<1||duration>86400||bytes.byteLength>20000000||bytes.byteLength<64)return json({},400)
  if(!await db('SELECT id FROM books WHERE id=?',book).first())return json({},404)
  if(book==='king'&&staticNumbers.has(num))return json({},409)
  const id=random()
  const writes=[db('INSERT INTO tracks VALUES(?,?,?,?,?,?)',id,book,num,title,duration,bytes.byteLength)]
  for(let offset=0;offset<bytes.byteLength;offset+=500000){
   writes.push(db('INSERT INTO audio_parts VALUES(?,?,?)',id,offset/500000,bytes.slice(offset,offset+500000)))
  }
  try{await env.DB.batch(writes)}catch(e){return json({},String(e).includes('UNIQUE')?409:503)}
  return json({id})
 }
 if(p.startsWith('/track/')){
  const id=p.slice(7)
  const track=await db('SELECT size FROM tracks WHERE id=?',id).first()
  if(!track)return json({},404)
  const size=track.size
  const match=/^bytes=(\d*)-(\d*)$/.exec(req.headers.get('range')||'')
  const start=!match?0:match[1]?Number(match[1]):Math.max(0,size-Number(match[2]))
  const end=match?.[1]&&match[2]?Math.min(size-1,Number(match[2])):size-1
  if(!Number.isSafeInteger(start)||!Number.isSafeInteger(end)||start>end)return new Response(null,{status:416,headers:{'Content-Range':'bytes */'+size}})
  const meta={...headers,'Content-Type':'audio/mpeg','Content-Length':String(end-start+1),'Accept-Ranges':'bytes'}
  if(match)meta['Content-Range']='bytes '+start+'-'+end+'/'+size
  if(req.method==='HEAD')return new Response(null,{headers:meta,status:match?206:200})
  let part=Math.floor(start/500000)
  const stream=new ReadableStream({async pull(controller){
   const offset=part*500000
   if(offset>end){controller.close();return}
   const [record]=await db('SELECT bytes FROM audio_parts WHERE track=? AND part=?',id,part++).raw()
   controller.enqueue(decodePart(record[0]).subarray(Math.max(0,start-offset),end-offset+1))
  }})
  return new Response(req.method==='HEAD'?null:stream,{headers:meta,status:match?206:200})
 }
 if(book!=='king'&&(p==='/me'||p==='/sync')){
  if(!await db('SELECT id FROM books WHERE id=?',book).first())return json({},404)
  await db("INSERT OR IGNORE INTO reading VALUES(?,?,'{}',0)",user.id,book).run()
  Object.assign(user,await db('SELECT progress,revision FROM reading WHERE reader=? AND book=?',user.id,book).first())
 }

 if(p==='/me'&&!post){
  const profile=await db('SELECT progress FROM readers WHERE id=?',user.id).first()
  return json({...user,progress:JSON.parse(user.progress),globalLimit:JSON.parse(profile.progress).chapterLimit||50})
 }

 if(p==='/sync'&&post){
  if(body.reader===user.id&&body.rev+1===user.revision&&JSON.stringify(body.state)===user.progress)return json({rev:user.revision})
  if(body.reader&&body.reader!==user.id)return json({},401)
  if(!Number.isInteger(body.rev)||!body.state||JSON.stringify(body.state).length>12000)return json({},400)
  for(const [k,v] of Object.entries(body.state)){
   if(k==='chapterLimit'||k==='bookLimit'){
    if(!Number.isInteger(v)||v<1||v>100)return json({},400)
    continue
   }
   if(k==='auto'?typeof v!=='boolean':k==='rate'?![.75,.9,1,1.1,1.25,1.5,1.75,2].includes(v):k==='i'?!(Number.isInteger(v)&&v>=0&&v<1000000):!(/^[0-9]{1,6}$/.test(k)&&Number.isFinite(v)&&v>=-1&&v<=86402))return json({},400)
  }
  if(book!=='king'){
   const updated=await db('UPDATE reading SET progress=?,revision=revision+1 WHERE reader=? AND book=? AND revision=?',JSON.stringify(body.state),user.id,book,body.rev).run()
   return updated.meta.changes?json({rev:body.rev+1}):json({},409)
  }
  const r=await db('UPDATE readers SET progress=?,revision=revision+1 WHERE id=? AND revision=?',JSON.stringify(body.state),user.id,body.rev).run()
  return r.meta.changes?json({rev:body.rev+1}):json({},409)
 }
 if(user.owner&&p==='/readers'){
  if(!post)return json((await db('SELECT id,label FROM readers WHERE owner=0').all()).results)
  if(body.remove){await db('DELETE FROM readers WHERE owner=0 AND id=?',body.remove).run();return json({})}
  const label=String(body.label||'').trim().slice(0,40)
  if(!label)return json({},400)
  const key=random()
  const r=await db('INSERT OR IGNORE INTO readers(id,label,keyhash) VALUES (?,?,?)',random(),label,await digest(key)).run()
  return r.meta.changes?json({key}):json({},409)
 }
 if(!post && staticCues.has(p)){
  const asset=await env.ASSETS.fetch(req)
  return new Response(asset.body,{status:asset.status,headers:{...headers,'content-type':'application/json;charset=utf-8'}})
 }
 const name=p.slice(1)
 if(Object.hasOwn(bundles,name)){
  const size=bundles[name];let i=0
  const stream=new ReadableStream({async pull(controller){
   if(i*16000000>=size){controller.close();return}
   const part=await env.ASSETS.fetch(new URL(p+(i++)+'.bin',url))
   if(!part.ok)throw Error('part')
   const reader=part.body.getReader()
   for(;;){const {done,value}=await reader.read();if(done)break;controller.enqueue(value)}
  }})
  return new Response(req.method==='HEAD'?null:stream,{headers:{...headers,'content-type':'application/zip','content-disposition':'attachment; filename="'+name+'"'}})
 }
 if(!/^\/(voices-601-605|Avatar-344|\d{3})\.mp3$/.test(p))return json({},404)
 const releaseAsset=releaseAssets[p.slice(1)]
 if(releaseAsset && env.AUDIO_GITHUB_TOKEN){
  try{return await releaseAudio(req,env,releaseAsset)}
  catch{return json({error:'Хранилище аудио временно недоступно'},503)}
 }
 const r=await env.ASSETS.fetch(req)
 const range=/^bytes=(\d*)-(\d*)$/.exec(req.headers.get('range')||'')
 if(range&&r.status===200&&req.method==='GET'){
  const buffer=await r.arrayBuffer(),size=buffer.byteLength
  const start=range[1]?Number(range[1]):Math.max(0,size-Number(range[2]))
  const end=range[1]&&range[2]?Math.min(size-1,Number(range[2])):size-1
  if(!Number.isSafeInteger(start)||!Number.isSafeInteger(end)||start>end)return new Response(null,{status:416,headers:{...headers,'Content-Range':'bytes */'+size}})
  return new Response(new Uint8Array(buffer,start,end-start+1),{status:206,headers:{...headers,'Content-Type':'audio/mpeg','Accept-Ranges':'bytes','Content-Range':'bytes '+start+'-'+end+'/'+size}})
 }
 const out=new Response(r.body,r)
 out.headers.set('Accept-Ranges','bytes')
 for(const [k,v] of Object.entries(headers))out.headers.set(k,v)
 return out
}}
