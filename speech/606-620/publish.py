"""Validate and append legacy chapters to the existing private GitHub Release."""
import argparse,hashlib,json,subprocess,os
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
p=argparse.ArgumentParser(description=__doc__)
p.add_argument('--audio-dir',required=True,type=Path)
p.add_argument('--upload',action='store_true',help='Upload missing assets, verify, then update release-assets.json')
a=p.parse_args();source=a.audio_dir.resolve()
chapters=json.loads((Path(__file__).parent/'audio-manifest.json').read_text())['chapters']
for m in chapters:
 f=source/f'{m["chapter"]}.mp3'
 if f.stat().st_size!=m['bytes'] or hashlib.file_digest(f.open('rb'),'sha256').hexdigest()!=m['sha256']:raise ValueError(f'Несовпадение файла {f}')
if not a.upload:
 print('Проверены все 15 исходных MP3. Для загрузки используйте --upload.');raise SystemExit(0)
repo='Pr3D170R/audioteka-My';tag='audio-library-old'
# An optional runtime secret can authorize the uploads host separately from the connector.
gh_env=os.environ.copy()
if os.environ.get('AUDIO_GITHUB_UPLOAD_TOKEN'):
 gh_env['GH_TOKEN']=os.environ['AUDIO_GITHUB_UPLOAD_TOKEN']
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
missing=[]
for m in chapters:
 name=f'{m["chapter"]}.mp3'
 if name in assets:
  old=assets[name]
  if old['size']!=m['bytes']:raise ValueError(f'В Releases уже есть другой файл {name}; перезапись запрещена')
  digest=old.get('digest')
  if digest and digest!='sha256:'+m['sha256']:raise ValueError(f'Не совпадает SHA-256 {name}')
 else:missing.append(str(source/name))
if missing:subprocess.run(['gh','release','upload',tag,*missing,'--repo',repo],check=True,env=gh_env)
assets=load_assets()
entries={}
for m in chapters:
 name=f'{m["chapter"]}.mp3';asset=assets[name]
 if asset['size']!=m['bytes']:raise ValueError(name)
 digest=asset.get('digest')
 if digest:
  if digest!='sha256:'+m['sha256']:raise ValueError(f'Не совпадает удалённый SHA-256 {name}')
 else:
  # Older API responses omit digest. Validate the downloaded bytes before recording an ID.
  data=subprocess.check_output(['gh','api',f'repos/{repo}/releases/assets/{asset["id"]}','-H','Accept: application/octet-stream'],env=gh_env)
  if hashlib.sha256(data).hexdigest()!=m['sha256']:raise ValueError(f'Не совпадает удалённый SHA-256 {name}')
 entries[name]={'id':asset['id'],'size':m['bytes'],'sha256':m['sha256']}
manifest=ROOT/'release-assets.json';data=json.loads(manifest.read_text());data.update(entries)
temporary=manifest.with_suffix('.tmp');temporary.write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n');temporary.replace(manifest)
subprocess.run(['python','build.py'],cwd=ROOT,check=True)
print('Загружены и проверены главы 606–620. Обновлён release-assets.json. Теперь можно публиковать Worker.')
