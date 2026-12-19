"""Shared evidence for segment indexing, catalog observations and live audits.

Call with disposable, time-sorted event dicts. All evidence refers to the
original event indices. No hand allocation is needed to recognise a handoff.
"""

from bisect import bisect_left, bisect_right
from collections import defaultdict

EPS = 0.00002
JOIN = 0.045
MARGIN = 0.010


def handoffs(heads):
    """Choose the nearest unused matching start, including early heads."""
    by_pad = defaultdict(list)
    motion = sorted(heads, key=lambda e: e['move'])
    for e in motion:
        by_pad[e['p']].append(e)
    clocks = {p: [e['move'] for e in row] for p, row in by_pad.items()}
    used = set()
    for s in motion:
        if s['i'] in used:
            continue
        chain = [s]
        while True:
            a = chain[-1]
            t, pad = a['end'], a['tail']
            if pad not in clocks:
                break
            lo = bisect_left(clocks[pad], t - JOIN - EPS)
            hi = bisect_right(clocks[pad], t + JOIN + EPS)
            choices = [
                b
                for b in by_pad[pad][lo:hi]
                if b['i'] not in used
                and a['t'] + EPS < b['t'] < t - EPS
                and b['move'] > a['move'] + EPS
                and b['end'] > t + EPS
            ]
            if not choices:
                break
            nxt = min(choices, key=lambda b: (abs(b['move'] - t), b['i']))
            used.add(nxt['i'])
            chain.append(nxt)
        if len(chain) >= 2:
            yield chain


def annotate(events):
    """Resolve head groups and movement chains *before* classifying other inputs."""
    heads = defaultdict(list)
    seen = set()
    onset = []
    stars = []
    for i, e in enumerate(events):
        e['i'] = i
        e['onset'] = True
        if 'move' in e:
            key = e['t'], e['p']
            heads[key].append(e)
            e['onset'] = bool(e.get('head')) and key not in seen
            if e['onset']:
                seen.add(key)
                stars.append(e)
        if e['onset']:
            onset.append(e)

    chains = list(handoffs(stars))
    membership = {e['i']: n for n, chain in enumerate(chains) for e in chain}
    same_group = defaultdict(set)
    group_chains = defaultdict(set)
    for s in stars:
        if s['i'] in membership:
            group_chains[s['t'], s['move']].add(membership[s['i']])
        same_group[s['t'], s['move']].add(s['p'])
    times = [e['t'] for e in onset]
    for s in stars:
        h, m = s['t'], s['move']
        peers = same_group[h, m]
        chain = membership.get(s['i'])
        s['chain'] = chain
        launch = onset[bisect_left(times, m - EPS) : bisect_right(times, m + EPS)]
        same = [x for x in launch if x['p'] == s['p'] and x['t'] > h + EPS]
        s['explicit'] = bool(same)
        inside = onset[bisect_right(times, h + MARGIN) : bisect_left(times, m - MARGIN)]
        s['repeat'] = bool(same) and any(x['p'] == s['p'] for x in inside)
        # A handoff may involve several early heads before the first movement.
        # Matching a single successor would still count the third head as an insert.
        independent = [
            x
            for x in inside
            if x['p'] not in peers and membership.get(x['i']) not in group_chains[h, m]
        ]
        s['insert'] = independent
        # The existing launch-only observation is restricted to an independent
        # single strike. Paired explicit strikes and queued heads are accounted
        # for by their own structures. No inheritance through a motif name.
        if (
            not independent
            and not inside
            and not same
            and chain is None
            and len(peers) == 1
            and len(launch) == 1
            and m - h >= 0.04
            and launch[0]['k'] in ('tap', 'hold')
            and launch[0]['p'] != s['p']
        ):
            independent = launch
        s['offset_notes'] = independent
        s['offset'] = bool(independent)
        if independent:
            pads = '、'.join(dict.fromkeys(e['p'] for e in independent))
            phase = '等待内独立插入' if s['insert'] else '启动拍单独异键（弱候选）'
            s['offset_why'] = (
                f"{s['p']} 号起星，{phase} {pads}，"
                f"{(m-h)*1000:.0f} ms 后启动，已排除接续星头和同位拍划伴键"
            )
    return heads, onset, stars, chains
