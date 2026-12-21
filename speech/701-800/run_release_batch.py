"""Bounded, resumable legacy rendering. Never merges main or deploys the site.

Audio and lossless PCM caches go to GitHub Releases; verified receipts and cues
stay on the preparation branch. One chapter is kept on disk at a time.
"""
import argparse
from contextlib import contextmanager
import fcntl
import gzip
import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
import time

ROOT = Path(__file__).resolve().parent
REPO = ROOT.parents[1]
GITHUB = 'Pr3D170R/audioteka-My'
BRANCH = 'feature/legacy-chapters-701-800'
PART = 6_000_000
sys.path.insert(0, str(ROOT.parent / 'textprep'))
from performance import fingerprint
from render import file_hash
from record_audio import record


@contextmanager
def repository_lock():
    # Shared by disjoint rendering ranges. Do not lose batch.json updates or
    # race git's index when a second process checkpoints its finished chapter.
    with (ROOT/'.batch.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(lock, fcntl.LOCK_UN)


def save(path, value):
    temporary = path.with_suffix(path.suffix + '.tmp')
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n')
    temporary.replace(path)


class Releases:
    def __init__(self):
        self.env = os.environ.copy()
        key = next((k for k in ('AUDIO_GITHUB_UPLOAD_TOKEN', 'AUDIO_GITHUB_TOKEN') if self.env.get(k)), None)
        if not key:
            raise RuntimeError('Explicit AUDIO_GITHUB_UPLOAD_TOKEN or AUDIO_GITHUB_TOKEN required')
        self.env['GH_TOKEN'] = self.env[key]
        self.releases = {}
        self.assets = {}

    def api(self, endpoint, data=None):
        cmd = ['gh', 'api', endpoint]
        if data is not None:
            cmd += ['--method', 'POST', '--input', '-']
        p = subprocess.run(cmd, input=json.dumps(data).encode() if data is not None else None,
                           capture_output=True, env=self.env, timeout=90)
        if p.returncode:
            raise RuntimeError(p.stderr.decode()[-1500:])
        return json.loads(p.stdout)

    def release(self, tag):
        if tag in self.releases:
            return self.releases[tag]
        try:
            result = self.api(f'repos/{GITHUB}/releases/tags/{tag}')
        except RuntimeError as error:
            if '404' not in str(error):
                raise
            result = self.api(f'repos/{GITHUB}/releases', {
                'tag_name': tag, 'target_commitish': BRANCH, 'name': tag,
                'prerelease': True, 'make_latest': 'false',
                'body': 'Legacy chapters 701–800. Staging assets; site activation follows user merge. '
                        'Lossless caches are backups, not browser audio. See speech/701-800 in the preparation branch.'})
        self.releases[tag] = result['id']
        self.refresh(tag)
        return result['id']

    def refresh(self, tag):
        assets = {}
        page = 1
        while True:
            rows = self.api(f'repos/{GITHUB}/releases/{self.releases[tag]}/assets?per_page=100&page={page}')
            assets.update((x['name'], x) for x in rows)
            if len(rows) < 100:
                break
            page += 1
        self.assets[tag] = assets

    def asset(self, tag, name, blob):
        release_id = self.release(tag)
        digest = hashlib.sha256(blob).hexdigest()
        for attempt in range(4):
            item = self.assets[tag].get(name)
            if item is not None:
                break
            p = subprocess.run(['gh', 'api', f'https://uploads.github.com/repos/{GITHUB}/releases/{release_id}/assets?name={name}',
                                '--method', 'POST', '-H', 'Content-Type: application/octet-stream', '--input', '-'],
                               input=blob, capture_output=True, env=self.env, timeout=120)
            if p.returncode == 0:
                item = json.loads(p.stdout)
                self.assets[tag][name] = item
                break
            self.refresh(tag)  # A timeout may have happened after GitHub accepted the file.
            if attempt == 3 and name not in self.assets[tag]:
                raise RuntimeError(f'Upload {name} failed: {p.stderr.decode()[-1000:]}')
        if item is None:
            item = self.assets[tag][name]
        self.check(item, len(blob), digest)
        return {'id': item['id'], 'size': len(blob), 'sha256': digest}

    def check(self, item, size, digest):
        if item['size'] != size:
            raise ValueError(f'Existing asset {item["id"]} has a different size; no overwrite')
        if item.get('digest'):
            if item['digest'] != 'sha256:' + digest:
                raise ValueError(f'Existing asset {item["id"]} has a different digest; no overwrite')
        else:
            p = subprocess.run(['gh', 'api', f'repos/{GITHUB}/releases/assets/{item["id"]}', '-H',
                                'Accept: application/octet-stream'], env=self.env, capture_output=True, check=True, timeout=120)
            if hashlib.sha256(p.stdout).hexdigest() != digest:
                raise ValueError('Downloaded asset digest mismatch')

    def verify_receipt(self, entry):
        for part in entry.get('parts', [entry]):
            item = self.api(f'repos/{GITHUB}/releases/assets/{part["id"]}')
            self.check(item, part['size'], part['sha256'])

    def blob(self, tag, name, blob):
        if len(blob) <= PART:
            return self.asset(tag, name, blob)
        parts = [self.asset(tag, name + f'.part{i:03d}', blob[offset:offset+PART])
                 for i, offset in enumerate(range(0, len(blob), PART))]
        return {'size': len(blob), 'sha256': hashlib.sha256(blob).hexdigest(), 'parts': parts}


def archive(cache, output):
    """Deterministic lossless backup in RAM, without another disk-sized copy."""
    buffer = io.BytesIO()
    with gzip.GzipFile(fileobj=buffer, mode='wb', filename='', mtime=0) as compressed:
        with tarfile.open(fileobj=compressed, mode='w|', format=tarfile.PAX_FORMAT) as tar:
            files = [(f, 'cache/' + f.name) for f in sorted(cache.iterdir()) if f.is_file()]
            files += [(output / name, name) for name in ('manifest.json', 'report.json', 'timings.json', 'takes.json')]
            for path, name in files:
                info = tar.gettarinfo(str(path), arcname=name)
                info.mtime = info.uid = info.gid = 0
                info.uname = info.gname = ''
                with path.open('rb') as stream:
                    tar.addfile(info, stream)
    return buffer.getvalue()


def checkpoint(last):
    with repository_lock():
        _checkpoint(last)


def _checkpoint(last):
    branch = subprocess.check_output(['git', 'branch', '--show-current'], cwd=REPO, text=True).strip()
    if branch != BRANCH:
        raise ValueError('Refusing to checkpoint outside the preparation branch')
    subprocess.run(['git', 'add', 'speech/701-800'], cwd=REPO, check=True)
    changed = subprocess.run(['git', 'diff', '--cached', '--quiet'], cwd=REPO).returncode
    if changed:
        subprocess.run(['git', 'commit', '-m', f'Render and back up legacy chapters through {last}'], cwd=REPO, check=True)
    subprocess.run(['git', 'push', 'origin', 'HEAD:' + BRANCH], cwd=REPO, check=True, timeout=120)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--model-root', type=Path, required=True)
    p.add_argument('--work', type=Path, required=True)
    p.add_argument('--first', type=int, default=701)
    p.add_argument('--last', type=int, default=800)
    a = p.parse_args()
    if not 701 <= a.first <= a.last <= 800:
        p.error('Expected a range within 701–800')
    if subprocess.check_output(['git', 'branch', '--show-current'], cwd=REPO, text=True).strip() != BRANCH:
        raise ValueError('Select the preparation branch first')
    a.work.mkdir(parents=True, exist_ok=True)
    subprocess.run([sys.executable, str(ROOT/'verify.py'), *map(str, range(a.first, a.last+1))], check=True)
    releases = Releases()
    engine = None
    from native_synth import NativeSynth
    from studio import synthesize, assemble, player
    state = {'range': [a.first, a.last], 'chapters': {}}
    state_path = a.work/f'release-job-{a.first}-{a.last}.json'
    for n in range(a.first, a.last + 1):
        folder, output = ROOT / str(n), a.work / str(n)
        output.mkdir(exist_ok=True)
        data, plan = [json.loads((folder/name).read_text()) for name in ('prepared.json', 'performance.json')]
        identity = {'prepared_sha256': fingerprint(data), 'performance_sha256': fingerprint(plan)}
        receipt_path = folder / 'published.json'
        if receipt_path.exists():
            receipt = json.loads(receipt_path.read_text())
            if any(receipt[k] != v for k, v in identity.items()):
                raise ValueError(f'{n}: receipt belongs to different inputs')
            releases.verify_receipt(receipt['audio'])
            releases.verify_receipt(receipt['cache'])
            state['chapters'][str(n)] = {'state': 'uploaded_verified', 'resumed': True}
            save(state_path, state)
            print(f'{n}: verified existing remote audio and lossless cache', flush=True)
            continue
        # Chapter 701 was produced by the original batch command in this shared cache.
        cache = a.work/'cache' if n == 701 and (a.work/'cache').is_dir() else output/'cache'
        cache.mkdir(exist_ok=True)
        valid = False
        if (output/'report.json').exists() and (output/'chapter.mp3').exists():
            report = json.loads((output/'report.json').read_text())
            valid = all(report.get(k) == v for k,v in identity.items()) and file_hash(output/'chapter.mp3') == report['audio_sha256']
        if not valid:
            free = shutil.disk_usage(a.work).free
            if free < 100_000_000:
                raise RuntimeError(f'{n}: less than 100 MB free before rendering; preserved all files')
            state['chapters'][str(n)] = {'state': 'rendering'}
            save(state_path, state)
            print(f'{n}: rendering reviewed legacy voices; free={free//1_000_000} MB', flush=True)
            started = time.perf_counter()
            engine = engine or NativeSynth(a.model_root)
            rows, stats = synthesize(data, plan, a.model_root, cache, engine=engine)
            report, timings, exports = assemble(rows, cache, output)
            report.update(stats, **identity, audio_sha256=file_hash(output/'chapter.mp3'), wall_seconds=time.perf_counter()-started)
            for name, value in (('report', report), ('timings', timings), ('manifest', rows), ('takes', exports)):
                save(output/(name+'.json'), value)
            player(output, timings, exports)
        with repository_lock():
            record(n, output)
        half = '701-750' if n <= 750 else '751-800'
        print(f'{n}: backing up MP3 and lossless cache', flush=True)
        audio = releases.blob('audio-old-'+half, f'{n}.mp3', (output/'chapter.mp3').read_bytes())
        audio['duration'] = report['duration']
        backup = releases.blob('audio-studio-cache-'+half, f'{n}-studio-cache.tar.gz', archive(cache, output))
        receipt = {**identity, 'audio': audio, 'cache': backup, 'audio_tag': 'audio-old-'+half,
                   'cache_tag': 'audio-studio-cache-'+half, 'full_decode_checked': True,
                   'listening_review': 'pending_user'}
        save(receipt_path, receipt)  # Durable asset IDs and hashes BEFORE deleting local derivations.
        with repository_lock():
            batch = json.loads((ROOT/'batch.json').read_text())
            next(x for x in batch['chapters'] if x['chapter']==n).update(status='uploaded_verified')
            save(ROOT/'batch.json', batch)
        (output/'chapter.mp3').unlink()
        shutil.rmtree(cache)
        state['chapters'][str(n)] = {'state': 'uploaded_verified', 'duration': report['duration']}
        save(state_path, state)
        print(f'{n}: COMPLETE {report["duration"]:.1f}s; remote checks passed; free={shutil.disk_usage(a.work).free//1_000_000} MB', flush=True)
        if n % 10 == 0 or n == a.last:
            checkpoint(n)
    print('ALL REQUESTED CHAPTERS VERIFIED. Main and live site were not changed.', flush=True)


if __name__ == '__main__':
    main()
