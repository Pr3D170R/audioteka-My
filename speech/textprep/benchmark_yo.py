"""Erase ё in an existing reference chapter and measure conservative dictionary recovery."""
import argparse,json
from pathlib import Path
from yo import YoRestorer
p=argparse.ArgumentParser(description=__doc__);p.add_argument('prepared',type=Path);p.add_argument('--output',type=Path,required=True);a=p.parse_args()
x=json.loads(a.prepared.read_text());gold='\n'.join(row['corrected'] for row in x['paragraphs']);erased=gold.replace('ё','е').replace('Ё','Е');restored,changes,issues=YoRestorer().restore(erased)
total=sum(c.lower()=='ё' for c in gold);recovered=sum(g.lower()=='ё' and r.lower()=='ё' for g,r in zip(gold,restored));wrong=sum(g.lower()!='ё' and r.lower()=='ё' for g,r in zip(gold,restored))
result={'scope':'Artificial erased-ё copy of chapter 621; not an estimate of arbitrary Russian text accuracy','dictionary':x['yo']['dictionary'],'actual_chapter_changes':sum(c['changed'] for c in x['yo']['changes']),'actual_context_decisions':len(x['yo']['changes']),'erased_fixture_missing_yo':total,'automatic_recovered':recovered,'automatic_wrong_insertions':wrong,'remaining_missing_yo':total-recovered,'ambiguous_words_for_review':sum(i.get('kind')=='ambiguous' for i in issues),'unknown_words_for_review':sum(i.get('kind')=='unknown-word' for i in issues)}
a.output.write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n');print(json.dumps(result,ensure_ascii=False))
