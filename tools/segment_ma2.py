"""Text-only MA2 v1.05 research transcripts. Never load assets or executable directives."""

from collections import defaultdict, Counter
from math import gcd
from pathlib import Path
import xml.etree.ElementTree as ET
import zipfile

from ndua import knowledge as kb
from ndua.patterns import norm

NAME = 'mai-chart-collection'
URL = 'https://github.com/MerryMing/mai-chart-collection/blob/'
ARCHIVES = [
    ('ma2-circle.zip', '1.60-CiRCLE'),
    ('ma2-circle-plus.zip', '1.65-CiRCLE-PLUS'),
    ('ma2-texts.zip', 'main'),
]
SIGNS = {
    'SI_': '-',
    'SV_': 'v',
    'SUL': 'p',
    'SUR': 'q',
    'SXL': 'pp',
    'SXR': 'qq',
    'SSL': 's',
    'SSR': 'z',
    'SF_': 'w',
}
MOD = {'NM': '', 'EX': 'x', 'BR': 'b', 'BX': 'bx'}


def shape(key, start):
    # MA2 encodes absolute direction. Simai inverts the glyph on the lower half.
    if key in ('SCR', 'SCL'):
        return '>' if (key == 'SCR') == (start in (1, 2, 7, 8)) else '<'
    if key in ('SLL', 'SLR'):
        return 'V' + str((start - 1 + (2 if key == 'SLR' else -2)) % 8 + 1)
    return SIGNS[key]


def duration(ticks):
    div = gcd(384, ticks)
    return f'[{384//div}:{ticks//div}]'


def convert(text):
    """Return derived Simai plus an independent MA2 tick/lane inventory."""
    cells = defaultdict(list)
    tempos = {}
    heads = {}
    slides = []
    pending = defaultdict(list)
    strikes = []
    settings = {}
    for line in text.splitlines():
        row = line.split()
        if not row:
            continue
        cmd = row[0]
        if cmd.startswith(('T_', 'TTM_')) or cmd in ('MET', 'GENERATED_BY'):
            continue
        if cmd in (
            'RESOLUTION',
            'VERSION',
            'FES_MODE',
            'BPM_DEF',
            'MET_DEF',
            'CLK_DEF',
            'COMPATIBLE_CODE',
        ):
            settings[cmd] = row[-1]
            continue
        tick = 384 * int(row[1]) + int(row[2])
        if not 0 <= tick <= 384 * 1000:
            raise ValueError('MA2 time range')
        if cmd == 'BPM':
            tempos[tick] = row[3]
            continue
        pad = int(row[3]) + 1
        prefix, typ = cmd[:2], cmd[2:]
        if not 1 <= pad <= 8:
            raise ValueError('MA2 key')
        if typ == 'STR':
            if (tick, pad) in heads:
                raise ValueError('ambiguous star')
            heads[tick, pad] = MOD[prefix]
        elif typ in ('TAP', 'HLD', 'TTP', 'THO'):
            touch, hold = typ in ('TTP', 'THO'), typ in ('HLD', 'THO')
            p = str(pad)
            modifier = MOD[prefix]
            if touch:
                ring, effect = row[5:7] if hold else row[4:6]
                p = 'C' if ring == 'C' else ring + p
                if effect == '1':
                    modifier += 'f'
            length = int(row[4]) if hold else 0
            cells[tick].append(p + modifier + ('h' + duration(length) if hold else ''))
            strikes.append((tick, p, length))
        else:
            wait, length, tail = int(row[4]), int(row[5]), int(row[6]) + 1
            segment = shape(typ, pad) + str(tail)
            if prefix == 'CN':
                matches = pending.pop((tick, pad), [])
                if wait or len(matches) != 1:
                    raise ValueError('ambiguous connection')
                path = matches[0]
                path['route'] += segment
                path['length'] += length
                path['tail'] = tail
            else:
                if wait != 96 or prefix not in ('BR', 'NM'):
                    raise ValueError('nonstandard slide wait or type')
                path = dict(
                    tick=tick, start=pad, route=segment, length=length, tail=tail, br=prefix == 'BR'
                )
                slides.append(path)
            pending[tick + wait + length, tail].append(path)
    if (
        settings.get('RESOLUTION') != '384'
        or settings.get('VERSION') != '1.05.00'
        or 0 not in tempos
    ):
        raise ValueError('unsupported MA2 clock')
    tracks = defaultdict(list)
    traces = []
    for path in slides:
        t, p = path['tick'], path['start']
        tracks[t, p].append(path['route'] + ('b' if path['br'] else '') + duration(path['length']))
        traces.append((t, str(p), path['length'], str(path['tail'])))
    for (t, p), mod in heads.items():
        paths = tracks.pop((t, p), [])
        if not paths:
            strikes.append((t, str(p), 0))
        cells[t].append(str(p) + mod + ('*'.join(paths) if paths else '$'))
    if tracks:
        raise ValueError('unpaired slide')
    bars = defaultdict(list)
    for tick in set(cells) | set(tempos):
        bars[tick // 384].append(tick % 384)
    lines = []
    for bar in range(max(bars) + 1):
        step = gcd(384, *bars[bar])
        line = ''
        for pos in range(0, 384, step):
            t = bar * 384 + pos
            if t in tempos:
                line += '(' + tempos[t] + ')'
            if not pos:
                line += '{' + str(384 // step) + '}'
            line += '/'.join(cells.get(t, [])) + ','
        lines.append(line)
    return '\n'.join(lines + ['E']), dict(strikes=strikes, traces=traces)


def verify(events, inventory):
    strikes, traces = [], []
    for x in events:
        tick = round(x['beat'] * 96)
        if abs(tick - x['beat'] * 96) > 0.005:
            raise ValueError('MA2 off grid')
        if 'move' in x:
            if abs((x['move'] - x['t']) * x['bpm'] / 60 - 1) > 0.0001:
                raise ValueError('MA2 wait')
            traces.append((tick, x['p'], round((x['end'] - x['move']) * x['bpm'] * 1.6), x['tail']))
        else:
            pad = 'C' if x['p'] in ('C1', 'C2') else x['p']
            strikes.append((tick, pad, round((x.get('end', x['t']) - x['t']) * x['bpm'] * 1.6)))
    for name, seen in [('strikes', strikes), ('traces', traces)]:
        if Counter(seen) != Counter(map(tuple, inventory[name])):
            raise ValueError('MA2 time/lane mismatch ' + name)


def candidates(root, missing, errors):
    by_key = defaultdict(list)
    for s in missing:
        if s['type'] not in ('dx', 'std', 'utage') or not s['counts'].get('total'):
            continue
        by_key[norm(s['title']), s['type']].append(s)
    for archive, branch in ARCHIVES:
        p = root.parents[1] / '.local' / archive
        if not p.exists():
            continue
        with zipfile.ZipFile(p) as z:
            for info in z.infolist():
                if not info.filename.endswith('/Music.xml') or info.file_size > 500000:
                    continue
                xml = ET.fromstring(z.read(info))
                num = int(xml.findtext('name/id'))
                title, artist = xml.findtext('name/str'), xml.findtext('artistName/str')
                kind = 'utage' if num >= 100000 else 'dx' if num >= 10000 else 'std'
                for s in by_key[norm(title), kind]:
                    if kind == 'utage':
                        if (
                            sum(
                                1
                                for x in kb.load(root)['sheets'].values()
                                if x['type'] == kind and norm(x['title']) == norm(title)
                            )
                            != 1
                        ):
                            continue
                        slot = 0
                    else:
                        if norm(s['artist']) != norm(artist):
                            continue
                        slot = kb.SLOTS[s['difficulty']] - 2
                    key = info.filename.replace('Music.xml', f'{num:06d}_{slot:02d}.ma2')
                    if key not in z.namelist() or z.getinfo(key).file_size > 500000:
                        continue
                    try:
                        body, inventory = convert(z.read(key).decode('utf-8-sig'))
                    except (IndexError, ValueError, KeyError) as exc:
                        errors[s['id']][NAME] = str(exc)[:160]
                        continue
                    yield dict(
                        s,
                        body=body,
                        transcription=NAME,
                        player=None,
                        slot=slot,
                        playerUrl=URL + branch + '/' + key.split('/', 1)[1],
                        sourceArtist=artist,
                        internalId=num,
                        converter='AstraNotes MA2 1.05',
                        inventory=inventory,
                    )
