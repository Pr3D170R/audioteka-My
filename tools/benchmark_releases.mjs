import {readFileSync,writeFileSync} from 'node:fs'
import {performance} from 'node:perf_hooks'
const source=readFileSync(new URL('../release-audio.js',import.meta.url),'utf8')
const {releaseAudio}=await import('data:text/javascript,'+encodeURIComponent(source))
let calls=0
const original=globalThis.fetch
const result={scope:'Local fixture, metadata latency 20 ms, five sequential Range requests'}
globalThis.fetch=async url=>{
 if(String(url).includes('api.github.com')){calls++;await new Promise(resolve=>setTimeout(resolve,20));return new Response(null,{status:302,headers:{location:'https://fixture.test/audio'}})}
 return new Response('ab',{status:206})
}
try{
 for(const mode of ['cold_each_request','same_asset']){
  const start=performance.now();calls=0
  for(let index=0;index<5;index++){
   const response=await releaseAudio(new Request('https://player.test/500.mp3',{headers:{Range:'bytes=0-1'}}),{AUDIO_GITHUB_TOKEN:'fixture'}, {id:mode==='same_asset'?900:800+index,size:2})
   await response.arrayBuffer()
  }
  result[mode]={metadata_requests:calls,elapsed_ms:performance.now()-start}
 }
}finally{globalThis.fetch=original}
writeFileSync(new URL('../docs/optimization/RELEASE-MEASUREMENTS.json',import.meta.url),JSON.stringify(result,null,2)+'\n')
console.log(JSON.stringify(result,null,2))
