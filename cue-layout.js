// Display-only splitting: original cue times/text remain unchanged in offline storage.
// Sub-line times are estimated inside each original cue, not word alignment.
export function splitCaptionCues(rows,duration,{width,maxLines=2,maxWords=12,measure}){
 const result=[]
 for(let index=0;index<rows.length;index++){
  const [start,text]=rows[index],words=text.match(/\S+/gu)||[]
  if(!words.length){result.push([start,text]);continue}
  const groups=[]
  let group=[],line='',lines=1
  const flush=()=>{if(group.length)groups.push(group);group=[];line='';lines=1}
  for(const word of words){
   const candidate=line?line+' '+word:word
   const wraps=!!line&&measure(candidate)>width
   if(group.length&&(group.length>=maxWords||wraps&&lines>=maxLines))flush()
   if(line&&wraps){lines++;line=word}else line=line?line+' '+word:word
   group.push(word)
  }
  flush()
  if(groups.length===1){result.push(rows[index]);continue}
  const end=Math.max(start,rows[index+1]?.[0]??duration)
  const weight=word=>Array.from(word).length
  const total=words.reduce((sum,word)=>sum+weight(word),0)
  let consumed=0
  for(const part of groups){
   result.push([start+(end-start)*consumed/total,part.join(' ')])
   consumed+=part.reduce((sum,word)=>sum+weight(word),0)
  }
 }
 return result
}

// A single unbroken word (for example long hyphenated laughter) cannot be
// split into word groups. Fit that exceptional block without truncating it.
export function fitCaptionLine(line,maxHeight){
 if(line.offsetHeight<=maxHeight)return false
 const size=parseFloat(getComputedStyle(line).fontSize)
 let low=1,high=size
 while(high-low>.25){
  const middle=(low+high)/2
  line.style.setProperty('font-size',middle+'px','important')
  if(line.offsetHeight<=maxHeight)low=middle
  else high=middle
 }
 line.style.setProperty('font-size',low+'px','important')
 return true
}
