"""Check every completed chapter and the independent Release asset inventory."""
import collections
import json
from run_release_batch import ROOT, Releases, save
from performance import fingerprint


def main():
    remote = Releases()
    tags = ('audio-old-701-750','audio-old-751-800','audio-studio-cache-701-750','audio-studio-cache-751-800')
    index = {}
    for tag in tags:
        remote.release(tag)
        index.update((asset['id'],asset) for asset in remote.assets[tag].values())
    inventory = json.loads((ROOT/'voice-inventory.json').read_text())
    dependencies = json.loads((ROOT/'701/report.json').read_text())['dependencies']
    rows = []
    ids = set()
    for n in range(701,801):
        folder = ROOT/str(n)
        prepared, plan, report, timings, cues, receipt = [json.loads((folder/name).read_text()) for name in (
            'prepared.json','performance.json','report.json','timings.json','cues.json','published.json')]
        for key,value in (('prepared_sha256',fingerprint(prepared)),('performance_sha256',fingerprint(plan))):
            assert report[key] == receipt[key] == value, (n,key)
        assert report['dependencies']['model'] == inventory['model_sha256'], n
        assert report['dependencies'] == dependencies, (n,'synthesis dependencies changed')
        assert receipt['audio']['sha256'] == report['audio_sha256'], n
        assert receipt['full_decode_checked'], n
        assert len(timings) == len(cues) == len(prepared['segments']), n
        for i,(segment,timing,cue) in enumerate(zip(prepared['segments'],timings,cues)):
            assert (timing['id'],timing['role'],timing['display']) == (segment['id'],segment['role'],segment['display']), (n,i)
            assert cue == [timing['start'],segment['display']], (n,i)
            assert 0 <= timing['start'] < report['duration'] and timing['duration'] > 0, (n,i)
            assert not i or timing['start'] >= timings[i-1]['start'] + timings[i-1]['duration'] - .001, (n,i)
        assert plan['voices']['n'] == ['man10.pt',1.0], n
        for role,(voice,_) in plan['voices'].items():
            assert voice in inventory['voices'], (n,role,voice)
        for kind in ('audio','cache'):
            entry = receipt[kind]
            parts = entry.get('parts',[entry])
            assert sum(p['size'] for p in parts) == entry['size'], (n,kind)
            for part in parts:
                assert part['id'] not in ids, (n,'asset ID reused')
                ids.add(part['id'])
                remote.check(index[part['id']],part['size'],part['sha256'])
        characters = sum(len(s['tts']) for s in prepared['segments'])
        ratio = characters/report['duration']
        assert 5 < ratio < 45, (n,'implausible speech duration',ratio)
        rows.append({'chapter':n,'duration':report['duration'],'segments':len(cues),
                     'audio_bytes':receipt['audio']['size'],'cache_bytes':receipt['cache']['size'],
                     'audio_sha256':report['audio_sha256'],'characters_per_second':ratio,
                     'roles':dict(collections.Counter(t['role'] for t in timings))})
    summary = {'chapters':len(rows),'first':701,'last':800,'asset_parts_verified':len(ids),
               'duration_seconds':sum(r['duration'] for r in rows),
               'audio_bytes':sum(r['audio_bytes'] for r in rows),
               'cache_bytes':sum(r['cache_bytes'] for r in rows),
               'checks':['all 100 input fingerprints match rendered reports','all segment text, roles and cues match',
                         'all MP3 fully decoded before upload','all asset sizes and SHA-256 verified against Release inventory',
                         'all legacy voice identities pinned','narrator remains man10.pt'],
               'listening_review':'pending_user', 'results':rows}
    save(ROOT/'audio-audit.json',summary)
    print(json.dumps({k:v for k,v in summary.items() if k != 'results'},ensure_ascii=False),flush=True)


if __name__ == '__main__':
    main()
