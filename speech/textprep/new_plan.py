"""Create a review template for another chapter; speaker placeholders block synthesis."""
import argparse,json,re
from pathlib import Path
from pipeline import paragraphs,digest
p=argparse.ArgumentParser(description=__doc__);p.add_argument('source',type=Path);p.add_argument('--output',type=Path,required=True);a=p.parse_args();source=a.source.read_text();rows=paragraphs(source)
heading=re.match(r'Глава\s+(\d+)\.',rows[0]['text']) if rows else None
if not heading:raise ValueError('Source must start with a chapter heading')
notes={}
for row in rows:
 if re.match(r'^\s*[—–-]',row['text']) or re.search(r':\s*[—–-]\s+',row['text']):notes[row['id']]={'speakers':['?'],'context':row['text'],'edits':[],'yo_decisions':[]}
 elif '«' in row['text'] or '»' in row['text']:notes[row['id']]={'needs_manual_segmentation':True,'context':row['text']}
plan={'chapter':int(heading[1]),'source_sha256':digest(source),'review_status':'unreviewed','paragraphs':notes};a.output.parent.mkdir(parents=True,exist_ok=True);a.output.write_text(json.dumps(plan,ensure_ascii=False,indent=2)+'\n');print('Created review template; paragraphs requiring attribution:',len(notes))
