// Shared by the Worker catalogue and the generated offline player.
export function audioVersion(asset){
 if(asset?.sha256)return 'sha256:'+asset.sha256
 if(asset?.parts?.length)return 'parts:'+asset.parts.map(part=>part.sha256||part.id).join('.')
 if(asset?.id!=null)return 'asset:'+asset.id
 return ''
}
export function outdatedAudio(savedSize,savedVersion,size,version){
 return savedSize!==size||!!version&&savedVersion!==version
}
export function audioPlayerSource(path,reader,local,version,size){
 return path+(local?'?local='+encodeURIComponent(reader):'?player='+encodeURIComponent(version||size))
}
export async function versionedAudioResponse(blob,size,version){
 if(!blob.size||blob.size!==size)throw Error('Файл неполный. Повторите загрузку.')
 if(version.startsWith('sha256:')){
  const digest=await crypto.subtle.digest('SHA-256',await blob.arrayBuffer())
  const hash=Array.from(new Uint8Array(digest),byte=>byte.toString(16).padStart(2,'0')).join('')
  if(version!=='sha256:'+hash)throw Error('Аудиофайл изменился. Обновите страницу и повторите загрузку.')
 }
 return new Response(blob,{headers:{'Content-Type':'audio/mpeg','x-size':blob.size,'x-audio-version':version}})
}
