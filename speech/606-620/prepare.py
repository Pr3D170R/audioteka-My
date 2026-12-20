import sys,re,json,shutil,hashlib
from pathlib import Path
root=Path(__file__).resolve().parent
legacy=root.parent/'461-600'
sys.path.insert(0,str(legacy));from rendertext import prep
from scan460 import dialogue
specific={
(606,25):{'50 – 55 уровней':'с пятидесятого по пятьдесят пятый уровень','67 уровни':'шестьдесят седьмой уровень','получить 70':'получить семидесятый уровень','были способным':'были способны','24/7':'круглосуточно'},
(611,71):{'вместе Булочкой':'вместе с Булочкой'},(613,54):{'Ветреное Создание на самом деле был раздет':'Ветреное Создание на самом деле было раздето'},(615,44):{'определённо развилки':'определённой развилки'},(615,55):{'Это область':'Эта область'},(616,3):{'до сих под':'до сих пор'},(616,37):{'голос, которой произнёс':'голос, который произнёс'},(617,2):{'приемников':'преемников'},(618,50):{'заслуживал их доверие':'заслуживал их доверия'},(618,52):{'фанатов Самсары, который':'фанатов Самсары, которые'},(619,34):{'топовый гильдии':'топовой гильдии'},
(607,5):{'Сегодня мы праздновали. Завтра мы праздновали':'В тот день мы праздновали. На следующий день мы праздновали'},
(607,20):{'Это день':'Этот день'},(607,37):{'в пору':'впору'},(607,46):{'удивился видом':'удивился виду'},
(610,4):{'всё же случиться':'всё же случится'},(610,16):{'потребовалось помощь':'потребовалась помощь'},(610,31):{'Несмотря на то, четыре':'Несмотря на то, что четыре'},
(612,13):{'Подойдя в Вэй Чэню':'Подойдя к Вэй Чэню'},(612,18):{'Ты ведь шутить':'Ты ведь шутишь'},(612,25):{'не удивлён подобным результатом':'не удивлён подобному результату'},
(613,14):{'всё же случиться':'всё же случится'},(615,20):{'7:30':'половине восьмого утра'},(615,52):{'Хотят этот':'Хотя этот'},(616,8):{'Девушка не выглядело':'Девушка не выглядела'},
(607,30):{'301 команда':'команда триста один'},(620,3):{'301 команда':'команда триста один'},(620,4):{'с 301 командой':'с командой триста один'},
}
standard={'намерено':'намеренно','всё получиться':'всё получится','обнадеживающие':'обнадёживающие',' -Чёрт':' - Чёрт','ТивИ':'телевидению','скилов':'скиллов'}
phonetics={'индифферентное':'индиффер+ентное','индифферентной':'индиффер+ентной','обоюдоострый':'обоюдо+острый','поприще':'п+оприще','договорились':'договор+ились','кулдаунами':'кулд+аунами','Цинмин':'Цинм+ин','Наншань':'Наньш+ань','Наньшань':'Наньш+ань','Муцю':'Муц+ю','Жунсин':'Жунс+ин','Сюань':'Сю+ань','Цуй Ли':'Цуй Л+и','Своксаара':'Свокс+аара','Своксаар':'Свокс+аар','Воющего':'В+оющего','ТивИ':'телевидению'}
acronyms={'IQ':'ай кью','PR':'пиар','пвп':'пэ вэ пэ','пве':'пэ вэ е','Wi-Fi':'вай-фай'}
# Roles retain the narrator and character voices of the old 461–605 renderer.
cast={}
for line in (root/'cast.txt').read_text().splitlines():
 n,*groups=line.split();roles={}
 for group in groups:
  role='w' if group[0]=='W' else group[0]
  if int(n)==620 and role=='X':role='K'
  for i in group[1:].split(','):
   assert int(i) not in roles,(n,i);roles[int(i)]=role
 cast[int(n)]=roles
# Second direct utterance in the same paragraph can belong to another person.
overrides={(609,13,1):'E',(612,12,1):'B'}
review=[];allroles={}
(root/'scripts').mkdir(exist_ok=True);(root/'display').mkdir(exist_ok=True);(root/'corrected').mkdir(exist_ok=True)
for n in range(606,621):
 source=(root/'source'/f'{n}.txt').read_text().splitlines();corrected=[];rows=[];display=[];prosody=[]
 roles=cast[n];seen=set()
 for i,raw in enumerate(source):
  s=raw
  for a,b in {**standard,**specific.get((n,i),{})}.items():
   if a in s:review.append({'chapter':n,'paragraph':i,'before':a,'after':b});s=s.replace(a,b)
  if (n,i)==(614,14):s='- Восемь — ноль! — Вэй Чэнь нарисовал в воздухе иероглиф, обозначающий восемь.'
  if (n,i)==(610,45):s=s.replace('говоря: «Привет, я Вэй Чэнь», после чего','говоря: - Привет, я Вэй Чэнь. - После чего')
  corrected.append(s)
  if i==0:
   from num2words import num2words
   fragments=[('n','Глава '+num2words(n,lang='ru',to='ordinal',gender='f')+'. '+s.split('. ',1)[1]+'.')]
  elif (n,i)==(609,35):
   speech,aside=s.split('» - ',1);fragments=[('Q',speech.lstrip('«')),('n',aside)]
  else:
   d=dialogue(s)
   if d is None:fragments=[('n',s)]
   else:
    assert i in roles,(n,i,s);seen.add(i);role=roles[i]
    fragments=[]
    if s[0] not in '—–-':
     prefix=s[:s.index(d)].rstrip(' -—–:')
     fragments.append(('n',prefix+'.'))
    # Only punctuation can introduce an author aside, so Восемь — ноль is kept together.
    pieces=re.split(r'(?<=[.,?!…:»])\s+[—–-]\s+',d)
    for j,piece in enumerate(pieces):
     r='n' if j%2 else overrides.get((n,i,j//2),role)
     fragments.append((r,piece.strip()))
  for role,text in fragments:
   if not text.strip():continue
   visible=text
   for a,b in acronyms.items():text=re.sub(r'\b'+re.escape(a)+r'\b',b,text,flags=re.I)
   text=text.replace('в 213 комнате','в двести тринадцатой комнате').replace('213 комнаты','двести тринадцатой комнаты').replace('213 комната','двести тринадцатая комната')
   text=text.replace('301','триста один').replace('5684','пять шесть восемь четыре')
   text=prep(text)
   for a,b in phonetics.items():text=text.replace(a,b)
   text=re.sub(r'\*([^*]+)\*',r'\1',text)
   assert not re.search(r'[A-Za-z\u3400-\u9fff\d]',text),(n,i,text)
   assert not re.search(r'\+[^аеёиоуыэюяАЕЁИОУЫЭЮЯ]',text),(n,i,text)
   if re.search(r'[а-яё]',text,re.I) and text[-1] not in '.!?…,:;':text+='.'
   rows.append([i,role,text]);display.append(visible)
   mood='quiet' if n in [615,616] and (n==616 or i>=24) or n==617 and i<19 else 'neutral'
   prosody.append({'paragraph':i,'role':role,'mood':mood,'question':text.endswith('?'),'exclamation':text.endswith('!')})
 assert seen==set(roles),(n,'unused roles',set(roles)-seen)
 assert set(x[0] for x in rows)==set(range(len(source)))
 (root/'scripts'/f'{n}.json').write_text(json.dumps(rows,ensure_ascii=False,indent=2))
 (root/'display'/f'{n}.json').write_text(json.dumps(display,ensure_ascii=False,indent=2))
 (root/'corrected'/f'{n}.txt').write_text('\n'.join(corrected)+'\n')
 (root/'scripts'/f'{n}.prosody.json').write_text(json.dumps(prosody,ensure_ascii=False,indent=2))
 allroles[n]={'paragraphs':len(source),'segments':len(rows),'roles':sorted(set(x[1] for x in rows))}
 print(n,allroles[n])
(root/'editorial-changes.json').write_text(json.dumps(review,ensure_ascii=False,indent=2))
(root/'coverage.json').write_text(json.dumps(allroles,ensure_ascii=False,indent=2))
