"""Create and validate a chapter-independent performance plan; compile only supported SSML."""
import argparse,hashlib,html,json,math,re
from pathlib import Path


def fingerprint(data):
    return hashlib.sha256(json.dumps(data,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()).hexdigest()


def split_units(text):
    result=[]
    for sentence in re.split(r'(?<=[.!?])\s+',text):
        while len(sentence)>330:
            cuts=[m.end() for m in re.finditer(r'[,;:]\s+',sentence) if 120<m.end()<300]
            cut=cuts[-1] if cuts else sentence.rfind(' ',120,300)
            if cut<1:raise ValueError('Sentence needs manual phrase boundaries')
            result.append(sentence[:cut].strip());sentence=sentence[cut:].strip()
        if sentence:result.append(sentence)
    return result


def template(prepared):
    if not prepared.get('ready') or not prepared.get('yo',{}).get('checked'):raise ValueError('Prepare and review е/ё first')
    defaults={'n':['man10.pt',1.0],'E':['eugene',.965],'ye':['eugene',.965]}
    segments={}
    for row in prepared['segments']:
        segments[row['id']]={'reviewed':False,'context':row['display'],'intent':'','emotion':'','focus':'','addressee':'',
            'pause_ms':660 if row['paragraph']==0 else 230,'join_ms':95 if row['role']!='n' else 125,
            'selected_take':'main','takes':[{'id':'main','units':[{'text':text,'rate':.95 if row['paragraph']==0 else 1.0,'pitch_pct':0,'break_ms':190} for text in split_units(row['tts'])]}]}
    return {'schema':1,'prepared_sha256':fingerprint(prepared),'voices':{role:defaults.get(role) for role in sorted({s['role'] for s in prepared['segments']})},'segments':segments}


def number(value,low,high,label):
    if isinstance(value,bool) or not isinstance(value,(int,float)) or not math.isfinite(value) or not low<=value<=high:
        raise ValueError(f'Invalid {label}: {value!r}')


def validate(prepared,plan):
    if not prepared.get('ready') or not prepared.get('yo',{}).get('checked'):raise ValueError('Unreviewed prepared text')
    if plan.get('schema')!=1 or plan.get('prepared_sha256')!=fingerprint(prepared):raise ValueError('Prepared text changed: review the performance plan again')
    expected={s['id'] for s in prepared['segments']}
    if len(expected)!=len(prepared['segments']) or set(plan.get('segments',{}))!=expected:raise ValueError('Missing, duplicate or stale segment IDs')
    for role in {s['role'] for s in prepared['segments']}:
        voice=plan.get('voices',{}).get(role)
        if not isinstance(voice,list) or len(voice)!=2 or not isinstance(voice[0],str) or not voice[0].strip():raise ValueError('Assign voice for '+role)
        path=Path(voice[0])
        if path.is_absolute() or '..' in path.parts:raise ValueError('Voice paths must stay inside model-root')
        number(voice[1],.8,1.2,'voice speed')
    for row in prepared['segments']:
        note=plan['segments'][row['id']]
        if note.get('reviewed') is not True:raise ValueError('Unreviewed performance: '+row['id'])
        if not isinstance(note.get('intent'),str) or not note['intent'].strip():raise ValueError('Describe intent: '+row['id'])
        for field in ['emotion','focus','addressee']:
            if not isinstance(note.get(field),str):raise ValueError('Invalid direction '+field)
        number(note.get('pause_ms'),0,2000,'paragraph pause');number(note.get('join_ms'),0,1000,'attribution pause')
        takes=note.get('takes',[]);ids=[t.get('id') for t in takes]
        if not ids or any(not isinstance(x,str) or not re.fullmatch(r'[A-Za-z0-9_-]+',x) for x in ids) or len(ids)!=len(set(ids)) or note.get('selected_take') not in ids:raise ValueError('Invalid takes')
        for take in takes:
            units=take.get('units',[])
            if not units or ' '.join(u.get('text','') for u in units)!=row['tts']:raise ValueError('Take changes or drops spoken words: '+row['id'])
            for unit in units:
                if not unit['text'].strip() or len(unit['text'])>400:raise ValueError('Invalid phrase size')
                number(unit.get('rate'),.85,1.15,'native rate');number(unit.get('pitch_pct'),-6,6,'native pitch')
                if int(unit['pitch_pct'])!=unit['pitch_pct']:raise ValueError('Pitch must be an integer percent')
                number(unit.get('break_ms'),0,2000,'phrase pause')


def compile_ssml(unit,voice_speed=1):
    rate=round(100*unit['rate']*voice_speed);pitch=int(unit['pitch_pct'])
    return f'<speak><prosody rate="{rate}%" pitch="{pitch:+d}%">{html.escape(unit["text"])}</prosody></speak>'


def cache_payload(xml,voice_identity,dependencies):
    # Intent, selected take, mix gain and external pauses cannot change neural PCM.
    return fingerprint({'ssml':xml,'voice':voice_identity,'dependencies':dependencies})


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('action',choices=['init','check']);parser.add_argument('prepared',type=Path);parser.add_argument('--plan',type=Path,required=True);args=parser.parse_args();data=json.loads(args.prepared.read_text())
    if args.action=='init':
        if args.plan.exists():raise ValueError('Will not overwrite an existing performance plan')
        args.plan.parent.mkdir(parents=True,exist_ok=True);args.plan.write_text(json.dumps(template(data),ensure_ascii=False,indent=2)+'\n');print('Created unreviewed template; assign voices, intent, controls and reviewed flags')
    else:validate(data,json.loads(args.plan.read_text()));print('Performance plan ready')

if __name__=='__main__':main()
