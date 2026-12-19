"""Restore static media from the existing private player or a local copy."""
import argparse
import getpass
import http.cookiejar
import json
from pathlib import Path
import re
import shutil
import urllib.request

parser = argparse.ArgumentParser(description=__doc__)
source = parser.add_mutually_exclusive_group(required=True)
source.add_argument('--url')
source.add_argument('--from-directory', type=Path)
args = parser.parse_args()
root = Path(__file__).resolve().parent
manifest = json.loads((root / 'media.json').read_text())
target = root / 'public'

if args.url:
    url = args.url.rstrip('/')
    if not url.startswith('https://'):
        parser.error('Use the HTTPS address of the existing player.')
    client = urllib.request.build_opener(
        urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar())
    )
    body = json.dumps({'key': getpass.getpass('Ключ входа в плеер: ')}).encode()
    request = urllib.request.Request(
        url + '/login', body, {'Content-Type': 'application/json', 'Origin': url}
    )
    with client.open(request, timeout=60) as response:
        if not json.load(response).get('ok'):
            raise RuntimeError('Не удалось войти в плеер.')

for name, size in manifest.items():
    path = target / name
    if path.is_file() and path.stat().st_size == size:
        continue
    temporary = path.with_suffix('.partial')
    if args.from_directory:
        shutil.copyfile(args.from_directory / name, temporary)
    elif name.endswith('.mp3'):
        with client.open(url + '/' + name, timeout=90) as response, temporary.open('wb') as file:
            shutil.copyfileobj(response, file)
    else:
        bundle, number = re.fullmatch(r'(.+\.zip)(\d+)\.bin', name).groups()
        start = int(number) * 16_000_000
        with client.open(url + '/' + bundle, timeout=120) as response, temporary.open('wb') as file:
            remaining = start
            while remaining:
                chunk = response.read(min(1024 * 1024, remaining))
                if not chunk:
                    raise RuntimeError(f'{bundle}: неполный архив')
                remaining -= len(chunk)
            remaining = size
            while remaining:
                chunk = response.read(min(1024 * 1024, remaining))
                if not chunk:
                    raise RuntimeError(f'{bundle}: неполный архив')
                file.write(chunk)
                remaining -= len(chunk)
    if temporary.stat().st_size != size:
        raise RuntimeError(f'{name}: размер отличается от сохранённой версии')
    temporary.replace(path)
    print(name, flush=True)

print(f'Готово: {len(manifest)} файлов.')
