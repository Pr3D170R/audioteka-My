const archiveDialog=$('zipDialog')
const first=$('zipFrom'),last=$('zipTo')
let zipJob=null
$('archive').hidden=false
function archiveSize(j){
 return playSaved(j)?saved.get(keyFor(j)):sizes[j]
}
function selectedFiles(){
 return numbers.map((_,j)=>j).filter(j=>allowed(j)&&j>=+first.value&&j<=+last.value)
}
function describeZip(){
 if(+last.value<+first.value)last.value=first.value
 const selected=selectedFiles()
 const bytes=selected.reduce((sum,j)=>sum+archiveSize(j),0)
 $('zipInfo').textContent='Глав в архиве · '+selected.length+'  /  '+(bytes/1e6).toFixed(1)+' МБ'
 $('zipSave').disabled=!selected.length||bytes>4294000000||selected.length>65535
 if($('zipSave').disabled)$('zipInfo').textContent='Выберите меньший диапазон.'
}
first.onchange=describeZip
last.onchange=()=>{if(+last.value<+first.value)first.value=last.value;describeZip()}
$('archive').onclick=()=>{
 first.replaceChildren()
 last.replaceChildren()
 numbers.forEach((number,j)=>{
  if(allowed(j)){
   first.add(new Option(number,j))
   last.add(new Option(number,j))
  }
 })
 if(allowed(i))first.value=i
 last.value=first.value
 describeZip()
 archiveDialog.showModal()
}
$('zipCancel').onclick=()=>archiveDialog.close()
archiveDialog.onclose=()=>zipJob?.abort()
function zipRecord(length,fields){
 const view=new DataView(new ArrayBuffer(length))
 for(const [offset,width,value] of fields)view['setUint'+width](offset,value,true)
 return view.buffer
}
async function createZip(indices,signal,write){
 const crcTable=Uint32Array.from({length:256},(_,value)=>{
  for(let bit=0;bit<8;bit++)value=(value>>>1)^((value&1)?0xedb88320:0)
  return value
 })
 let position=0
 const directory=[]
 for(const [index,j] of indices.entries()){
  signal.throwIfAborted()
  $('zipInfo').textContent='Глава '+numbers[j]+' · '+(index+1)+' из '+indices.length
  const cached=playSaved(j)&&await cache.match(keyFor(j))
  const expected=cached?saved.get(keyFor(j)):sizes[j]
  const response=cached||await fetch(file(j),{signal,cache:'no-store'})
  if(response.status!==200)throw Error()
  const blob=await response.blob()
  if(blob.size!==expected)throw Error()
  let crc=-1
  for(const byte of new Uint8Array(await blob.arrayBuffer()))crc=crcTable[(crc^byte)&255]^(crc>>>8)
  const name=new TextEncoder().encode(numbers[j]+'.mp3')
  // ZIP Store. Both headers share version, date, checksum, sizes and filename length.
  const common=[[4,16,20],[12,16,33],[14,32,~crc],[18,32,blob.size],[22,32,blob.size],[26,16,name.length]]
  const header=zipRecord(30,[[0,32,0x04034b50],...common])
  directory.push(zipRecord(46,[[0,32,0x02014b50],[4,16,20],...common.map(([offset,width,value])=>[offset+2,width,value]),[42,32,position]]),name)
  signal.throwIfAborted()
  await write(new Blob([header,name,blob]))
  position+=30+name.length+blob.size
 }
 const listing=new Blob(directory)
 const end=zipRecord(22,[[0,32,0x06054b50],[8,16,indices.length],[10,16,indices.length],[12,32,listing.size],[16,32,position]])
 await write(new Blob([listing,end]))
}
$('zipForm').onsubmit=async event=>{
 event.preventDefault()
 if(zipJob)return
 const indices=selectedFiles()
 const filename=current.title.replace(/[\\/:*?"<>|]/g,'-')+' '+numbers[indices[0]]+'-'+numbers[indices.at(-1)]+'.zip'
 zipJob=new AbortController()
 const {signal}=zipJob
 first.disabled=last.disabled=$('zipSave').disabled=true
 const parts=[]
 let stream
 try{
  if(window.showSaveFilePicker){
   const handle=await showSaveFilePicker({suggestedName:filename,types:[{description:'ZIP',accept:{'application/zip':['.zip']}}]})
   stream=await handle.createWritable()
  }
  await createZip(indices,signal,part=>stream?stream.write(part):parts.push(part))
  signal.throwIfAborted()
  if(stream)await stream.close()
  else{
   const link=document.createElement('a')
   link.href=URL.createObjectURL(new Blob(parts,{type:'application/zip'}))
   link.download=filename
   document.body.append(link)
   link.click()
   link.remove()
   setTimeout(()=>URL.revokeObjectURL(link.href),120000)
  }
  archiveDialog.close()
 }catch(error){
  if(stream)await stream.abort().catch(()=>{})
  if(error.name==='AbortError')describeZip()
  else $('zipInfo').textContent='Не удалось собрать архив. Проверьте подключение и свободное место.'
 }finally{
  first.disabled=last.disabled=$('zipSave').disabled=false
  zipJob=null
 }
}
