"""Validate and append legacy chapters to the existing GitHub Release."""
import argparse,hashlib,json,subprocess,os
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
p=argparse.ArgumentParser(description=__doc__)
p.add_argument('--audio-dir',required=True,type=Path)
p.add_argument('--manifest',type=Path,default=Path(__file__).parent/'audio-manifest.json',help='Reviewed chapter/size/SHA-256 manifest; defaults to chapters 606–620')
p.add_argument('--upload',action='store_true',help='Upload missing assets, verify, then update release-assets.json')
a=p.parse_args();source=a.audio_dir.resolve()
chapters=json.loads(a.manifest.read_text())['chapters']
if not chapters or any(not isinstance(m['chapter'],int) or m['chapter']<1 or not isinstance(m['bytes'],int) or m['bytes']<1 or not isinstance(m['sha256'],str) or len(m['sha256'])!=64 or any(c not in '0123456789abcdef' for c in m['sha256']) for m in chapters) or len({m['chapter'] for m in chapters})!=len(chapters):raise ValueError('Некорректный манифест глав')
for m in chapters:
 f=source/f'{m["chapter"]}.mp3'
 if f.stat().st_size!=m['bytes'] or hashlib.file_digest(f.open('rb'),'sha256').hexdigest()!=m['sha256']:raise ValueError(f'Несовпадение файла {f}')
if not a.upload:
 print(f'Проверены все {len(chapters)} исходных MP3. Для загрузки используйте --upload.');raise SystemExit(0)
repo='Pr3D170R/audioteka-My';tag='audio-library-old'
# Explicit release credentials take precedence over the connector's Git token.
gh_env=os.environ.copy()
token_name=next((name for name in ('AUDIO_GITHUB_UPLOAD_TOKEN','AUDIO_GITHUB_TOKEN','GH_TOKEN','GITHUB_TOKEN') if gh_env.get(name)),None)
if token_name:
 gh_env['GH_TOKEN']=gh_env[token_name]
else:
 token_name='gh credential store'
def api(path):return json.loads(subprocess.check_output(['gh','api',path],text=True,env=gh_env))
release=api(f'repos/{repo}/releases/tags/{tag}')
def load_assets():
 result={};page=1
 while True:
  items=api(f'repos/{repo}/releases/{release["id"]}/assets?per_page=100&page={page}')
  result.update({item['name']:item for item in items})
  if len(items)<100:return result
  page+=1
assets=load_assets()
def verified_asset(name,blob):
 size=len(blob);digest=hashlib.sha256(blob).hexdigest()
 if name not in assets:
  print('Загрузка',name,flush=True)
  endpoint=f'https://uploads.github.com/repos/{repo}/releases/{release["id"]}/assets?name={name}'
  # Explicit host and GH_TOKEN are necessary for the HTTP-secret binding.
  result=subprocess.run(['gh','api',endpoint,'--method','POST','-H','Content-Type: application/octet-stream','--input','-'],input=blob,env=gh_env,capture_output=True)
  if result.returncode:raise SystemExit(f'Не удалось загрузить {name}: '+result.stderr.decode().strip()+'. Манифест не обновлён; запуск можно повторить.')
  assets[name]=json.loads(result.stdout)
 asset=assets[name]
 if asset['size']!=size:raise ValueError(f'В Releases уже есть другой файл {name}; перезапись запрещена')
 if asset.get('digest'):
  if asset['digest']!='sha256:'+digest:raise ValueError(f'Не совпадает удалённый SHA-256 {name}')
 else:
  downloaded=subprocess.check_output(['gh','api',f'repos/{repo}/releases/assets/{asset["id"]}','-H','Accept: application/octet-stream'],env=gh_env)
  if hashlib.sha256(downloaded).hexdigest()!=digest:raise ValueError(f'Не совпадает удалённый SHA-256 {name}')
 return {'id':asset['id'],'size':size,'sha256':digest}
entries={}
for m in chapters:
 name=f'{m["chapter"]}.mp3';path=source/name
 # Existing whole files are retained. For new large uploads the secret proxy's
 # request limit requires bounded parts; the Worker already streams parts as MP3.
 if name in assets or m['bytes']<=9_000_000:
  entries[name]=verified_asset(name,path.read_bytes())
 else:
  parts=[]
  with path.open('rb') as audio:
   while blob:=audio.read(6_000_000):
    parts.append(verified_asset(f'{name}.part{len(parts):03d}',blob))
  if sum(part['size'] for part in parts)!=m['bytes']:raise ValueError(f'Размер частей {name}')
  entries[name]={'size':m['bytes'],'sha256':m['sha256'],'parts':parts}
 print('Проверена глава',m['chapter'],flush=True)
manifest=ROOT/'release-assets.json';data=json.loads(manifest.read_text());data.update(entries)
temporary=manifest.with_suffix('.tmp');temporary.write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n');temporary.replace(manifest)
# Build separately after catalogue/cues metadata have also been updated.
print(f'Загружены и проверены {len(chapters)} глав. Обновлён release-assets.json. Пересоберите каталог перед публикацией Worker.')
