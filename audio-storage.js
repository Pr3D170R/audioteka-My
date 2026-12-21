export async function readLimitedAudio(request,limit=20000000){
 const advertised=request.headers.get('content-length')
 if(advertised!==null&&(!/^\d+$/.test(advertised)||Number(advertised)>limit))throw Error('Размер файла превышает лимит')
 const reader=request.body?.getReader()
 if(!reader)return new Uint8Array()
 const chunks=[];let total=0
 try{
  while(true){
   const {done,value}=await reader.read()
   if(done)break
   total+=value.byteLength
   if(total>limit){await reader.cancel();throw Error('Размер файла превышает лимит')}
   chunks.push(value)
  }
 }finally{reader.releaseLock()}
 const bytes=new Uint8Array(total);let offset=0
 for(const chunk of chunks){bytes.set(chunk,offset);offset+=chunk.byteLength}
 return bytes
}
