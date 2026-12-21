"""Validate source metadata and generate the shared static chapter catalogue."""
import ast
import math
import hashlib
import json
from pathlib import Path
import re


def build_catalogue(extra,assets):
    source=Path('before-library.html').read_text()
    match=re.search(r'names=(\[.*?\]),dur=(\[.*?\]),file=',source,re.S)
    if not match:raise ValueError('Не найдены названия и длительности базовых глав')
    titles=ast.literal_eval(match[1]);durations=ast.literal_eval(match[2])
    if len(titles)!=57 or len(durations)!=57:raise ValueError('Базовый каталог должен содержать 57 глав')
    titles+= [row[0] for row in extra];durations+=[row[1] for row in extra]
    additional_path=Path('additional-chapters.json')
    additional=json.loads(additional_path.read_text()) if additional_path.exists() else []
    entries=[(number,title,duration) for number,(title,duration) in enumerate(zip(titles,durations),344)]
    for row in additional:
        number=row['number']
        if not isinstance(number,int) or number<=entries[-1][0]:raise ValueError('Дополнительные главы должны иметь уникальные возрастающие номера после базового каталога')
        entries.append((number,row['title'],row['duration']))
    result=[]
    for number,title,duration in entries:
        name=('Avatar-344' if number==344 else str(number))+'.mp3'
        asset=assets[name]
        if not title or not isinstance(duration,(int,float)) or not math.isfinite(duration) or duration<=0 or not isinstance(asset['size'],int) or asset['size']<=0:raise ValueError(f'Некорректная глава {number}')
        if asset.get('parts') and sum(part['size'] for part in asset['parts'])!=asset['size']:raise ValueError(f'Размер частей {number}')
        digest=asset.get('sha256','')
        if not re.fullmatch('[a-f0-9]{64}',digest):raise ValueError(f'Неверный SHA-256 {number}')
        cue=Path(f'public/cues/{number}.json')
        cue_version=''
        if number>=460:
            rows=json.loads(cue.read_text())
            if not rows or any(len(row)!=2 or not isinstance(row[0],(int,float)) or not math.isfinite(row[0]) or row[0]<0 or not isinstance(row[1],str) or index and row[0]<rows[index-1][0] for index,row in enumerate(rows)):raise ValueError(f'Неверный суфлёр {number}')
            cue_version=hashlib.sha256(cue.read_bytes()).hexdigest()
        result.append({'number':number,'title':title,'duration':duration,'path':'/'+name,'size':asset['size'],
                       'version':'sha256:'+digest,'cues':'/cues/'+str(number)+'.json' if cue_version else None,'cueVersion':cue_version})
    films=json.loads(Path('film-assets.json').read_text())
    for number,asset in films.items():
        if int(number) not in range(500,606) or int(number)>result[-1]['number']:raise ValueError(f'Неверная film-глава {number}')
        if asset.get('parts') and sum(part['size'] for part in asset['parts'])!=asset['size']:raise ValueError(f'Размер film {number}')
    return result
