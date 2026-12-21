function crcWorkerMain(scope){
 scope.onmessage=async event=>{
  const table=Uint32Array.from({length:256},(_,value)=>{for(let bit=0;bit<8;bit++)value=(value>>>1)^((value&1)?0xedb88320:0);return value})
  try{
   let crc=-1
   for await(const chunk of event.data.stream())for(const byte of chunk)crc=table[(crc^byte)&255]^(crc>>>8)
   scope.postMessage({crc:(~crc)>>>0})
  }catch(error){scope.postMessage({error:String(error)})}
 }
}
async function blobCRC(blob,signal){
 signal.throwIfAborted()
 if(typeof Worker!=='undefined'){
  const url=URL.createObjectURL(new Blob(['('+crcWorkerMain.toString()+')(self)'],{type:'text/javascript'}))
  let worker
  try{
   worker=new Worker(url)
   return await new Promise((resolve,reject)=>{
    const abort=()=>{worker.terminate();reject(signal.reason||new DOMException('Отменено','AbortError'))}
    signal.addEventListener('abort',abort,{once:true})
    const finish=(error,value)=>{signal.removeEventListener('abort',abort);error?reject(error):resolve(value)}
    worker.onmessage=event=>event.data.error?finish(Error(event.data.error)):finish(null,event.data.crc)
    worker.onerror=()=>finish(Error('Ошибка расчёта ZIP'))
    worker.postMessage(blob)
   })
  }finally{worker?.terminate();URL.revokeObjectURL(url)}
 }
 // Limited cooperative fallback for browsers without Workers.
 const table=Uint32Array.from({length:256},(_,value)=>{for(let bit=0;bit<8;bit++)value=(value>>>1)^((value&1)?0xedb88320:0);return value})
 let crc=-1
 for await(const chunk of blob.stream()){
  signal.throwIfAborted()
  for(const byte of chunk)crc=table[(crc^byte)&255]^(crc>>>8)
  await new Promise(resolve=>setTimeout(resolve,0))
 }
 return (~crc)>>>0
}
