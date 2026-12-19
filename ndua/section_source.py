"""V7 primary source selection and previous-section working copies."""

from fractions import Fraction
import math
import re
from . import action_groups as ag, axes, chart, composition, repertoire, slide_start
from .storage import required, write


def lengths(seg):
    n = seg['barCount']
    if n < 4:
        return []
    return list(dict.fromkeys(x for x in (min(n, 64), 16, 12, 8, 4) if x <= n))


def card(row):
    c = ag.describe(row['events'])
    a = axes.measure(row['events'])
    return dict(
        title=row['title'],
        **(
            {'usedBefore': row['usedBefore'], 'overlapsPrevious': row['overlap']}
            if 'usedBefore' in row
            else {}
        ),
        designer=row['designer'],
        level=row['level'],
        version=row['version'],
        bpm=row['bpm'],
        bars=row['bars'],
        matches=row['matches'],
        counts=c,
        types=ag.categories(c, row['bars']),
        dominant=a['axis'],
        axisShare=a['share'],
        # Order is implicit. No separately addressable fragments.
        entry=[cell for _, cell in row['cells'][:2]],
        exit=[cell for _, cell in row['cells'][-2:]],
        pulse=[x.get('hits', 0) for x in ag.counts_by_bar(row['events'], row['bars'])],
    )


def offer(folder, job, i):
    from . import sampling, rehearsal

    sampling.ensure_locked(job)
    item = job['movements'][i]
    f = composition.path(folder, job, i) / f"pool-{item['generation']}.json"
    if f.exists():
        return required(f)
    seg = job['plan']['segments'][i]
    v8 = rehearsal.enabled(job)
    size = lengths(seg)
    if v8 and seg.get('referenceBars'):
        a, b = seg['referenceBars']
        size = lengths(dict(barCount=b - a + 1))
    pure = job['controls']['style'] == 0
    qs = item.get('queries') or seg['searches'] or [{}]
    problems = item['searchProblems'] = []
    rows = {}

    def add(q, n):
        try:
            batch = repertoire.search(folder, job, i, dict(q, bars=n), item['attempted'])
        except ValueError as e:
            problems.append(str(e))
            return
        for r in batch:
            if v8:
                fit = rehearsal.candidate(job, i, r)
                if fit['tooManyGroups'] or fit['insufficientStarts']:
                    continue
            if not slide_start.compatible(r, job, seg['bpm']):
                continue
            if pure and any('move' in x for x in r['events']):
                continue
            if r['id'] not in rows:
                rows[r['id']] = r

    for n in size:
        for q in qs:
            add(q, n)
        common = {
            k: v
            for k, v in qs[0].items()
            if k not in ('bars', 'tags', 'offset', 'limit') and all(x.get(k) == v for x in qs)
        }
        if not rows:
            add(dict(common, limit=12), n)
        if v8 and not rows:
            for page in (12, 24):
                add(dict(common, limit=12, offset=page), n)
                if rows:
                    break
        if rows:
            break
    if size and not pure:
        # Include verified contrast without assigning a different source to every subphrase.
        missing = {'sparse', 'instant', 'fast', 'complex', 'dense'}
        if not slide_start.allowed(job) and 60 / seg['bpm'] > 0.24002:
            missing.discard('instant')
        tags = {
            'instant': '秒划星星',
            'fast': '拍划',
            'complex': '异时启动',
            'dense': '双押星星阵列',
            'sparse': '换手启动星星',
        }
        if v8:
            tags['chain'] = 'FES 星星'
            missing.add('chain')
        for typ in tags:
            for r in rows.values():
                metrics = ag.describe(r['events'])
                missing.difference_update(ag.categories(metrics, r['bars']))
                if metrics.get('chain'):
                    missing.discard('chain')
            if typ in missing:
                add(
                    dict(common, tags=[tags[typ]], limit=4),
                    next(iter(rows.values()))['bars'] if rows else size[0],
                )
    selected = list(rows.values())
    if v8:
        # A repeated song is still available for explicit filters and deliberate reprises.
        previous = [
            u for j, other in enumerate(job['movements']) if j != i for u in other.get('uses', [])
        ]
        for r in selected:
            related = [u for u in previous if u['id'] == r['id']]
            r['usedBefore'] = len(related)
            r['overlap'] = any(
                u['start'] < r['end'] - 0.001 and r['start'] < u['end'] - 0.001 for u in related
            )
        if not any(q.get('title') for q in qs):
            selected.sort(key=lambda r: (not r.get('pinned'), r['overlap'], r['usedBefore']))
    if v8:

        def fitness(row):
            f = rehearsal.candidate(job, i, row)
            need = f['targetPoints'] - f['sourceGroups']
            return (
                f['tooManyGroups'] or f['insufficientStarts'],
                not row.get('pinned'),
                row['overlap'],
                row['usedBefore'],
                0 if sampling.flexible(job) else max(0, need - f['tails']),
                -f['direct'],
            )

        selected.sort(key=fitness)
    if len(selected) > 16:
        keep = selected[:10]
        for typ in ('fast', 'instant', 'sparse', 'dense', 'complex'):
            found = next(
                (x for x in selected if typ in ag.categories(ag.describe(x['events']), x['bars'])),
                None,
            )
            if found and found not in keep:
                keep.append(found)
        if v8:
            chain = next(
                (r for r in selected if any(len(e.get('path', ())) > 1 for e in r['events'])), None
            )
            if chain and chain not in keep:
                keep.append(chain)
        selected = keep + [x for x in selected if x not in keep]
    pool = {f'R{k+1}': r for k, r in enumerate(selected[:16])}
    write(f, pool)
    return pool


def protect(row, seg, i, mode, intent, at):
    ev = row['events']
    n = row['bars']
    if not 4 <= n <= seg['barCount'] or not seg['fromBar'] <= at <= seg['toBar'] - n + 1:
        raise ValueError('主参考必须连续至少四小节且落在目标段内')
    counts = ag.describe(ev)
    minimum = ag.minima(counts, mode)
    # Preserve characteristic speeds and sustained pair/slide runs, even at high autonomy.
    for k in ('fast', 'instant'):
        if counts.get(k):
            minimum[k] = max(minimum.get(k, 0), counts[k] // 2 + 1)
    by = ag.counts_by_bar(ev, n)
    sustained = []
    for k in ('pairs', 'starts', 'tracks', 'fast', 'instant'):
        for lo in range(n - 1):
            x, y = [bar.get(k, 0) for bar in by[lo : lo + 2]]
            if min(x, y) >= 2 or (min(x, y) >= 1 and k in ('fast', 'instant')):
                sustained.append([k, lo, lo + 2, (x + y) // 2 + 1])
    # Strong local peaks are still mandatory. Lesser accents may move within the phrase.
    per = [
        {k: v // 2 + 1 for k, v in b.items() if k in ('tracks', 'starts', 'pairs') and v >= 4}
        for b in by
    ]
    return dict(
        id=f'S{i+1}',
        target=[at, at + n - 1],
        source=[1, n],
        events=ev,
        sourceCounts=counts,
        sourceBars=by,
        minTotal=minimum,
        perBar=per,
        allowRests=True,
        carriers=ag.carrier_spans(ev),
        sustained=sustained,
        minSpan=round(ag.span(ev) * 0.7, 3),
        intent=intent,
    )


def relocate(tokens, source_bpm, target_bpm):
    def seconds(m):
        return f'{float(m[1])*source_bpm/target_bpm:.7f}'.rstrip('0').rstrip('.') + '##'

    text = re.sub(r'([0-9.]+)##', seconds, tokens)
    return re.sub(
        r'##([0-9.]+)(?=\])',
        lambda m: '##' + f'{float(m[1])*source_bpm/target_bpm:.7f}'.rstrip('0').rstrip('.'),
        text,
    )


def copy_bars(body, src, dst, lo, hi):
    """Preserve exact subdivisions and absolute wait/travel, re-timed to the new tempo."""
    if src['beats'] != dst['beats']:
        return None
    clock = chart.timing(body, 0, body.strip().endswith('E'))
    if clock['errors']:
        raise ValueError(clock['errors'][0])
    rows = []
    for k in range(lo, hi + 1):
        start = (k - src['fromBar']) * src['barSeconds']
        cells = [
            (Fraction((t - start) * src['bpm'] / 240).limit_denominator(4096), token)
            for t, _, token in clock['events']
            if start - 0.00002 <= t < start + src['barSeconds'] - 0.00002
        ]
        width = Fraction(str(src['beats'])) / 4
        divisor = math.lcm(width.denominator, *(f.denominator for f, _ in cells))
        if divisor > 4096:
            return None
        line = [''] * int(width * divisor)
        for t, token in cells:
            line[int(t * divisor)] = relocate(token, src['bpm'], dst['bpm'])
        rows.append('{' + str(divisor) + '}' + ','.join(line) + ',')
    return rows


def derive(job, i, *, compare=False):
    seg = job['plan']['segments'][i]
    out = []
    for link in job['layout']['links']:
        if (link['mode'] == 'compare') != compare:
            continue
        a, b = link['firstBar'], link['againBar']
        lo = max(b, seg['fromBar'])
        hi = min(b + link['bars'] - 1, seg['toBar'])
        if hi < lo:
            continue
        for j, src in enumerate(job['plan']['segments'][:i]):
            start = max(a + lo - b, src['fromBar'])
            end = min(a + hi - b, src['toBar'])
            if start > end:
                continue
            body = job['parts'][j]
            lines = copy_bars(body, src, seg, start, end)
            out.append(
                dict(
                    id=link['id'],
                    section=j + 1,
                    source=[start, end],
                    target=[start - a + b, end - a + b],
                    mode=link['mode'],
                    keep=link['keep'],
                    change=link['change'],
                    workingBars=lines,
                    **({'original': body, 'remap': '重新按目标拍号编排'} if lines is None else {}),
                )
            )
    return out


def copied_text(job, i):
    seg = job['plan']['segments'][i]
    lines = {}
    for part in job['movements'][i]['derived']:
        if not part['workingBars']:
            raise ValueError('拍号不一致时需整体改写')
        for k, line in enumerate(part['workingBars'], part['target'][0]):
            if k in lines and lines[k] != line:
                raise ValueError('对应区间互相冲突，需整体改写')
            lines[k] = line
    if len(lines) != seg['barCount']:
        raise ValueError('仅部分对应，需提交完整改写谱文')
    return (
        f"({seg['bpm']:g})"
        + '\n'.join(lines[k] for k in sorted(lines))
        + ('\nE' if i == len(job['parts']) - 1 else '')
    )
