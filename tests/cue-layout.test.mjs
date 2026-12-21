import {test} from 'node:test'
import assert from 'node:assert/strict'
import {readFileSync,readdirSync} from 'node:fs'
const source=readFileSync(new URL('../cue-layout.js',import.meta.url),'utf8')
const {splitCaptionCues}=await import('data:text/javascript,'+encodeURIComponent(source))
const words=text=>text.match(/\S+/gu)||[]
const layout={width:28,maxLines:2,maxWords:12,measure:text=>text.length}

test('long cues split inside their original interval without changing words or source data',()=>{
 const rows=[[5,'Первая длинная реплика '.repeat(30).trim()],[65,'Конец.']]
 const snapshot=JSON.stringify(rows),result=splitCaptionCues(rows,70,layout)
 assert.ok(result.length>5)
 assert.deepEqual(words(result.map(r=>r[1]).join(' ')),words(rows.map(r=>r[1]).join(' ')))
 assert.equal(result[0][0],5);assert.deepEqual(result.at(-1),rows.at(-1))
 assert.ok(result.slice(0,-1).every(r=>r[0]>=5&&r[0]<65))
 assert.equal(JSON.stringify(rows),snapshot)
 assert.ok(result.every(r=>words(r[1]).length<=12))
})
test('the last cue uses the chapter end and short cues retain their original marks',()=>{
 const rows=[[0,'Начало.'],[10,'Очень длинная последняя реплика. '.repeat(20).trim()]]
 const result=splitCaptionCues(rows,90,layout)
 assert.deepEqual(result[0],rows[0]);assert.equal(result[1][0],10)
 assert.ok(result.at(-1)[0]>60&&result.at(-1)[0]<90)
})
test('a narrower screen changes display grouping, not the words or time range',()=>{
 const rows=[[0,'Это достаточно длинная реплика для проверки ориентации экрана. '.repeat(6).trim()]]
 const wide=splitCaptionCues(rows,60,{...layout,width:80})
 const narrow=splitCaptionCues(rows,60,{...layout,width:15,maxLines:1})
 assert.ok(narrow.length>wide.length)
 assert.deepEqual(words(narrow.map(r=>r[1]).join(' ')),words(wide.map(r=>r[1]).join(' ')))
 assert.equal(narrow[0][0],0);assert.ok(narrow.at(-1)[0]<60)
})
test('all published cue files preserve content and timing boundaries at phone and desktop sizes',()=>{
 const catalog=JSON.parse(readFileSync(new URL('../static-catalog.json',import.meta.url)))
 const directory=new URL('../public/cues/',import.meta.url)
 const files=readdirSync(directory).filter(name=>name.endsWith('.json'))
 assert.equal(files.length,catalog.filter(row=>row.cues).length)
 for(const name of files){
  const rows=JSON.parse(readFileSync(new URL(name,directory))),duration=catalog.find(row=>row.number===Number(name.split('.')[0])).duration
  for(const width of [22,30,80]){
   const display=splitCaptionCues(rows,duration,{...layout,width})
   assert.deepEqual(words(display.map(r=>r[1]).join(' ')),words(rows.map(r=>r[1]).join(' ')),name)
   assert.ok(display.every((row,i)=>Number.isFinite(row[0])&&row[0]>=0&&(!i||row[0]>=display[i-1][0])),name)
   for(const [time] of rows)assert.ok(display.some(row=>row[0]===time),name)
   assert.ok(display.at(-1)[0]<duration,name)
  }
 }
})
