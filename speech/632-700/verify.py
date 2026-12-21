"""Verify reviewed source coverage and performance plans for a chapter or range."""
import argparse,json,re,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'textprep'))
from pipeline import prepare
from performance import validate
p=argparse.ArgumentParser(description=__doc__);p.add_argument('chapters',nargs='+',type=int);a=p.parse_args();root=Path(__file__).resolve().parent
for n in a.chapters:
 folder=root/str(n);data=json.loads((folder/'prepared.json').read_text());reproduced=prepare((folder/'source.txt').read_text(),json.loads((folder/'plan.json').read_text()),json.loads((folder/'lexicon.json').read_text()))
 if reproduced!=data:raise ValueError(f'Chapter {n}: prepared data does not reproduce')
 validate(data,json.loads((folder/'performance.json').read_text()))
 expectations=json.loads((root/'numeric-expectations.json').read_text()).get(str(n),[]) if (root/'numeric-expectations.json').exists() else []
 for item in expectations:
  actual=' '.join(part['tts'] for part in data['segments'] if part['paragraph']==item['paragraph'])
  if item['contains'] not in actual:raise ValueError(f'Chapter {n}: reviewed numeric inflection changed')
 if n in [632,633,634]:
  for part in data['segments']:
   if re.search(r'(?<![а-яё+])очк(?:ов|ами|и)(?![а-яё+])',part['tts']):raise ValueError('Unreviewed points/eyeglasses stress: '+part['id'])
 for paragraph in data['paragraphs']:
  spans=[s for s in data['segments'] if s['paragraph']==paragraph['index']];cursor=0
  for part in spans:
   assert part['start']==cursor and part['end']>cursor,(n,part['id']);cursor=part['end']
  assert cursor==len(paragraph['corrected']),(n,paragraph['index'])
 print(n,'verified',data['stats'])
