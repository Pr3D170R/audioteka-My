"""Upload one chapter and publish it from current, isolated Git sources."""
from pathlib import Path
import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time

from publication import PublicationError, PublicationRepository, publish_revision, read_json, write_json

ROOT = Path(os.environ.get('AUDIO_WORKSPACE', '/workspace/work'))
REPOSITORY = 'Pr3D170R/audioteka-My'


def command(args, input=None, cwd=None, environment=None):
    result = subprocess.run(args, input=input, env=environment, cwd=cwd,
                            capture_output=True, text=True, timeout=600)
    if result.returncode:
        raise PublicationError(result.stderr[:2000] or result.stdout[-2000:])
    return result.stdout


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('chapter', type=int)
    parser.add_argument('--repo-dir', type=Path, default=Path(__file__).resolve().parents[2])
    parser.add_argument('--audio-dir', type=Path, default=ROOT / 'film-output')
    parser.add_argument('--branch', default='feature/film-500-605')
    parser.add_argument('--base-branch', default='main')
    parser.add_argument('--wrangler', type=Path)
    parser.add_argument('--extra-assets-dir', type=Path, default=ROOT / 'shelf/public')
    parser.add_argument('--reader-key-file', type=Path, default=ROOT / 'owner.key')
    parser.add_argument('--verify-url', default='https://my-audio-shelf-f42350.audio-f42350.workers.dev')
    parser.add_argument('--dry-run', action='store_true', help='Build and check existing assets without uploading, pushing or deploying')
    args = parser.parse_args()
    repository = PublicationRepository(args.repo_dir, args.branch, args.base_branch)
    repository.require_clean()
    n = args.chapter
    if n < 1:
        raise PublicationError('Номер главы должен быть положительным.')
    audio = args.audio_dir / f'{n}-film.mp3'
    audit = read_json(args.audio_dir / f'{n}.json')
    if hashlib.sha256(audio.read_bytes()).hexdigest() != audit['sha256']:
        raise PublicationError('Аудиофайл не совпадает с контрольной суммой аудита.')
    env = os.environ.copy()
    token = env.get('AUDIO_GITHUB_UPLOAD_TOKEN') or env.get('AUDIO_GITHUB_TOKEN')
    if token:
        env['GH_TOKEN'] = token
    repo = REPOSITORY

    def api(path):
        for attempt in range(3):
            try:
                return json.loads(command(['gh', 'api', path], environment=env))
            except PublicationError as error:
                if attempt == 2 or not any(code in str(error) for code in ('HTTP 502', 'HTTP 503', 'HTTP 504')):
                    raise
                time.sleep(3 * (attempt + 1))

    def assets_for(release):
        result = {}
        for page in range(1, 100):
            batch = api(f'repos/{repo}/releases/{release}/assets?per_page=100&page={page}')
            result.update({asset['name']: asset for asset in batch})
            if len(batch) < 100:
                return result
        raise PublicationError('Too many release assets')

    release = api(f'repos/{repo}/releases/tags/audio-library-film')
    assets = assets_for(release['id'])
    files = []
    try:
        if audio.stat().st_size > 8000000:
            with audio.open('rb') as stream:
                index = 0
                while data := stream.read(7000000):
                    path = audio.with_name(audio.name + '.part' + str(index))
                    path.write_bytes(data)
                    files.append(path)
                    index += 1
        else:
            files = [audio]
        uploaded = []
        for path in files:
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
            if path.name not in assets:
                if args.dry_run:
                    raise PublicationError('Dry run requires an already uploaded asset: ' + path.name)
                command(['gh', 'release', 'upload', 'audio-library-film', str(path), '--repo', repo],
                        environment=env)
                assets = assets_for(release['id'])
            asset = assets[path.name]
            if asset['size'] != path.stat().st_size or asset.get('digest') != 'sha256:' + digest:
                raise PublicationError('Release file differs: ' + path.name)
            uploaded.append({'id': asset['id'], 'size': asset['size'], 'sha256': digest})
    except Exception:
        for path in files:
            if path != audio:
                path.unlink(missing_ok=True)
        raise
    entry = {'size': audio.stat().st_size, 'sha256': audit['sha256'], 'duration': audit['duration']}
    if len(uploaded) == 1 and files[0] == audio:
        entry['id'] = uploaded[0]['id']
    else:
        entry['parts'] = uploaded

    wrangler = (args.wrangler or args.repo_dir / 'node_modules/.bin/wrangler').resolve()
    env['WRANGLER_SEND_METRICS'] = 'false'
    if (ROOT / 'cfhome/.config').is_dir():
        env.setdefault('XDG_CONFIG_HOME', str(ROOT / 'cfhome/.config'))
    checkpoint_path = args.audio_dir / f'{n}.{"dry-run" if args.dry_run else "publication"}.json'

    def checkpoint(value):
        write_json(checkpoint_path, value)

    def build(folder):
        command([sys.executable, 'build.py'], cwd=folder, environment=env)
        for source in ('worker.js', 'release-audio.js', 'public/sw.js'):
            if (folder / source).exists():
                command(['node', '--check', source], cwd=folder, environment=env)
        # Check external runtime files before creating a publication commit.
        archive_chunks(folder)
        # Compile from this worktree, using dependencies without copying old sources.
        command([str(wrangler), 'deploy', '--dry-run', '--outdir', str(folder / '.publication-build')],
                cwd=folder, environment=env)
        shutil.rmtree(folder / '.publication-build')

    def archive_chunks(folder):
        # Legacy ZIP chunks are external runtime data. Never copy a source directory.
        chunks = []
        zips = read_json(folder / 'zips.json')
        for name, size in zips.items():
            if Path(name).name != name or size < 0:
                raise PublicationError('Некорректное имя или размер ZIP в каталоге.')
            for index, offset in enumerate(range(0, size, 16000000)):
                filename = f'{name}{index}.bin'
                source = args.extra_assets_dir / filename
                expected = min(16000000, size - offset)
                if not source.is_file() or source.stat().st_size != expected:
                    raise PublicationError(f'Отсутствует или повреждён архив {filename}. Публикация остановлена.')
                chunks.append(source)
        return chunks

    def restore_archive_chunks(folder):
        for source in archive_chunks(folder):
            filename = source.name
            destination = folder / 'public' / filename
            if destination.exists():
                raise PublicationError(f'Архив неожиданно присутствует в исходниках: {filename}')
            try:
                os.link(source, destination)
            except OSError:
                shutil.copyfile(source, destination)

    def deploy(folder, sha):
        restore_archive_chunks(folder)
        output = command([str(wrangler), 'deploy', '--keep-vars', '--message', f'Git {sha}'],
                         cwd=folder, environment=env)
        print(output, flush=True)
        match = re.search(r'Current Version ID:\s*(\S+)', output)
        return {'worker_version_id': match.group(1) if match else None}

    def verify(expected):
        sys.path.insert(0, str(ROOT / 'httpdeps'))
        import requests
        url = args.verify_url.rstrip('/')
        with requests.Session() as session:
            session.headers['Origin'] = url
            session.post(url + '/login', json={'key': args.reader_key_file.read_text()}, timeout=45).raise_for_status()
            try:
                for start in (0, audio.stat().st_size // 2, max(0, audio.stat().st_size - 1000)):
                    end = min(start + 999, audio.stat().st_size - 1)
                    response = session.get(url + f'/film/{n}.mp3', headers={'Range': f'bytes={start}-{end}'}, timeout=60)
                    with audio.open('rb') as stream:
                        stream.seek(start)
                        if response.status_code != 206 or response.content != stream.read(end - start + 1):
                            raise PublicationError('Опубликованное аудио не прошло проверку диапазона.')
                response = session.get(url + '/audio-variants', timeout=40)
                response.raise_for_status()
                if response.json()[str(n)]['size'] != expected['size']:
                    raise PublicationError('Размер главы в каталоге сайта не совпадает.')
            finally:
                session.post(url + '/logout', json={}, timeout=30)

    try:
        result = publish_revision(repository, n, entry, audit, build, deploy, verify,
                                  checkpoint, dry_run=args.dry_run)
    except Exception as error:
        current = read_json(checkpoint_path) if checkpoint_path.exists() else {}
        checkpoint({**current, 'stage': 'failed', 'error': str(error)})
        raise
    finally:
        for path in files:
            if path != audio:
                path.unlink(missing_ok=True)
    if args.dry_run:
        print('DRY RUN COMPLETE', n, result['base_main_sha'])
        return
    (args.audio_dir / f'{n}.published').write_text(result['deployed_sha'])
    print('PUBLISHED', n, result['deployed_sha'], flush=True)
    if n != 500:
        audio.unlink()
    # Keep verified segments for selective regeneration after editorial changes.


if __name__ == '__main__':
    main()
