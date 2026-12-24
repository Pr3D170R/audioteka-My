import json,sys,re
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'textprep'))
from performance import template,validate
R=Path(__file__).resolve().parents[1]
CAST=json.loads((R/'cast.json').read_text())['voices']
for n in (list(map(int,sys.argv[1:])) if len(sys.argv)>1 else range(801,901)):
 folder=R/str(n);data=json.loads((folder/'prepared.json').read_text());plan=template(data);plan['voices']={r:CAST[r] for r in plan['voices']};plan['direction_method']='Авторские ремарки и контекст сцены; явные параметры SSML, без прямого управления нейронными эмоциями';plan['listening_review']='pending';plan['review_method']='automatic_first_candidate' if n!=801 else 'chapter801_context_pass'
 for index,row in enumerate(data['segments']):
  note=plan['segments'][row['id']];role=row['role'];p=row['paragraph'];cue=''
  if index+1<len(data['segments']):
   nxt=data['segments'][index+1]
   if nxt['paragraph']==p and nxt['role']=='n':cue=nxt['display'][:200]
  rate,pitch,pause=1.0,0,300;intent='Связно изложить события и причинные связи';emotion='Нейтральное повествование';focus=''
  if role!='n':
   pause=240;rate=.99 if role in ['E','bo','M'] else 1.0;intent='Ответить собеседнику по смыслу текущего диалога';emotion='Сдержанная деловая речь'
   if role=='com':rate=1.04;pitch=1;intent='Ясно и энергично описать текущий ход матча'
   if re.search('сме|улыб|ухмы|шут',cue,re.I):rate=1.01;pitch=1;intent='Дружеская усмешка или ирония';emotion='Лёгкая улыбка без механического смеха'
   if re.search('взрев|закрич|восклик|выруг|тревож',cue,re.I):rate=1.03;pitch=2;pause=220;intent='Передать возросшее напряжение или привлечь внимание';emotion='Напряжение без перегрузки громкости'
   if re.search('удив|недоум|растер|уныло|беспомощ',cue,re.I):rate=.96;pitch=1;pause=320;intent='Выразить сомнение, удивление или замешательство';emotion='Сдержанное недоумение'
   if re.search('спокой|нетороп|равнодуш|тихо|вздох',cue,re.I):rate=.97;pitch=0;pause=280;intent='Спокойно пояснить мысль, дать время осмыслить';emotion='Сдержанность'
   if role=='u':intent='Реплика без индивидуальной атрибуции: игроки, зрители или общий чат';emotion='Коллективная/безымянная реплика, один представитель'
  if p==0:rate=.94;pause=700;intent='Чётко произнести заголовок главы'
  if n in [635,636] and role in ['E','M']:intent+='; деловые переговоры о цене и условиях'
  if p==0:focus=row['display'].split('. ',1)[-1][:140]
  elif role!='n':
   meaning=re.search(r'(?:\b(?:почему|зачем|кто|когда|где|сколько|не|нельзя|нужно|должны|вперёд|отступаем|продолжаем|защищайте)\b)[^.!?]{0,100}',row['display'],re.I)
   if meaning:focus=meaning[0].strip(' –—-,:;')[:140]
   elif re.search(r'\d',row['display']):focus=row['display'][:140]
   else:focus=row['display'].strip(' –—-')[:100]
  else:
   meaning=re.search(r'\b(?:однако|поэтому|тем не менее|вместо этого)[^.!?]{0,100}',row['display'],re.I)
   if meaning:focus=meaning[0][:140]
  note.update(reviewed=True,intent=intent,emotion=emotion,focus=focus,pause_ms=pause,join_ms=95 if role!='n' else 125,addressee='По текущему диалогу')
  for unit in note['takes'][0]['units']:
   unit.update(rate=rate,pitch_pct=pitch)
   if re.search('миллион|очк\\+ов|очк\\+ами',unit['text']) and role!='com':unit['rate']=min(.97,rate)
   if '?' in unit['text'] and role!='n':unit['pitch_pct']=min(3,pitch+1)
 validate(data,plan);(folder/'performance.json').write_text(json.dumps(plan,ensure_ascii=False,indent=2)+'\n')
print('Validated selected chapter performance plans')
