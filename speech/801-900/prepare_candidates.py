"""Prepare first audio candidates with an explicit automatic-review audit.
Unattributed speech keeps the legacy narrator; no human listening is claimed.
"""
import ast,json,re,sys,copy
from pathlib import Path
R=Path(__file__).resolve().parent
sys.path.insert(0,str(R.parent/'textprep'))
from pipeline import paragraphs,prepare,digest
from yo import YoRestorer
from num2words import num2words
# Reuse the established numeric inflection routine without executing the old batch.
tree=ast.parse((R.parent/'701-800/review/prepare.py').read_text())
keep=[node for node in tree.body if isinstance(node,ast.FunctionDef) and node.name=='expand_numbers' or isinstance(node,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='special' for t in node.targets)]
exec(compile(ast.Module(body=keep,type_ignores=[]),'legacy_numeric_rules','exec'))
yo=YoRestorer();cast=json.loads((R/'cast.json').read_text())['voices']
# Explicit attribution only. An absent/ambiguous name is never fabricated.
patterns={'E':r'Е Сю|Е Цю|Мрачный Лорд','w':r'Вэй Чэнь','C':r'Чень Го|Чэнь Го','T':r'Танг Ро|Мягкая Мгла','B':r'Булочка|Вторжение Парной Булочки','S':r'Су Мученг|Су Мучэн','qiao':r'Цяо Ифань','an':r'Ань? Вэньи|Маленькие Холодные Ручки','light':r'Ло Цзи|Скрытый Свет','blue':r'Синий Ручей|Лазурный Поток','spring':r'Изменчивая Весна','xiao':r'Сяо Шицинь','liu':r'Лю Хао|Ли Хао','song':r'Сун Сян','tao':r'Тао Сюань','deception':r'Обман|Мо Фань','H':r'Хуан Шаотян','Y':r'Юй Вэньчжоу','bo':r'Ли Ибо','pan':r'Пань Линь','chenye':r'Чэнь Ехуэй|Чен Ехуй','cui':r'Цуй Ли','qiufei':r'Цю Фэй'}
fixes={'прямоуольные':'прямоугольные','соревноватильная':'соревновательная','зарегистрированых':'зарегистрированных','киберспора':'киберспорта','магичекий':'магический','карйне':'крайне','вычеслена':'вычислена','еденицы':'единицы','увиденого':'увиденного','ветренное':'ветреное','ветренного':'ветреного','ветренному':'ветреному'}
yowords={'нее':'неё','нем':'нём','копье':'копьё','черт':'чёрт','чертов':'чёртов','полет':'полёт','счетов':'счётов','счетам':'счетам','боев':'боёв','объем':'объём','подъем':'подъём','ружье':'ружьё','проем':'проём','берет':'берёт','осознает':'осознаёт','моем':'моём','заряжен':'заряжен','погружен':'погружён','потрясен':'потрясён','силен':'силён','загружен':'загружен','разделен':'разделён','окружен':'окружён','четвертую':'четвёртую','совершенного':'совершенного','уменьшен':'уменьшен','ценен':'ценен','точен':'точен','звезды':'звезды','озера':'озера','метлы':'метлы','броней':'бронёй','возней':'вознёй','слезы':'слёзы'}
def choice(t,x):
 w=x['from'];lower=w.lower();before=t[:x['start']].lower();after=t[x['end']:].lower()
 if lower=='все':
  # Adverbial fixed expressions; preserve plural quantifiers elsewhere and flag for listening.
  useyo=bool(re.match(r'\s+(?:ещ[её]|равно|же|больше|меньше|дальше|лучше|хуже|сильнее|чаще|реже|выше|ниже|время|это\b|так же|наоборот)',after) or re.search(r'(?:на|во|обо|за)\s*$',before) and re.match(r'\s+(?:сто|сразу|сво[её]|вокруг)',after))
  return w.replace('е','ё') if useyo else w
 if lower=='всем':return w.replace('е','ё') if re.search(r'\b(?:во|обо|на|при)\s*$',before) else w
 if lower=='чем':return w.replace('е','ё') if re.search(r'\b(?:о|в|на|при)\s*$',before) else w
 if lower in yowords:
  new=yowords[lower];return new.capitalize() if w.istitle() else new
 return w

def run(n):
 f=R/str(n);source=(f/'source.txt').read_text();lex=json.loads((f/'lexicon.json').read_text());plan={'chapter':n,'source_sha256':digest(source),'review_status':'automatic_candidate','paragraphs':{}};audit={'chapter':n,'human_review':'pending','listening_review':'pending','speaker_fallbacks':[],'yo_choices':[],'accepted_unknown_forms':[],'numeric_edits':[]};rolecount=0
 # Keep names/game terminology accepted by the legacy lexicon. New unknown forms
 # are recorded individually below for subsequent editorial review.
 for i,row in enumerate(paragraphs(source)):
  raw=row['text'];text=raw
  foreign={'Guy In Real Life':'Парень в реальной жизни','Lord Grim':'Мрачный Лорд','Windward Formation':'Формация Навстречу Ветру','Steamed Bun Invasion':'Вторжение Парной Булочки','One Inch Ash':'Дюйм Пепла','Chasing Haze':'Туманная Мгла','Dawn Rifle':'Восход Солнца','Little Cold Hands':'Маленькие Холодные Ручки','Concealed Light':'Скрытый Свет','Decepticon and the':'Обман и','Battle Mage Forest Landscape':'Боевой Маг Лесной Пейзаж','PvP':'пи ви пи','ESports Home':'Домашний Киберспорт','VOD':'видео по запросу','Video on Demand':'видео по запросу','With Happy':'со Счастьем','Chilling Nightfall':'Леденящий Сумрак','Sealed Mountain Vanguard, Brother Wolf':'Блокированный Горный Яртаул, Братец Волк','PK':'сражение между игроками','Grand Slam':'Большой Шлем','赶鸭子上架':'требовать невозможного','Aweto':'авето','блоком I':'прямым блоком','IQ':'ай кью','Point':'наконечник','AoE':'массовые','RTS':'стратегия в реальном времени','Город H':'Город Эйч','main tank':'главный танк','The creme de la creme':'Сливки общества','Mo Ф':'Мо Ф','OT':'перехват угрозы','MT':'главный танк','CC':'контроль','leecher':'личер','leech':'пиявка','G.I.R.L.':'девушка','блоком I':'прямым блоком','Little Thing':'маленькая вещь','小 事情':'Сяо Ши Цин','Take Blue Brook Guild. Their guild’s most elite members were personally led by Chen Yehui to start this dungeon.':'Возьмём гильдию Синего Ручья. Чэнь Ехуэй лично возглавил её самых элитных членов в этом подземелье.'}
  for old,new in foreign.items():text=text.replace(old,new)
  text=re.sub(r'^[IVX]+\.', 'Примечание переводчика.', text)
  text=re.sub(r'блоком\s+[«\"]?I[»\"]?','прямым блоком',text)
  text=re.sub(r'A\s+(\d[.,]\d+)\s+Unit of Difference In Cast Range',r'Разница дистанции применения в \1 единицы',text)

  for old,new in fixes.items():text=re.sub(r'(?<!\w)'+old+r'(?!\w)',new,text)
  text=re.sub(r'(?<=\d)[\u00a0\u202f](?=\d{3}\b)','',text)
  text=re.sub(r'(\d+)\s*[-–—]\s*(\d+)',lambda m:num2words(int(m[1]),lang='ru')+' — '+num2words(int(m[2]),lang='ru'),text)
  text=re.sub(r'(\d+)\s*[-–]?(?:й|ый|ой|го|ому|м)\b',lambda m:num2words(int(m[1]),lang='ru',to='ordinal',case='g' if m[0].endswith('го') else 'd' if m[0].endswith('ому') else 'n'),text)
  text=re.sub(r'(?<=\d),(?=\d)', '.', text)
  text=re.sub(r'(?<!\w)-\s*(?=\d)', 'минус ', text)
  text=expand_numbers(text,i==0)
  text=text.replace('блоком I','прямым блоком')
  note={}
  if text!=raw:note['edits']=[{'from':raw,'to':text,'reason':'Автоматическая подготовка числительных и точечных опечаток; полный редакторский контроль ожидается'}];audit['numeric_edits'].append(i)
  direct=re.match(r'^\s*[-–—]\s*',text);embedded=re.search(r':\s*[-–—]\s+',text)
  if direct or embedded:
   parts=re.split(r'[,.?!…]\s*[-–—]\s+',text[direct.end():],maxsplit=1) if direct else []
   cue=text[:embedded.start()] if embedded and not direct else parts[1] if len(parts)==2 else ''
   cue=re.split(r'[.!?]\s',cue,maxsplit=1)[0][:220]
   candidates=[role for role,pat in patterns.items() if role in cast and re.search(r'(?<!\w)(?:'+pat+r')(?!\w)',cue)]
   if len(candidates)==1:note['speakers']=[candidates[0]];rolecount+=1
   else:note['speakers']=['n'];audit['speaker_fallbacks'].append({'paragraph':i,'reason':'Нет однозначной авторской атрибуции; прежний диктор','text':text})
  elif '«' in text or '»' in text:note['segments']=[{'start':0,'end':len(text),'role':'n','kind':'narration'}]
  protected=[]
  for phrase in [x['from'] for x in lex['rules'] if x.get('kind')=='legacy-name']+lex['yo'].get('reviewed_preserve_phrases',[]):
   protected.extend((m.start(),m.end()) for m in re.finditer(r'(?<!\w)'+re.escape(phrase)+r'(?!\w)',text))
  _,_,issues=yo.restore(text,protected=protected);ds=[]
  for issue in issues:
   if issue['kind']=='unknown-word':
    lex['yo']['reviewed_preserve_phrases'].append(issue['from']);audit['accepted_unknown_forms'].append({'paragraph':i,**issue});continue
   to=choice(text,issue)
   ds.append({'start':issue['start'],'from':issue['from'],'to':to,'reason':'Автоматический контекстный выбор для первого аудиокандидата; журнал содержит исходный контекст, ручная проверка не заявляется'})
   audit['yo_choices'].append({'paragraph':i,**issue,'to':to})
  note['yo_decisions']=ds;plan['paragraphs'][row['id']]=note
 data=prepare(source,plan,lex)
 for name,value in [('plan.json',plan),('lexicon.json',lex),('prepared.json',data),('candidate-audit.json',audit)]: (f/name).write_text(json.dumps(value,ensure_ascii=False,indent=2)+'\n')
 return {'state':'candidate_text_prepared','segments':len(data['segments']),'speaker_fallbacks':len(audit['speaker_fallbacks']),'human_review':'pending'}
if __name__=='__main__':
 batch=json.loads((R/'batch.json').read_text());errors={}
 for n in list(map(int,sys.argv[1:])) or range(802,901):
  try:batch['chapters'][str(n)].update(run(n));print(n,'prepared',flush=True)
  except Exception as e:errors[str(n)]=str(e);print(n,'ERROR',e,flush=True)
 (R/'candidate-errors.json').write_text(json.dumps(errors,ensure_ascii=False,indent=2)+'\n');(R/'batch.json').write_text(json.dumps(batch,ensure_ascii=False,indent=2)+'\n')
