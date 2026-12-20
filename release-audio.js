export async function releaseAudio(request, env, asset) {
  if (asset.parts) return multipartAudio(request, env, asset)
  if (!env.AUDIO_GITHUB_TOKEN) throw new Error('AUDIO_GITHUB_TOKEN is required')
  const metadata = await fetch('https://api.github.com/repos/Pr3D170R/audioteka-My/releases/assets/' + asset.id, {
    headers: {
      Authorization: 'Bearer ' + env.AUDIO_GITHUB_TOKEN,
      Accept: 'application/octet-stream',
      'User-Agent': 'private-audio-shelf',
      'X-GitHub-Api-Version': '2022-11-28'
    },
    redirect: 'manual'
  })
  const location = metadata.headers.get('location')
  if (metadata.status !== 302 || !location || new URL(location).protocol !== 'https:') {
    throw new Error('GitHub audio unavailable')
  }
  const headers = new Headers()
  for (const name of ['range', 'if-range']) {
    if (request.headers.has(name)) headers.set(name, request.headers.get(name))
  }
  const upstream = await fetch(location, { method: request.method, headers })
  if (![200, 206, 416].includes(upstream.status)) throw new Error('Audio download failed')
  const resultHeaders = new Headers({
    'Content-Type': 'audio/mpeg',
    'Cache-Control': 'private, no-store',
    'X-Content-Type-Options': 'nosniff'
  })
  for (const name of ['content-length', 'content-range', 'accept-ranges', 'etag']) {
    if (upstream.headers.has(name)) resultHeaders.set(name, upstream.headers.get(name))
  }
  return new Response(upstream.body, { status: upstream.status, headers: resultHeaders })
}


async function multipartAudio(request, env, asset) {
  let start = 0, end = asset.size - 1
  const range = request.headers.get('range')
  const match = /^bytes=(\d*)-(\d*)$/.exec(range || '')
  const partial = !!match && !request.headers.has('if-range')
  if (partial) {
    if (!match[1] && !match[2]) return new Response(null, {status:416,headers:{'Content-Range':'bytes */'+asset.size}})
    start = match[1] ? Number(match[1]) : Math.max(0,asset.size-Number(match[2]))
    end = match[1] && match[2] ? Math.min(Number(match[2]),asset.size-1) : asset.size-1
    if (!Number.isSafeInteger(start) || start > end) return new Response(null,{status:416,headers:{'Content-Range':'bytes */'+asset.size}})
  }
  const headers = new Headers({'Content-Type':'audio/mpeg','Content-Length':String(end-start+1),'Accept-Ranges':'bytes','Cache-Control':'private, no-store','X-Content-Type-Options':'nosniff'})
  if (partial) headers.set('Content-Range','bytes '+start+'-'+end+'/'+asset.size)
  if (request.method==='HEAD') return new Response(null,{status:partial?206:200,headers})
  const segments = []
  let offset = 0
  for (const part of asset.parts) {
    if (offset <= end && offset+part.size > start) {
      segments.push({part,start:Math.max(0,start-offset),end:Math.min(part.size-1,end-offset)})
    }
    offset += part.size
  }
  let reader = null, index = 0, remaining = 0
  const stream = new ReadableStream({
    async pull(controller) {
      try {
        while (!reader) {
          if (index===segments.length) {controller.close();return}
          const segment=segments[index++]
          const req=new Request(request.url,{headers:{Range:'bytes='+segment.start+'-'+segment.end}})
          const response=await releaseAudio(req,env,segment.part)
          if (response.status!==206) throw Error('Partial audio unavailable')
          remaining=segment.end-segment.start+1
          reader=response.body.getReader()
        }
        const {done,value}=await reader.read()
        if (done) {
          if (remaining!==0) throw Error('Incomplete audio')
          reader.releaseLock();reader=null
          return this.pull(controller)
        }
        remaining-=value.byteLength
        if(remaining<0) throw Error('Invalid audio size')
        controller.enqueue(value)
      } catch(error) {
        if(reader)await reader.cancel().catch(()=>{})
        controller.error(error)
      }
    },
    async cancel(reason) { if(reader)await reader.cancel(reason) }
  })
  return new Response(stream,{status:partial?206:200,headers})
}
