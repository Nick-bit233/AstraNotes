"""One mutable listening reference per project. Published scores stay immutable."""

from bisect import bisect_left, bisect_right
from collections import defaultdict
from contextlib import contextmanager
from copy import deepcopy
from fractions import Fraction
import math
import re
import shutil
import threading

from . import positions, stems
from .storage import read, required, write

FILE = 'sampling-reference.json'
STEMS = ('mix', 'target', 'four', *stems.STEMS)
_lock = threading.RLock()


class Conflict(ValueError):
    pass


@contextmanager
def exclusive(folder):
    from .conductor import lease

    path = folder / 'onsets'
    with _lock:
        path.mkdir(exist_ok=True)
        with lease(path):
            yield


def clock(job):
    from . import sampling

    for s in job['plan']['segments']:
        for n in range(s['fromBar'], s['toBar'] + 1):
            yield dict(
                n=n,
                start=sampling.slot(s, n, 1, 0),
                sec=s['barSeconds'],
                beats=s['beats'],
                bpm=s['bpm'],
            )


def empty_grid(folder):
    state = required(folder / 'project.json')['state']
    length = required(folder / 'analysis.json')['duration']
    index = positions.Index(state, length)
    bars = []
    for n, (a, q, beats) in enumerate(index.bars, 1):
        sec = index.seconds(q + beats) - a
        bars.append(
            dict(
                n=n,
                start=a,
                sec=sec,
                beats=beats,
                bpm=60 * beats / sec,
                name='原混',
                stem='mix',
                times=[],
            )
        )
    return dict(revision=0, bars=bars, work=dict(points=[], marks={}), source='manual')


def status(folder, job):
    """Materialise older locked tasks once, including projects imported from V9."""
    ref = read(folder / FILE)
    if (
        ref is None
        and job
        and job.get('sampling', {}).get('locked')
        and job.get('plan', {}).get('segments')
    ):
        ref = capture(folder, job)
    return ref


def capture(folder, job):
    """Called at the sampling checkpoint. Never overwrite accepted project edits."""
    with exclusive(folder):
        doc = read(folder / FILE)
        if doc is not None:
            return doc
        state = job['sampling']
        pts = sorted(t for s in state['sections'] for t in s['points'])
        if not pts:
            return None
        bars = list(clock(job))
        voices = job.get('voicePlan') or state.get('voices') or []
        for b in bars:
            a = b['start']
            voice = next(
                (s for s in voices if s.get('start', 0) <= a + 0.0001 < s.get('end', 0)), {}
            )
            b.update(
                stem=voice.get('stem', 'mix'),
                name=voice.get('name') or '原混',
                reason=voice.get('reason', ''),
                times=pts[
                    bisect_left(pts, a - 0.000001) : bisect_left(pts, a + b['sec'] - 0.000001)
                ],
            )
        sid = job['id']
        track = job.get('listenTrack')
        if track in ('target', 'four') and re.fullmatch('[a-zA-Z0-9_-]+', sid):
            path = folder / 'sessions' / sid / 'listening' / f'{track}.wav'
            if path.is_file():
                shutil.copyfile(path, folder / 'onsets' / 'target.wav')
                for b in bars:
                    b['stem'] = 'target'
        work = dict(
            points=[dict(t=t, id=f'a{b["n"]}-{i}') for b in bars for i, t in enumerate(b['times'])],
            marks={},
        )
        doc = dict(revision=1, bars=bars, work=work, source=sid)
        write(folder / FILE, doc)
        return doc


def copy_reference(src, dst):
    doc = status(src, read(src / 'goal.json'))
    if not doc:
        return
    dest = dst / 'onsets'
    dest.mkdir(exist_ok=True)
    if (src / 'onsets' / 'target.wav').exists():
        shutil.copyfile(src / 'onsets' / 'target.wav', dest / 'target.wav')
    write(dst / FILE, doc)


def channels(folder, disabled):
    sources = {'mix': folder / 'track.mp3'}
    if 'stem' not in disabled:
        if (folder / 'onsets' / 'target.wav').exists():
            sources['target'] = folder / 'onsets' / 'target.wav'
        if stems.ready(folder):
            sources.update({key: stems.track(folder, key) for key in stems.STEMS})
    return sources


def check_revision(doc, rev):
    if type(rev) != int or rev != doc['revision']:
        raise Conflict('工程采音已被更新。可先导出本页修改，再重新载入。')


def validate(work, bars, duration):
    if not isinstance(work, dict) or set(work) != {'points', 'marks'}:
        raise ValueError('标注格式无效')
    pts, marks = work['points'], work['marks']
    if not isinstance(pts, list) or len(pts) > 20000 or not isinstance(marks, dict):
        raise ValueError('标注列表无效')

    def valid(t):
        return type(t) in (float, int) and math.isfinite(t)

    limit = min(duration, bars[-1]['start'] + bars[-1]['sec'])
    ids = set()
    last = -1
    for x in pts:
        if (
            not isinstance(x, dict)
            or set(x) - {'id', 't', 'end'}
            or not isinstance(x.get('id'), str)
            or not re.fullmatch(r'[\w-]{1,80}', x['id'])
            or x['id'] in ids
        ):
            raise ValueError('采音点编号无效或重复')
        ids.add(x['id'])
        t = x.get('t')
        if (
            not valid(t)
            or not max(0, bars[0]['start'] - 0.000001) <= t < limit
            or t - last < 0.0001
        ):
            raise ValueError('采音点超出录音、无序或过近')
        if 'end' in x and (not valid(x['end']) or not t < x['end'] <= limit + 0.000001):
            raise ValueError('长音尾点不在有效范围内')
        last = t
    for n, m in marks.items():
        if (
            not re.fullmatch('[1-9][0-9]{0,6}', n)
            or int(n) > len(bars)
            or not isinstance(m, dict)
            or set(m) - {'stem', 'name', 'note'}
        ):
            raise ValueError('小节标记无效')
        if m.get('stem', 'mix') not in STEMS or any(
            not isinstance(s, str) or len(s) > 3000 for s in m.values()
        ):
            raise ValueError('轨道或备注无效')
    return work


def save(folder, rev, work, chart_rev):
    with exclusive(folder):
        doc = read(folder / FILE)
        if not doc:
            if required(folder / 'project.json')['revision'] != chart_rev:
                raise Conflict('建标时谱面网格已变，请重新载入')
            doc = empty_grid(folder)
        check_revision(doc, rev)
        doc['work'] = validate(work, doc['bars'], required(folder / 'analysis.json')['duration'])
        doc['revision'] += 1
        write(folder / FILE, doc)
        return doc['revision']


def group_points(doc):
    out = defaultdict(list)
    starts = [b['start'] for b in doc['bars']]
    for x in doc['work']['points']:
        out[max(1, bisect_right(starts, x['t'] + 0.000001))].append(x)
    return out


def context(doc, lo=0, hi=math.inf):
    """Time, not old bar number, identifies an onset when a score's grid changes."""
    if not doc:
        return None
    groups = group_points(doc)
    rows = []
    for b in doc['bars']:
        n = b['n']
        m = doc['work']['marks'].get(str(n), {})
        if b['start'] >= hi or b['start'] + b['sec'] <= lo:
            continue
        rows.append(
            [
                n,
                round(b['start'], 6),
                m.get('name', b['name']),
                [([x['t'], x['end']] if 'end' in x else x['t']) for x in groups[n]],
                m.get('note', '')[:300],
            ]
        )
    return dict(
        revision=doc['revision'],
        rows=rows,
        guide='工程采音参考，每行依次为原小节、起秒、音色、曲内秒列表（长音为[起,尾]）、备注。仅参考，按用户本次指令优先。',
    )


def to_grid(times, a, beats, bpm):
    """Project to a readable grid. The exact timestamps remain authoritative."""
    from . import sampling

    size = Fraction(str(beats)) / 4
    offsets = [max(0, (t - a) * bpm / 240) for t in times]
    exact = size.denominator
    for z in offsets:
        exact = math.lcm(exact, Fraction(z).limit_denominator(4096).denominator)
        if exact > 4096:
            break
    grids = {4, 8, 12, 16, 24, 32, 48, 64, 96, 128, 192, 384, 768, 1536, 3072, 4096}
    if exact <= 4096:
        grids.add(exact)
    for d in sorted(grids):
        if (size * d).denominator != 1:
            continue
        ks = [round(z * d) for z in offsets]
        if len(ks) == len(set(ks)) and all(
            k < size * d and abs(k / d - z) * 240 / bpm < sampling.EPS / 2
            for k, z in zip(ks, offsets)
        ):
            return [d, *ks]
    d = 4096 // size.denominator * size.denominator
    if not d:
        raise ValueError('无法表示此拍号')
    return [d, *sorted(set(min(int(d * size) - 1, round(z * d)) for z in offsets))]


def apply_to_job(folder, job, doc):
    """Freeze an explicit project revision for this run, preserving the original baseline."""
    from . import listening, budget, sampling

    if not doc or not sampling.flexible(job):
        return
    if job.get('referenceRevision') == doc['revision']:
        return
    pts = doc['work']['points']
    if not pts:
        raise ValueError('工程参考没有起音，无法用于自动制谱')
    segs = job['plan']['segments']
    times = [x['t'] for x in pts]
    if times[0] < segs[0]['start'] - sampling.EPS or times[-1] >= segs[-1]['end']:
        raise ValueError('分段范围未覆盖工程参考，请覆盖所有标记时间')
    sections = []
    voices = []
    grid = list(clock(job))
    starts = [b['start'] for b in doc['bars']]
    for b in grid:
        n = b['n']
        a = b['start']
        old = doc['bars'][max(0, bisect_right(starts, a + 0.00001) - 1)]
        tag = {**old, **doc['work']['marks'].get(str(old['n']), {})}
        voices.append(
            dict(
                bar=n,
                last=n,
                start=a,
                end=a + b['sec'],
                stem=tag['stem'],
                name=tag['name'],
                reason=tag.get('note') or tag.get('reason', ''),
            )
        )
    for i, s in enumerate(segs):
        bars = []
        exact = []
        notes = []
        counts = []
        for b in grid[s['fromBar'] - 1 : s['toBar']]:
            a = b['start']
            z = b['start'] + b['sec']
            left = bisect_left(times, a - sampling.EPS)
            right = bisect_left(times, z - sampling.EPS)
            ts = times[left:right]
            counts.append(len(ts))
            row = to_grid(ts, a, b['beats'], b['bpm'])
            bars.append(row)
            exact.extend(ts)
            if len(ts) != len(row) - 1 or any(
                abs(t - a - k * 240 / (b['bpm'] * row[0])) >= sampling.EPS
                for t, k in zip(ts, row[1:])
            ):
                notes.append([b['n'], ts])
        spans = voices[s['fromBar'] - 1 : s['toBar']]
        section = dict(
            bars=bars,
            points=exact,
            counts=counts,
            peaks=[],
            voiceSpans=spans,
            rhythm='工程采音',
            summary='沿用已确认的工程参考',
            referenceRevision=doc['revision'],
            exactSeconds=notes,
            longSounds=[
                [x['t'], x['end']] for x in pts if 'end' in x and s['start'] <= x['t'] < s['end']
            ],
        )
        sections.append(section)
    if sum(len(x['points']) for x in sections) != len(times):
        raise ValueError('采音点与当前分段边界不兼容，请核对拍线')
    state = dict(
        locked=True,
        policy='allowedOnsets',
        sections=sections,
        voices=voices,
        referenceRevision=doc['revision'],
        method=dict(version=9, track='project', view='spec'),
        summary='使用工程参考',
    )
    state.update(sampling.audit_plan(dict(job, sampling=state)))
    choices = listening.allocation(job, state['capacity'])
    allocations = budget.allocate(
        job,
        dict(
            sections=[dict(mixed=a, lead=b, effort=s['effort']) for (a, b), s in zip(choices, segs)]
        ),
    )
    state.update(
        allocation=choices,
        tapProjection=budget.pressure(
            [dict(k='tap', t=t) for t in times], job['budget']['pressure'], True
        ),
    )
    root = folder / 'sessions' / job['id']
    root.mkdir(parents=True, exist_ok=True)
    write(root / f"reference-{doc['revision']}.json", state)
    if not (root / 'sampling.json').exists():
        write(root / 'sampling.json', state)
    for seg, allocation in zip(segs, allocations):
        seg['allocation'] = allocation
    job.update(sampling=state, voicePlan=voices, referenceRevision=doc['revision'])


def captured(folder, job):
    doc = capture(folder, job)
    if doc and doc['source'] == job['id']:
        job['referenceRevision'] = doc['revision']
    if job.get('pauseAfterSampling') and not job.get('timingOnly'):
        job.update(status='review', checkpoint='sample_review')
