"""Render reviewed performance plans with legacy timbres, native SSML and reusable PCM."""
import argparse,html,importlib.metadata,json,subprocess,time
from pathlib import Path
from performance import validate,compile_ssml,cache_payload,fingerprint
from render import cached_wave,file_hash
from native_synth import NativeSynth,SAMPLE_RATE


def synthesize(prepared,plan,root,cache,all_takes=False,engine=None,dependencies=None):
    validate(prepared,plan);root=Path(root);engine=engine or NativeSynth(root)
    dependencies=dependencies or {'model':file_hash(root/'ru.pt'),'adapter':file_hash(Path(__file__).with_name('native_synth.py')),'torch':importlib.metadata.version('torch'),'numpy':importlib.metadata.version('numpy'),'sample_rate':SAMPLE_RATE,'put_yo':False,'seed':0}
    identities={}
    for role in {s['role'] for s in prepared['segments']}:
        voice=plan['voices'][role][0]
        if voice.endswith('.pt'):
            path=(root/voice).resolve()
            if not path.is_relative_to(root.resolve()):raise ValueError('Voice symlink escapes model-root')
            identities[role]=file_hash(path)
        else:identities[role]=voice
    rows=[];hits=calls=0
    for row in prepared['segments']:
        note=plan['segments'][row['id']];voice,speed=plan['voices'][row['role']];takes=[]
        for take in note['takes']:
            if not all_takes and take['id']!=note['selected_take']:continue
            parts=[]
            for unit in take['units']:
                xml=compile_ssml(unit,speed);key=cache_payload(xml,identities[row['role']],dependencies)
                raw,hit=cached_wave(cache,key,lambda:engine.generate(xml,voice));hits+=int(hit);calls+=int(not hit)
                parts.append({'key':key,'bytes':len(raw),'break_ms':unit['break_ms'],'text':unit['text'],'ssml':xml})
            takes.append({'id':take['id'],'parts':parts})
        rows.append({'id':row['id'],'paragraph':row['paragraph'],'role':row['role'],'display':row['display'],'selected_take':note['selected_take'],'pause_ms':note['pause_ms'],'join_ms':note['join_ms'],'intent':note['intent'],'emotion':note['emotion'],'focus':note['focus'],'takes':takes})
    return rows,{'cache_hits':hits,'synth_calls':calls,'dependencies':dependencies}


def read_part(cache,part):
    # cached_wave checks length and SHA-256; a missing entry must not silently regenerate at mix time.
    def missing():raise ValueError('Missing synthesis cache: '+part['key'])
    return cached_wave(cache,part['key'],missing)[0]


def selected(row):return next(t for t in row['takes'] if t['id']==row['selected_take'])


def encode(pcm,output,normalize=True):
    base=['ffmpeg','-hide_banner','-nostats','-f','s16le','-ar',str(SAMPLE_RATE),'-ac','1','-i',str(pcm)]
    loudness=None
    if normalize:
        measure=subprocess.run(base+['-af','highpass=f=60,loudnorm=I=-19:TP=-2:LRA=11:print_format=json','-f','null','-'],capture_output=True,text=True,check=True)
        loudness=json.JSONDecoder().raw_decode(measure.stderr[measure.stderr.rfind('{'):])[0]
        fields=[('measured_I','input_i'),('measured_TP','input_tp'),('measured_LRA','input_lra'),('measured_thresh','input_thresh'),('offset','target_offset')]
        effect='highpass=f=60,loudnorm=I=-19:TP=-2:LRA=11:'+':'.join(f'{a}={loudness[b]}' for a,b in fields)+':linear=true,alimiter=limit=0.7943:level=false:latency=true'
    else:effect='highpass=f=60,alimiter=limit=0.7943:level=false:latency=true'
    temporary=output.with_suffix('.partial.mp3')
    try:
        subprocess.run(base+['-v','error','-y','-af',effect,'-ar',str(SAMPLE_RATE),'-b:a','128k',str(temporary)],capture_output=True,check=True)
        subprocess.run(['ffmpeg','-v','error','-xerror','-i',str(temporary),'-f','null','-'],capture_output=True,check=True)
        temporary.replace(output)
    finally:temporary.unlink(missing_ok=True)
    return loudness


def assemble(rows,cache,output,export_takes=False):
    import numpy as np
    output=Path(output);output.mkdir(parents=True,exist_ok=True);gains={}
    for role in {r['role'] for r in rows}:
        rms=[];peak=0
        for row in rows:
            if row['role']!=role:continue
            for part in selected(row)['parts']:
                a=np.frombuffer(read_part(cache,part),dtype='<i2').astype(float)/32768
                rms.append(float(np.sqrt(np.mean(a*a))));peak=max(peak,float(max(abs(a))))
        # Alternatives use the same gain; protect their peaks too.
        for row in rows:
            if row['role']==role:
                for take in row['takes']:
                    for part in take['parts']:
                        a=np.frombuffer(read_part(cache,part),dtype='<i2').astype(float)/32768
                        peak=max(peak,float(max(abs(a))))
        # One gain per actor, capped to prevent hard clipping before final normalization.
        gains[role]=min(3,max(.4,10**(-23/20)/max(.001,float(np.median(rms)))),.95/max(.001,peak))
    paragraph_pauses={r['paragraph']:r['pause_ms'] for r in rows if r['role']!='n'}
    pcm=output/'chapter.pcm';total=0;timings=[];exports=[]
    def write_take(stream,row,take):
        samples=0
        for index,part in enumerate(take['parts']):
            a=np.frombuffer(read_part(cache,part),dtype='<i2').astype(float)*gains[row['role']]
            stream.write(np.clip(a,-32700,32700).astype('<i2').tobytes());samples+=len(a)
            if index+1<len(take['parts']):
                pause=round(part['break_ms']*SAMPLE_RATE/1000);stream.write(bytes(2*pause));samples+=pause
        return samples
    try:
        with pcm.open('wb') as stream:
            for index,row in enumerate(rows):
                duration=write_take(stream,row,selected(row));same=index+1<len(rows) and rows[index+1]['paragraph']==row['paragraph']
                pause=row['join_ms'] if same else paragraph_pauses.get(row['paragraph'],row['pause_ms'])
                timings.append({'id':row['id'],'paragraph':row['paragraph'],'role':row['role'],'display':row['display'],'start':total/SAMPLE_RATE,'duration':duration/SAMPLE_RATE,'pause_ms':pause})
                silence=round(pause*SAMPLE_RATE/1000);stream.write(bytes(2*silence));total+=duration+silence
        loudness=encode(pcm,output/'chapter.mp3')
        if export_takes:
            folder=output/'takes';folder.mkdir(exist_ok=True)
            for row in rows:
                if len(row['takes'])<2:continue
                for take in row['takes']:
                    name=fingerprint([row['id'],take['id']])[:24]+'.mp3'
                    with pcm.open('wb') as stream:write_take(stream,row,take)
                    encode(pcm,folder/name,normalize=False)
                    exports.append({'segment':row['id'],'take':take['id'],'display':row['display'],'file':'takes/'+name,'selected':take['id']==row['selected_take']})
    finally:pcm.unlink(missing_ok=True)
    return {'duration':total/SAMPLE_RATE,'role_gains':gains,'loudness_measure':loudness},timings,exports


def player(output,timings,exports):
    options=''.join(f'<option value="{r["start"]}">{html.escape(r["display"][:90])}</option>' for r in timings)
    takes=''.join(f'<article><p>{html.escape(t["display"])}<br><b>Дубль {html.escape(t["take"])}'+(' · выбран' if t['selected'] else '')+f'</b></p><audio controls preload="none" src="{t["file"]}"></audio></article>' for t in exports)
    page='''<!doctype html><html lang="ru"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Подготовленная глава</title><style>body{max-width:980px;margin:auto;padding:24px;font:17px/1.6 system-ui;background:#101827;color:#e5edf8}audio{width:100%}select{max-width:100%;padding:8px;margin:8px}article{padding:18px;border:1px solid #53677e;border-radius:12px;margin:16px 0}a{color:#8bdedb}</style><h1>Подготовленная глава</h1><audio id="chapter" controls preload="metadata" src="chapter.mp3"></audio><p><a href="chapter.mp3" download>Скачать MP3</a></p><label>Скорость<select id="speed"><option>.75</option><option>.9</option><option selected>1</option><option>1.1</option><option>1.25</option><option>1.5</option><option>2</option></select></label><label>Фрагмент<select id="fragment">OPTIONS</select></label><p>Разметка намерения и эмоций помогает подготовке, но сама по себе не управляет актёрской игрой модели. Прослушай выбранные дубли перед публикацией.</p>TAKES<script>const players=[...document.querySelectorAll('audio')];players.forEach(a=>a.onplay=()=>players.forEach(b=>{if(a!==b)b.pause()}));document.querySelector('#speed').onchange=e=>players.forEach(a=>{a.playbackRate=Number(e.target.value);a.preservesPitch=true});document.querySelector('#fragment').onchange=e=>{const a=document.querySelector('#chapter');a.pause();a.currentTime=Number(e.target.value)}</script></html>'''
    (output/'index.html').write_text(page.replace('OPTIONS',options).replace('TAKES',takes))


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('prepared',type=Path);p.add_argument('--performance',type=Path,required=True);p.add_argument('--model-root',type=Path,required=True);p.add_argument('--output',type=Path,required=True);p.add_argument('--cache',type=Path,required=True);p.add_argument('--all-takes',action='store_true');a=p.parse_args();start=time.perf_counter()
    data=json.loads(a.prepared.read_text());plan=json.loads(a.performance.read_text());rows,stats=synthesize(data,plan,a.model_root,a.cache,a.all_takes)
    report,timings,exports=assemble(rows,a.cache,a.output,a.all_takes);report.update(stats,prepared_sha256=fingerprint(data),performance_sha256=fingerprint(plan),audio_sha256=file_hash(a.output/'chapter.mp3'),wall_seconds=time.perf_counter()-start)
    a.output.mkdir(parents=True,exist_ok=True)
    for name,value in [('report',report),('timings',timings),('manifest',rows),('takes',exports)]:
        (a.output/(name+'.json')).write_text(json.dumps(value,ensure_ascii=False,indent=2)+'\n')
    player(a.output,timings,exports);print(json.dumps(report,ensure_ascii=False))

if __name__=='__main__':main()
