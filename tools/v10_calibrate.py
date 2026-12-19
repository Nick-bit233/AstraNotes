"""Calibrate V10 on local MASTER transcriptions. Only aggregate data ships."""

from .v10_official import *
from ndua import hand_motion as hm
import numpy as np


def values(data):
    for r in data['flights']:
        for what in ('speed', 'turn', 'reach', 'distance'):
            if r[what] > 0:
                yield r['family'] + '.' + what, r[what]
    for r in data['cross']:
        for what in ('duration', 'depth', 'load'):
            yield what, r[what]
    for r in data['starts']:
        yield 'contrast', r['contrast']
        yield 'leadPenalty', max(0, r['preferred']['entry'] - r['other']['entry'])
    for r in data['chords']:
        yield 'detour', r['detour']


def thresholds(files):
    pools = defaultdict(list)
    sheets = Counter()
    for r, data in files:
        if r['split'] != 'fit':
            continue
        for group in (r['stratum'], tier(r['level']) + '-all', 'all-all'):
            sheets[group] += 1
            for what, v in values(data):
                pools[group, what].append(v)
    table = defaultdict(dict)
    for (key, what), items in pools.items():
        table[key][what] = dict(
            n=len(items), q=[round(float(u), 4) for u in np.percentile(items, [50, 90, 95, 99])]
        )
    return dict(version=10, solver=files[0][0]['version'], sheets=sheets, quantiles=table)


def run():
    sample = required(OUT / 'sample.json')
    data = {}
    stats = {}
    while True:
        for row in sample:
            uid = row['id']
            path = OUT / (uid + '.z')
            if uid in data or not path.exists():
                continue
            try:
                doc = json.loads(zlib.decompress(path.read_bytes()))
            except zlib.error:
                continue
            ok = doc['fullChart']['isExecutable']
            stats[uid] = dict(row, usable=ok)
            if not ok:
                data[uid] = None
                continue
            data[uid] = (dict(row, version=doc['version']), hm.extract(doc))
            if len(data) % 25 == 0:
                print('Features', len(data), flush=True)
        if (OUT / 'results.json').is_file():
            rows = required(OUT / 'results.json')
            if all(r['id'] in data or r.get('error') for r in rows):
                break
        time.sleep(4)
    files = [v for v in data.values() if v]
    assert len(files) >= 72
    profile = thresholds(files)
    print('Calibration', profile['sheets'])
    write(ROOT / 'ndua/hand_profile.json', profile)
    (OUT / 'features.z').write_bytes(
        zlib.compress(json.dumps(files, separators=(',', ':')).encode(), 1)
    )
    print('overall', [(k, v['n'], v['q'][2:]) for k, v in profile['quantiles']['all-all'].items()])


if __name__ == '__main__':
    run()
