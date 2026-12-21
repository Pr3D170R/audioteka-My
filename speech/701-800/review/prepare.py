import json,re,sys,copy
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'textprep'))
from pipeline import paragraphs,digest,prepare
from performance import template,validate
from yo import YoRestorer
from num2words import num2words
ROOT=Path(__file__).resolve().parents[1];WORK=Path(__file__).resolve().parent;scan=json.loads((WORK/'speaker-scan.json').read_text());manual=json.loads((WORK/'manual-roles.json').read_text()) if (WORK/'manual-roles.json').exists() else {}
restorer=YoRestorer();issues=[];errors=[]
context_data=json.loads((WORK/'context-decisions.json').read_text());context_choices={r['key']:r for r in context_data['decisions']}
protected=json.loads((WORK/'protected.json').read_text()) if (WORK/'protected.json').exists() else []
# Constructions whose spelling is determined by their grammatical function.
def yo_choice(text,item):
 word=item['from'];w=word.lower();a=item['start'];b=item['end'];before=text[max(0,a-35):a].lower();after=text[b:b+35].lower()
 if item['kind']=='unknown-word':return None
 if w in ['все','всем']:return None
 reason='Контекстное правило, исходная орфография сохранена'
 if w in ['тем','перед','самое','лет','недалеко','умел','отеле','тему','небом','сплетен']:return word,reason
 if w in ['все','всем']:
  if w=='все' and re.match(r'\s+(ещ[её]|равно|время|это\b|так же|больше|меньше|дальше|лучше|хуже|сильнее)',after):return word.replace('е','ё'), 'Наречное/собирательное всё в данном сочетании'
  if w=='всем' and re.search(r'\b(?:во|обо)\s+$',before):return word.replace('е','ё'),'Предложный падеж всём'
  # Plural quantifier before a plural noun/adjective; manual unresolved otherwise.
  if w=='все' and re.match(r'\s+(?:эти|они|мы|вы|остальные|другие|игроки|команды|персонажи|ребята|люди|гильдии|члены|квесты|его люди|были|знали|понимали|смотрели|посмотрели|вещи|вопросы|слова|свои|собравшиеся|деньги|навыки|материалы|присутствующие|принялись|тут же|обернулись|начали|увидели|услышали|поняли|могли|остались|замерли|разом|дружно|сразу|заметили|предметы|прочие|части|участники|про-игроки|боссы|четыре|три|две|пять|шесть|семь|восемь|девять|десять)\b',after):return word, 'Множественное число, не всё'
  if w=='всем' and re.search(r'(?:за|нам|им|вам)\s+$',before):return word,'Дательный/творительный падеж всем'
 if w=='чем' and before.rstrip().endswith('прежде'):return word,'Союз прежде чем, не предложное чём'
 if w in ['чем','узнаешь','узнает','берет','осел','стекла','все','всем']:return None
 return None

special={'ctrl+F':'клавиш контрол эф','19:30':'девятнадцать тридцать','1%':'один процент','с 5000 очками':'с пятью тысячами очков','в 1.67 раз':'в одну целую шестьдесят семь сотых раза','два 65, один 60 и один 55':'два шестьдесят пятого уровня, один шестидесятого и один пятьдесят пятого','2/3':'две трети','24/7':'круглосуточно','1/5':'одной пятой','1/6':'одной шестой','7.5:2':'семь с половиной — два','10.5:2.5':'десять с половиной — два с половиной','2-0':'два — ноль','4:37':'четыре часа тридцать семь минут','со 100% вероятностью':'со стопроцентной вероятностью'}
def expand_numbers(text,heading=False):
 text=re.sub(r'(?<=\d)[ \u00a0\u202f]+(?=\d{3}(?:\D|$))','',text)
 text=text.replace('№','номер ')
 text=re.sub(r'со?\s+100\s*%\s+шансом','со стопроцентным шансом',text,flags=re.I)
 text=re.sub(r'со?\s+100\s*%\s+вероятностью','со стопроцентной вероятностью',text,flags=re.I)
 text=re.sub(r'100\s*%\s+шанса','стопроцентного шанса',text)
 def unit(raw,one,few,many):
  value=float(raw.replace(',','.'))
  if value!=int(value):return few
  n=int(value)
  return many if 11<=n%100<=14 else one if n%10==1 else few if n%10 in [2,3,4] else many
 text=re.sub(r'(\d+(?:[.,]\d+)?)\s*%',lambda m:m[1]+' '+unit(m[1],'процент','процента','процентов'),text)
 text=re.sub(r'(\d+(?:[.,]\d+)?)\s*кг\b',lambda m:m[1]+' '+unit(m[1],'килограмм','килограмма','килограммов'),text)
 text=re.sub(r'(\d+(?:[.,]\d+)?)\s*см\b',lambda m:m[1]+' '+unit(m[1],'сантиметр','сантиметра','сантиметров'),text)
 text=re.sub(r'\b([0-2]?\d):([0-5]\d)\b',lambda m:num2words(int(m[1]),lang='ru')+' '+('ноль ноль' if m[2]=='00' else 'ноль '+num2words(int(m[2]),lang='ru') if int(m[2])<10 else num2words(int(m[2]),lang='ru')),text)
 text=re.sub(r'\b(из|от|до|с)\s+(\d+)\s*[-–—]\s*(\d+)',lambda m:m[1]+' '+num2words(int(m[2]),lang='ru',case='g')+' — '+num2words(int(m[3]),lang='ru',case='g'),text)
 text=re.sub(r'(\d+) и (\d+) уровней',lambda m:num2words(int(m[1]),lang='ru',to='ordinal',case='g')+' и '+num2words(int(m[2]),lang='ru',to='ordinal',case='g')+' уровней',text)
 for old,new in sorted(special.items(),key=lambda x:-len(x[0])):text=text.replace(old,new)
 text=re.sub(r'на (\d+) и (\d+) местах',lambda m:'на '+num2words(int(m[1]),lang='ru',to='ordinal',case='p')+' и '+num2words(int(m[2]),lang='ru',to='ordinal',case='p')+' местах',text)
 def sub(m):
  raw=m[0];after=text[m.end():m.end()+45];before=text[max(0,m.start()-40):m.start()].lower();value=float(raw) if '.' in raw or ',' in raw else int(raw);n=int(value)
  if heading and m.start()==6:return raw
  if re.match(r'\s+эпизод\b',after):return num2words(n,lang='ru',to='ordinal')
  if re.match(r'\s*уровней\b',after) and re.search(r'(?:всего|на)\s*$',before):return num2words(n,lang='ru')
  if re.match(r'\s*уров',after):
   noun=re.match(r'\s*(уров\w+)',after)[1];case={'уровень':'n','уровня':'g','уровней':'g','уровнем':'i','уровне':'p','уровню':'d'}.get(noun)
   if not case:raise ValueError('Unknown level inflection: '+after)
   return num2words(n,lang='ru',to='ordinal',case=case)
  if re.match(r'\s+команд',after) and n==301:
   case='i' if after.lstrip().startswith('командой') else 'g' if after.lstrip().startswith('команды') else 'n'
   return num2words(n,lang='ru',to='ordinal',gender='f',case=case)
  if re.match(r'\s+мест(?:о|е|а|ах)\b',after):
   case='p' if after.lstrip().startswith(('месте','местах')) else 'g' if re.search(r'\bс\s*$',before) else 'n'
   return num2words(n,lang='ru',to='ordinal',gender='n',case=case)
  if re.match(r'\s+(?:июня|июля|августа|сентября)\b',after,re.I):return num2words(n,lang='ru',to='ordinal',case='g')
  if value!=n:
   if raw.endswith('.5'):return num2words(n,lang='ru')+' с половиной'
   if raw=='0.15':return 'ноль целых пятнадцать сотых'
   return num2words(value,lang='ru')
  case='n';gender='m'
  if re.match(r'\s*(?:миллионами|очками)',after):case='i'
  elif re.match(r'\s*(?:миллионах)',after):case='p'
  elif re.search(r'(?:в течение|на протяжении|из прежних|\bпосле|\bбез|\bдля|\bпротив|\bсреди|\bболее|\bменее|\bдо|\bиз|\bот|\bс|\bнасчёт|\bвсех|\bменьше|\bбольше|\bпорядка|\bоколо|в районе|радиусе|осталось от)\s*$',before):case='g'
  if re.match(r'\s+(?:игроками|бутылками|командами|классами|метрами)\b',after):case='i'
  elif re.match(r'\s+(?:игрокам|командам|классам)\b',after):case='d'
  if re.match(r'\s+(?:вещь|вещи|минут[ауые]|групп[ауы]|команд[ау])\b',after):gender='f'
  if 1000<=n<2000 and case=='n' and re.search(r'(?:имел[аи]?|получить|получили|заработать)[^.!?;]{0,45}$',before):case='a'
  spoken=num2words(n,lang='ru',case=case,gender=gender)
  if 1000<=n<2000:spoken=re.sub(r'^(?:одна|одну|одной)\s+','',spoken)
  return spoken
 text=re.sub(r'\d+(?:[.,]\d+)?',sub,text)
 text=text.replace('%',' процентов').replace('$',' долларов').replace('=',' равно ').replace('+',' плюс ')
 return text

for n in map(int,sys.argv[1:]):
 folder=ROOT/str(n);source=(folder/'source.txt').read_text();assert digest(source)==context_data['source_sha256'][str(n)],'Source changed after contextual review';rows=paragraphs(source);lex=json.loads((ROOT.parent/'632-700/634/lexicon.json').read_text());lex['yo']['reviewed_preserve_phrases']+=protected
 lex['rules']=[r for r in lex['rules'] if not re.search(r'\d',r['from'])]
 # Additional accepted spellings; spoken stress is explicit for points, not eyeglasses.
 extra={'PR':'пиар','ID':'ай ди','над i':'над и','z-колебания':'зет-колебания','N-образной':'эн-образной','武':'у','Линь Цзиньгуань':'Линь Цзиньгу+ань','Линь Цзиньгуаня':'Линь Цзиньгу+аня','Линь Цзиньгуанем':'Линь Цзиньгу+анем','Линь Цзиньгуаню':'Линь Цзиньгу+аню','Линь Цзиньгуане':'Линь Цзиньгу+ане','Чжан Синьцзе':'Чжан Синьцз+е','Чжана Синьцзе':'Чжана Синьцз+е','Чжаном Синьцзе':'Чжаном Синьцз+е','Чжану Синьцзе':'Чжану Синьцз+е','XIV':'четырнадцатого','S':'эс','NBA':'эн би эй','UEFA':'уеф+а','прим.':'примечание переводчика:','MVP':'эм ви пи','Про-игрока':'Профессионального игрока','Про-игроком':'Профессиональным игроком','Про-игроки':'Профессиональные игроки','про-матчи':'профессиональные матчи','ПВП':'пи ви пи','ПВЕ':'пи ви и','QQ':'кью кью','Аое':'массовая','АоЕ':'массовая','АОЕ':'массовая','Тц тц тц':'Тс-тс-тс','Тц тц':'Тс-тс','ха ха ха ха ха ха ха':'ха-ха-ха-ха-ха-ха-ха','Ха ха ха ха ха ха ха':'Ха-ха-ха-ха-ха-ха-ха','очкам':'очк+ам','очках':'очк+ах'}
 extra.update(json.loads((WORK/'name-rules.json').read_text()))
 for old,new in extra.items():
  lex['rules']=[r for r in lex['rules'] if r['from']!=old];lex['rules'].append({'id':'bulk-'+digest(old)[:12],'from':old,'to':new,'kind':'pronunciation','verified':True,'basis':'Раскрытие сокращения/контекст игрового термина'})
 plan={'chapter':n,'source_sha256':digest(source),'paragraphs':{}};byindex={x['p']:x for x in scan[str(n)]};missing=[]
 for i,row in enumerate(rows):
  note={};raw=row['text'];corrected=raw
  corrected=re.sub(r'([?!.,…])[-–—]\s*(?=(?:спрос|ответ|произн|сказ|воскл))',r'\1 – ',corrected)
  if n==635 and i==72:
   corrected=corrected.replace('прим. 1 китайский юань = 0.15 $; 20 миллионов юаней = 3 миллиона $','примечание переводчика: по указанному в книге курсу один китайский юань равен пятнадцати центам; двадцать миллионов юаней — три миллиона долларов')
  corrected=corrected.replace('у него было довольно неплохая удача','у него была довольно неплохая удача').replace('Маленькие Холодные Ручки была довольно удачным персонажем','Маленькие Холодные Ручки был довольно удачным персонажем')
  if n==751:
   corrected=corrected.replace('Всё было дело в самой его личности','Всё дело было в самой его личности').replace('чтобы расправится с ним','чтобы расправиться с ним')
  for edit in json.loads((WORK/'editorial-edits.json').read_text()).get(str(n),{}).get(str(i),[]):
   assert corrected.count(edit['from'])==edit.get('count',1),(n,i,edit['from'])
   corrected=corrected.replace(edit['from'],edit['to'],edit.get('count',1))
  corrected=expand_numbers(corrected,i==0)
  # Clear grammatical/spelling errors seen in these scenes.
  # Editorial corrections are applied only after reviewing their exact chapter context.
  if corrected!=raw:note['edits']=[{'from':raw,'to':corrected,'reason':'Раскрытие числительных/сокращений, проверенные контекстные исправления; исходник сохранён отдельно'}]
  if i in byindex:
   role=manual.get(str(n),{}).get(str(i),byindex[i]['role']);rolelist=role if isinstance(role,list) else [role]
   if '?' in rolelist:missing.append(i)
   note['speakers']=rolelist
  elif '«' in corrected or '»' in corrected:note['segments']=[{'start':0,'end':len(corrected),'role':'n','kind':'narration'}]
  thought_roles=json.loads((WORK/'thoughts.json').read_text()).get(str(n),{})
  if str(i) in thought_roles:
   thought_role=thought_roles[str(i)];close=corrected.find('»') if corrected.startswith('«') else corrected.find('"',1)
   if close<0:raise ValueError('Missing thought quote')
   end=close+1;parts=[{'start':0,'end':end,'role':thought_role,'kind':'speech'}]
   embedded=re.search(r':\s*[-–—]\s+',corrected[end:])
   if embedded and i in byindex:
    speech_start=end+embedded.end()
    if speech_start>end:parts.append({'start':end,'end':speech_start,'role':'n','kind':'narration'})
    parts.append({'start':speech_start,'end':len(corrected),'role':note['speakers'][-1],'kind':'speech'})
   elif end<len(corrected):
    if corrected[end:].strip() in ['.','!','?','…']:parts[0]['end']=len(corrected)
    else:parts.append({'start':end,'end':len(corrected),'role':'n','kind':'narration'})
   note['segments']=parts
  protected_spans=[]
  for phrase in [x['from'] for x in lex['rules'] if x.get('kind')=='legacy-name']+lex['yo']['reviewed_preserve_phrases']:
   protected_spans +=[(m.start(),m.end()) for m in re.finditer(r'(?<!\w)'+re.escape(phrase)+r'(?!\w)',corrected)]
  _,_,unresolved=restorer.restore(corrected,protected=protected_spans);ds=[]
  overrides=json.loads((WORK/'yo-manual.json').read_text()) if (WORK/'yo-manual.json').exists() else {}
  word_counts={};word_positions={}
  for wm in re.finditer('[А-ЯЁа-яё]+',corrected):
   norm=wm[0].lower().replace('ё','е');index=word_counts.get(norm,0);word_positions[wm.start()]=(norm,index);word_counts[norm]=index+1
  for issue in unresolved:
   key=f'{n}:{i}:{issue["start"]}';choice=overrides.get(key);norm,index=word_positions[issue['start']];review=context_choices.get(f'{n}:{i}:{norm}:{index}')
   decision=(review['to'],review['reason']) if review else (choice,'Ручная проверка контекста') if choice else yo_choice(corrected,issue)
   if decision:ds.append({'start':issue['start'],'from':issue['from'],'to':decision[0],'reason':decision[1]})
   else:issues.append({'chapter':n,'p':i,**issue})
  note['yo_decisions']=ds;plan['paragraphs'][row['id']]=note
 (folder/'plan.json').write_text(json.dumps(plan,ensure_ascii=False,indent=2)+'\n');(folder/'lexicon.json').write_text(json.dumps(lex,ensure_ascii=False,indent=2)+'\n')
 if missing:errors.append({'chapter':n,'missing_roles':missing});continue
 try:
  data=prepare(source,plan,lex,allow_unresolved_yo=True);(folder/'prepared.json').write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n');print(n,'prepared' if data['ready'] else 'yo-review',len(data['segments']),flush=True)
 except Exception as error:errors.append({'chapter':n,'error':str(error)})
(WORK/'bulk-issues.json').write_text(json.dumps(issues,ensure_ascii=False,indent=2));(WORK/'bulk-errors.json').write_text(json.dumps(errors,ensure_ascii=False,indent=2));print('ISSUES',len(issues),'ERRORS',len(errors))
