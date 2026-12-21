"""Conservative е→ё restoration using known OpenCorpora word forms."""
import re
from functools import lru_cache

def same_letters(a,b):
 return a.lower().replace('ё','е')==b.lower().replace('ё','е') and all(y.lower()=='ё' for x,y in zip(a,b) if x.lower()=='ё')

def match_case(old,new):
 if old.isupper():return new.upper()
 if old.istitle():return new.capitalize()
 if old.islower():return new
 return ''.join(b.upper() if a.isupper() else b for a,b in zip(old,new))

class YoRestorer:
 def __init__(self):
  import pymorphy3,pymorphy3_dicts_ru
  self.morph=pymorphy3.MorphAnalyzer()
  self.dictionary={'provider':'OpenCorpora via pymorphy3','pymorphy3':pymorphy3.__version__,'dictionary':pymorphy3_dicts_ru.__version__}
 @lru_cache(maxsize=20000)
 def variants(self,word):
  lower=word.lower()
  return tuple(sorted({p.word for p in self.morph.parse(lower) if p.is_known and same_letters(lower,p.word)}))
 def restore(self,text,decisions=(),protected=()):
  selected={x['start']:x for x in decisions}
  if len(selected)!=len(decisions):raise ValueError('Duplicate е/ё decisions')
  changes=[];issues=[];used=set();pieces=[];cursor=0
  for match in re.finditer(r'[А-Яа-яЁё]+',text):
   word=match[0];start=match.start()
   if 'е' not in word.lower():continue
   if any(start<b and match.end()>a for a,b in protected):continue
   variants=self.variants(word)
   if not variants:
    if len(word)>1:issues.append({'start':start,'end':match.end(),'from':word,'variants':[],'kind':'unknown-word','context':text[max(0,start-45):match.end()+45]})
    continue
   to=word;kind=''
   if start in selected:
    choice=selected[start];used.add(start)
    if not choice.get('reason'):raise ValueError('Contextual е/ё decision needs an explanation')
    if choice['from']!=word or choice['to'].lower() not in variants or not same_letters(word,choice['to']):raise ValueError('Stale or invalid е/ё decision')
    to=match_case(word,choice['to'].lower());kind='context-reviewed'
   elif len(variants)==1 and variants[0]!=word.lower():
    to=match_case(word,variants[0]);kind='dictionary-unambiguous'
   elif len(variants)>1 and any(x!=word.lower() and 'ё' in x for x in variants):
    issues.append({'start':start,'end':match.end(),'from':word,'kind':'ambiguous','variants':[match_case(word,x) for x in variants],'context':text[max(0,start-45):match.end()+45]})
   pieces.extend([text[cursor:start],to]);cursor=match.end()
   if kind:changes.append({'start':start,'end':match.end(),'from':word,'to':to,'kind':kind,'changed':word!=to})
  pieces.append(text[cursor:])
  if set(selected)-used:raise ValueError('Unused е/ё decisions: '+str(sorted(set(selected)-used)))
  return ''.join(pieces),changes,issues
