"""Activate verified receipts in this branch's catalogue, without deployment."""
import json
from pathlib import Path
import re
import subprocess
from run_release_batch import ROOT, REPO, BRANCH, save
from performance import fingerprint


def main():
    branch = subprocess.check_output(['git', 'branch', '--show-current'], cwd=REPO, text=True).strip()
    if branch != BRANCH:
        raise ValueError('Run in the preparation branch only; user merges main')
    assets = json.loads((REPO/'release-assets.json').read_text())
    media = json.loads((REPO/'media.json').read_text())
    previous = json.loads((REPO/'additional-chapters.json').read_text())
    chapters = []
    cues = {}
    for n in range(701, 801):
        folder = ROOT/str(n)
        receipt = json.loads((folder/'published.json').read_text())
        report = json.loads((folder/'report.json').read_text())
        prepared, plan = [json.loads((folder/name).read_text()) for name in ('prepared.json','performance.json')]
        for key, value in (('prepared_sha256',fingerprint(prepared)),('performance_sha256',fingerprint(plan))):
            if receipt[key] != value or report[key] != value:
                raise ValueError(f'{n}: stale audio or backup')
        audio = receipt['audio']
        if not receipt['full_decode_checked'] or audio['sha256'] != report['audio_sha256']:
            raise ValueError(f'{n}: audio was not verified')
        cues[n] = (folder/'cues.json').read_bytes()
        rows = json.loads(cues[n])
        if len(rows) != len(prepared['segments']) or [r[1] for r in rows] != [s['display'] for s in prepared['segments']]:
            raise ValueError(f'{n}: incomplete cue text')
        if any(not 0 <= t < report['duration'] or i and t < rows[i-1][0] for i,(t,_) in enumerate(rows)):
            raise ValueError(f'{n}: invalid cue timing')
        name = f'{n}.mp3'
        if name in assets and assets[name] != audio:
            raise ValueError(f'{n}: existing audio would be replaced')
        assets[name] = audio
        media[name] = audio['size']
        title = re.sub(r'^Глава\s+\d+\.\s*','',prepared['paragraphs'][0]['corrected'])
        chapters.append({'number':n, 'title':title, 'duration':report['duration']})
    retained = [r for r in previous if r['number'] < 701 or r['number'] > 800]
    merged = sorted(retained + chapters, key=lambda r:r['number'])
    # No catalogue mutation until the complete requested range has passed.
    save(REPO/'release-assets.json', assets)
    save(REPO/'media.json', media)
    save(REPO/'additional-chapters.json', merged)
    for n, blob in cues.items():
        (REPO/'public/cues'/f'{n}.json').write_bytes(blob)
    print('Prepared 100 audio entries and cue files in feature branch. Build and test before requesting user merge.')


if __name__ == '__main__':
    main()
