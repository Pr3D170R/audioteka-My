"""Measure every published display cue with the real typography in Chromium."""
import argparse,json,shutil,re
from pathlib import Path
from playwright.sync_api import sync_playwright
ROOT=Path(__file__).resolve().parents[1]
def main():
 p=argparse.ArgumentParser(description=__doc__);p.add_argument('--output',type=Path);a=p.parse_args()
 catalog=json.loads((ROOT/'static-catalog.json').read_text());data=[{'number':r['number'],'duration':r['duration'],'rows':json.loads((ROOT/'public'/r['cues'].lstrip('/')).read_text())} for r in catalog if r['cues']]
 style=re.search(r'<style>(.*?)</style>',(ROOT/'public/index.html').read_text(),re.S).group(1);prompter=(ROOT/'prompter.js').read_text();measure=prompter[prompter.index('function captionLayout()'):prompter.index('function layoutText(')]
 helper=(ROOT/'cue-layout.js').read_text().replace('export ','')
 reports=[]
 with sync_playwright() as pw:
  browser=pw.chromium.launch(executable_path=shutil.which('chromium'),args=['--no-sandbox','--disable-dev-shm-usage'])
  page=browser.new_page()
  page.set_content('<style>'+style+'</style><main><article><div id="textPanel"><div id="textLines"></div></div></article><section></section></main>')
  page.add_script_tag(content="const textPanel=document.querySelector('#textPanel'),textLines=document.querySelector('#textLines');"+helper+measure)
  for width,height,font in [(320,640,0),(353,809,0),(390,844,0),(768,1024,0),(1365,900,0),(320,640,36)]:
   page.set_viewport_size({'width':width,'height':height})
   page.evaluate("size=>{document.querySelector('#fontOverride')?.remove();if(size){const style=document.createElement('style');style.id='fontOverride';style.textContent='#textLines p{font-size:'+size+'px!important;line-height:1.38!important}';document.head.append(style)}}",font)
   result=page.evaluate('''chapters=>{
    const layout=captionLayout(),failures=[];let total=0,maxHeight=0,maxChapter=0,minContext=Infinity;
    for(const chapter of chapters){
     const rows=splitCaptionCues(chapter.rows,chapter.duration,layout),heights=[];
     // Match the player's bounded DOM. Fitting one exceptional word must not
     // repeatedly reflow thousands of unrelated rows in the audit fixture.
     for(let start=0;start<rows.length;start+=11){
      const fragment=document.createDocumentFragment();
      for(const row of rows.slice(start,start+11)){const p=document.createElement('p');p.textContent=row[1];fragment.append(p)}
      textLines.replaceChildren(fragment);
      for(const line of textLines.children)fitCaptionLine(line,textPanel.clientHeight/3);
      heights.push(...Array.from(textLines.children,p=>p.offsetHeight));
     }
     for(let i=0;i<heights.length;i++){const h=heights[i];if(h>maxHeight){maxHeight=h;maxChapter=chapter.number}if(h>textPanel.clientHeight-32)failures.push({chapter:chapter.number,height:h});for(const neighbor of [heights[i-1],heights[i+1]])if(neighbor!==undefined){const visible=Math.max(0,Math.min(neighbor*.88,(textPanel.clientHeight-h)/2-neighbor*.06));minContext=Math.min(minContext,visible);if(visible<=8)failures.push({chapter:chapter.number,context_pixels:visible})}}
     const words=rows=>rows.map(r=>r[1]).join(' ').match(/\\S+/gu)||[];
     if(JSON.stringify(words(rows))!==JSON.stringify(words(chapter.rows)))throw Error('Text changed in '+chapter.number);
     total+=rows.length;
    }
    textLines.replaceChildren();return {chapters:chapters.length,total_rows:total,max_height:maxHeight,max_chapter:maxChapter,min_neighbor_visible:minContext,text_width:layout.width,panel_height:textPanel.clientHeight,failures};
   }''',data)
   result.update(width=width,height=height,font_override=font or None);reports.append(result)
   print(json.dumps({k:v for k,v in result.items() if k!='failures'},ensure_ascii=False),flush=True)
   if result['failures']:raise AssertionError(result['failures'][:8])
  browser.close()
 report={'scenarios':reports,'source_chapters':len(data),'source_rows':sum(len(d['rows']) for d in data),'oversized_source_chapters':sum(any(len(t)>120 for _,t in d['rows']) for d in data),'checks':['all source words retained','all rows fit and at least 8px of each existing neighbor remains visible after centering','real font and CSS at five viewport sizes and doubled phone text']}
 if a.output:a.output.parent.mkdir(parents=True,exist_ok=True);a.output.write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n')
if __name__=='__main__':main()
