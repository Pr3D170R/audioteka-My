function createSnapshotScheduler(write,delay=1000){
 let timer=null
 return immediate=>{
  if(immediate){if(timer!==null)clearTimeout(timer);timer=null;write();return}
  if(timer===null)timer=setTimeout(()=>{timer=null;write()},delay)
 }
}
