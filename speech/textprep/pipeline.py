"""Auditable chapter preparation; source text, display and pronunciation stay separate."""
import argparse,hashlib,json,re,unicodedata
from collections import Counter
from pathlib import Path

def digest(value):
 return hashlib.sha256(value.encode('utf-8')).hexdigest()

def paragraphs(text):
 counts=Counter();result=[]
 for line in text.splitlines():
  if not line.strip():continue
  counts[line]+=1
  result.append({'id':f'p-{digest(line)[:16]}-{counts[line]}','text':line})
 return result

def replace_once(text,rules):
 """Longest whole phrases, one pass: a replacement cannot trigger another rule."""
 if not rules:return text,[]
 by_text={r['from']:r for r in rules}
 if len(by_text)!=len(rules):raise ValueError('Duplicate pronunciation rules')
 pattern=re.compile(r'(?<![\w+])(?:'+'|'.join(re.escape(x) for x in sorted(by_text,key=len,reverse=True))+r')(?![\w+])')
 changes=[]
 def apply(match):
  rule=by_text[match[0]];changes.append({'rule':rule['id'],'from':match[0],'to':rule['to'],'start':match.start(),'end':match.end()})
  return rule['to']
 return pattern.sub(apply,text),changes

def spans(text,speakers):
 """Return a complete partition of the source, including structural punctuation."""
 direct=re.match(r'^\s*[—–-]\s*',text)
 embedded=re.search(r':\s*[—–-]\s+',text) if not direct else None
 if not direct and not embedded:
  if '«' in text or '»' in text:raise ValueError('Quoted text needs explicit review and segmentation')
  if speakers:raise ValueError('Speaker annotation on a paragraph without direct speech')
  return [{'start':0,'end':len(text),'role':'n','display':text,'kind':'narration'}]
 if not speakers or any(not isinstance(r,str) or r in ['?','UNASSIGNED'] for r in speakers):raise ValueError('Direct speech requires a reviewed speaker annotation')
 result=[];start=0;content_start=direct.end() if direct else embedded.end()
 if embedded:
  result.append({'start':0,'end':content_start,'role':'n','display':text[:embedded.start()].rstrip()+':','kind':'narration'})
  start=content_start
 boundaries=list(re.finditer(r'(?<=[.,?!…:»])\s+[—–-]\s+',text[content_start:]))
 cuts=[content_start+m.start() for m in boundaries]+[len(text)]
 segment_start=start;display_start=content_start;speech_no=0
 for i,end in enumerate(cuts):
  role='n' if i%2 else speakers[min(speech_no,len(speakers)-1)]
  if i%2==0:speech_no+=1
  visible=text[display_start:end].strip()
  if not visible:raise ValueError('Empty direct-speech fragment')
  result.append({'start':segment_start,'end':end,'role':role,'display':visible,'kind':'narration' if i%2 else 'speech'})
  if i<len(boundaries):
   segment_start=end;display_start=content_start+boundaries[i].end()
 if len(speakers)>speech_no:raise ValueError('Unused per-utterance speaker overrides')
 cursor=0
 for part in result:
  if part['start']!=cursor or part['end']<=cursor:raise ValueError('Source coverage gap')
  cursor=part['end']
 if cursor!=len(text):raise ValueError('Incomplete paragraph coverage')
 return result

def reviewed_spans(text,manual):
 """Explicit partition for thoughts, quoted narration and unusual punctuation."""
 result=[];cursor=0
 for item in manual:
  start,end=item['start'],item['end'];role=item['role'];kind=item['kind']
  if start!=cursor or not isinstance(end,int) or end<=start or end>len(text):raise ValueError('Manual segmentation has gaps or overlaps')
  if not isinstance(role,str) or not role or kind not in ['speech','narration']:raise ValueError('Invalid manual speaker or kind')
  if (role=='n')!=(kind=='narration'):raise ValueError('Manual speaker and fragment kind disagree')
  visible=re.sub(r'^\s*[—–-]\s*','',text[start:end]).strip()
  result.append({'start':start,'end':end,'role':role,'kind':kind,'display':visible});cursor=end
 if cursor!=len(text):raise ValueError('Manual segmentation does not cover the paragraph')
 return result

def validate_tts(text):
 if re.search(r'[A-Za-z\u3400-\u9fff\d]',text):raise ValueError('Unreviewed number or abbreviation: '+text)
 if re.search(r'\+[^аеёиоуыэюяАЕЁИОУЫЭЮЯ]',text):raise ValueError('Accent must precede a vowel')
 for word in re.findall(r'[а-яёА-ЯЁ+]+',text):
  if word.count('+')>1:raise ValueError('More than one primary stress in a word: '+word)


def speech(text,rules):
 text=unicodedata.normalize('NFC',text).replace('\u00ad','')
 text,changes=replace_once(text,rules)
 # Contextual ordinal inflection is supported only for reviewed level constructions.
 cases={'уровень':'n','уровня':'g','уровней':'g','уровнем':'i','уровне':'p','уровню':'d'}
 def level(m):
  from num2words import num2words
  return num2words(int(m[1]),lang='ru',to='ordinal',case=cases[m[2]])+' '+m[2]
 text=re.sub(r'\b(\d+)\s+(уровень|уровня|уровней|уровнем|уровне|уровню)\b',level,text)
 text=' '.join(text.replace('«','').replace('»','').replace('…','...').split())
 validate_tts(text)
 if text and text[-1] not in '.!?…,:;':text+='.'
 return text,changes

def prepare(source,plan,lexicon,allow_unresolved_yo=False):
 rows=paragraphs(source)
 if digest(source)!=plan['source_sha256']:raise ValueError('Source changed: review annotations before preparing again')
 known={x['id'] for x in rows};annotations=plan.get('paragraphs',{})
 if set(annotations)-known:raise ValueError('Unknown paragraph annotations')
 segments=[];editorial=[];pronunciations=[];review=[];yo_changes=[];yo_issues=[]
 restorer=None
 if lexicon.get('yo',{}).get('enabled'):
  from yo import YoRestorer
  restorer=YoRestorer()
 for index,row in enumerate(rows):
  note=annotations.get(row['id'],{});raw=row['text'];corrected=raw
  if not .5<=note.get('rate',1.0)<=1.5 or not 0<=note.get('pause_ms',230)<=2000:raise ValueError('Invalid rate or pause')
  for edit in note.get('edits',[]):
   if corrected.count(edit['from'])!=1:raise ValueError('Editorial edit must match exactly once: '+row['id'])
   corrected=corrected.replace(edit['from'],edit['to'],1)
   editorial.append({'paragraph':index,'id':row['id'],**edit})
  if restorer:
   protected=[]
   phrases=[r['from'] for r in lexicon['rules'] if r.get('kind')=='legacy-name']+lexicon.get('yo',{}).get('reviewed_preserve_phrases',[])
   for phrase in phrases:
    protected.extend((m.start(),m.end()) for m in re.finditer(r'(?<![\w])'+re.escape(phrase)+r'(?![\w])',corrected))
   corrected,changes,issues=restorer.restore(corrected,note.get('yo_decisions',[]),protected)
   yo_changes.extend({'paragraph_id':row['id'],'paragraph':index,**x} for x in changes)
   yo_issues.extend({'paragraph_id':row['id'],'paragraph':index,**x} for x in issues)
  # Spans refer to corrected source; the original is independently preserved.
  parts=reviewed_spans(corrected,note['segments']) if 'segments' in note else spans(corrected,note.get('speakers',[]))
  row.update({'index':index,'corrected':corrected})
  for number,part in enumerate(parts):
   visible=part['display'];spoken_input=visible
   if index==0:
    from num2words import num2words
    m=re.match(r'^Глава\s+(\d+)\.\s*(.*)',visible)
    if not m:raise ValueError('Chapter heading is missing')
    spoken_input='Глава '+num2words(int(m[1]),lang='ru',to='ordinal',gender='f')+'. '+m[2]
   spoken,changes=speech(spoken_input,lexicon['rules'])
   sid=f'{row["id"]}-{number}'
   pronunciations.extend({'segment':sid,**x} for x in changes)
   segments.append({'id':sid,'paragraph_id':row['id'],'paragraph':index,**part,'tts':spoken,'rate':note.get('rate',1.0),'pause_ms':note.get('pause_ms',230),'intent':note.get('intent','neutral')})
   if re.search(r'[«»]',visible):review.append({'segment':sid,'issue':'Quoted wording: speaker attribution requires review'})
 for rule in lexicon['rules']:
  if not rule.get('verified',False) and any(x['rule']==rule['id'] for x in pronunciations):review.append({'rule':rule['id'],'issue':'Pronunciation retained from previous chapters; no new dictionary confirmation'})
 if yo_issues and not allow_unresolved_yo:raise ValueError(f'Unresolved е/ё cases: {len(yo_issues)}. Prepare a review draft with --allow-unresolved-yo.')
 return {'schema':1,'ready':not yo_issues,'yo':{'checked':bool(restorer) and not yo_issues,'dictionary':restorer.dictionary if restorer else None,'changes':yo_changes,'issues':yo_issues},'chapter':plan['chapter'],'source_sha256':digest(source),'plan_sha256':digest(json.dumps(plan,sort_keys=True,ensure_ascii=False)),'lexicon_sha256':digest(json.dumps(lexicon,sort_keys=True,ensure_ascii=False)),'paragraphs':rows,'segments':segments,'editorial':editorial,'pronunciations':pronunciations,'review':review,'stats':{'paragraphs':len(rows),'segments':len(segments),'editorial_edits':len(editorial),'pronunciation_changes':len(pronunciations)}}

def main():
 p=argparse.ArgumentParser(description=__doc__);p.add_argument('source',type=Path);p.add_argument('--plan',type=Path,required=True);p.add_argument('--lexicon',type=Path,required=True);p.add_argument('--output',type=Path,required=True);p.add_argument('--allow-unresolved-yo',action='store_true');a=p.parse_args()
 data=prepare(a.source.read_text(),json.loads(a.plan.read_text()),json.loads(a.lexicon.read_text()),a.allow_unresolved_yo)
 a.output.parent.mkdir(parents=True,exist_ok=True);a.output.write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n');print(json.dumps(data['stats']))
if __name__=='__main__':main()
