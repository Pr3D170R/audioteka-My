"""Reproduce the contextual preparation of chapter 801; other chapters stay unreviewed."""
import json,re,sys
from pathlib import Path
R=Path(__file__).resolve().parent
sys.path.insert(0,str(R.parent/'textprep'))
from pipeline import paragraphs,prepare,digest
from yo import YoRestorer
f=R/'801';source=(f/'source.txt').read_text();lex=json.loads((f/'lexicon.json').read_text());plan={'chapter':801,'source_sha256':digest(source),'review_status':'reviewed','paragraphs':{}}
replacements={'согреть его сердце':'согреть её сердце','не встречали кого-либо сопротивления':'не встречали какого-либо сопротивления','была бы быстро ликвидированы':'была бы быстро ликвидирована','31 августа':'тридцать первого августа','6 сентября':'шестого сентября','0:00 1 сентября':'ноль часов первого сентября','1 сентября':'первого сентября','у 301 команды':'у команды «Триста один»','Этим 14218 командам':'Этим четырнадцати тысячам двумстам восемнадцати командам','14218':'четырнадцать тысяч двести восемнадцать','на 1000 больше':'на тысячу больше','всего 40':'всего сорок','Эти 40':'Эти сорок','рейтинг 10':'рейтинг десять'}
yo=YoRestorer()
for i,row in enumerate(paragraphs(source)):
 raw=row['text'];text=raw;note={}
 for old,new in replacements.items():text=text.replace(old,new)
 if text!=raw:note['edits']=[{'from':raw,'to':text,'reason':'Контекстная правка согласования/местоимения и проверенное раскрытие числительных'}]
 # This chapter contains narrated quoted words, not enacted direct speech.
 if '«' in text or '»' in text:note['segments']=[{'start':0,'end':len(text),'role':'n','kind':'narration'}]
 protected=[]
 for phrase in [x['from'] for x in lex['rules'] if x.get('kind')=='legacy-name']+lex['yo'].get('reviewed_preserve_phrases',[]):
  protected.extend((m.start(),m.end()) for m in re.finditer(r'(?<!\w)'+re.escape(phrase)+r'(?!\w)',text))
 _,_,issues=yo.restore(text,protected=protected);decisions=[]
 for issue in issues:
  word=issue['from'];to=word
  if i in [8,9,14,26] and word.lower()=='все':to=word.replace('е','ё')
  assert word.lower() in ['все','тем','чем'],(i,issue)
  decisions.append({'start':issue['start'],'from':word,'to':to,'reason':'Контекст главы 801: всё ещё/больше/же; все люди/составы/матчи; союз чем; тем не менее'})
 note['yo_decisions']=decisions;plan['paragraphs'][row['id']]=note
result=prepare(source,plan,lex)
for name,data in [('plan.json',plan),('prepared.json',result)]: (f/name).write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n')
print(result['stats'])
