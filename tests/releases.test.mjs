import {test} from 'node:test'
import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
const code=readFileSync(new URL('../release-audio.js',import.meta.url),'utf8')
const {releaseAudio}=await import('data:text/javascript,'+encodeURIComponent(code))
const originalFetch=globalThis.fetch
const req=(range='bytes=0-1')=>new Request('https://example.test/500.mp3',{headers:{range}})
test('range requests reuse metadata and refresh expired signed locations',async()=>{
 let metadata=0,downloads=0,expired=false
 globalThis.fetch=async(url,options)=>{
  if(String(url).includes('api.github.com')){metadata++;return new Response(null,{status:302,headers:{location:'https://assets.test/'+metadata}})}
  downloads++
  if(expired){expired=false;return new Response(null,{status:403})}
  return new Response('ab',{status:206,headers:{'Content-Range':'bytes 0-1/4'}})
 }
 try{
  const env={AUDIO_GITHUB_TOKEN:'token'},asset={id:100,size:4}
  await Promise.all([releaseAudio(req(),env,asset),releaseAudio(req('bytes=2-3'),env,asset)])
  assert.equal(metadata,1);assert.equal(downloads,2)
  expired=true;await releaseAudio(req(),env,asset)
  assert.equal(metadata,2);assert.equal(downloads,4)
  await releaseAudio(req(),{AUDIO_GITHUB_TOKEN:'rotated'},asset)
  assert.equal(metadata,3)
 }finally{globalThis.fetch=originalFetch}
})
test('multipart range spanning a boundary streams correct bytes and HEAD avoids downloads',async()=>{
 let metadata=0
 globalThis.fetch=async(url,options)=>{
  if(String(url).includes('api.github.com')){metadata++;return new Response(null,{status:302,headers:{location:'https://parts.test/'+String(url).split('/').at(-1)}})}
  const text=String(url).endsWith('201')?'abc':'def'
  const [,start,end]=/bytes=(\d+)-(\d+)/.exec(options.headers.get('range'))
  return new Response(text.slice(+start,+end+1),{status:206})
 }
 try{
  const asset={size:6,parts:[{id:201,size:3},{id:202,size:3}]},env={AUDIO_GITHUB_TOKEN:'test'}
  const response=await releaseAudio(req('bytes=2-4'),env,asset)
  assert.equal(response.status,206);assert.equal(await response.text(),'cde')
  assert.equal(metadata,2)
  const head=await releaseAudio(new Request('https://example.test/a',{method:'HEAD'}),env,asset)
  assert.equal(head.headers.get('content-length'),'6');assert.equal(metadata,2)
 }finally{globalThis.fetch=originalFetch}
})
test('cache expires after TTL',async()=>{
 const realNow=Date.now;let time=realNow(),metadata=0
 Date.now=()=>time
 globalThis.fetch=async url=>String(url).includes('api.github.com')?(metadata++,new Response(null,{status:302,headers:{location:'https://ttl.test/a'}})):new Response('a')
 try{
  const env={AUDIO_GITHUB_TOKEN:'ttl'},asset={id:303,size:1}
  await releaseAudio(req(),env,asset);time+=31000;await releaseAudio(req(),env,asset)
  assert.equal(metadata,2)
 }finally{Date.now=realNow;globalThis.fetch=originalFetch}
})
