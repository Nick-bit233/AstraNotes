"""Observation-only Simai analysis. Windows describe evidence, never write notation."""

from collections import defaultdict
from html.parser import HTMLParser
import math
import re
import unicodedata

from . import chart, slide_context


def norm(value):
    return ''.join(unicodedata.normalize('NFKC', str(value or '')).casefold().split())


class Player(HTMLParser):
    """Read only the public chart identity and its Simai input control."""

    def __init__(self):
        super().__init__()
        self.info = {}
        self.text = []
        self.inside = False

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == 'div' and a.get('id') == 'songInfoSection':
            self.info = a
        if tag == 'textarea' and a.get('id') == 'simaiInput':
            self.inside = True

    def handle_endtag(self, tag):
        if tag == 'textarea':
            self.inside = False

    def handle_data(self, text):
        if self.inside:
            self.text.append(text)


def official_body(html, entry):
    parser = Player()
    parser.feed(html)
    info = parser.info
    if (
        info.get('data-chart-id') != entry['player']
        or norm(info.get('data-song-title')) != norm(entry['title'])
        or norm(info.get('data-song-artist')) != norm(entry['artist'])
        or norm(info.get('data-difficulty')).replace(':', '') != entry['difficulty']
    ):
        raise ValueError('转录页身份不一致，不能作为该谱证据')
    return ''.join(parser.text).strip()


def cell_at(lines, line, col, pad):
    if not 1 <= line <= len(lines):
        return None
    raw = lines[line - 1].split('||')[0]
    i = col - 1
    if i < 0 or i >= len(raw):
        return None
    start = raw.rfind(',', 0, i) + 1
    token = raw[start:].split(',', 1)[0]
    token = re.sub(r'\s+', '', token)
    token = re.sub(r'^(?:\([0-9.]+\)|\{[0-9.]+\})+', '', token)
    if (
        not token
        or len(token) > 74
        or not re.fullmatch(r'[0-9A-EbhfxpqsVzvw^<>*?!$@#.:/\[\]\x60\-]+', token)
    ):
        return None
    if not (
        any(x.startswith(pad) for x in re.split(r'[/\x60]', token))
        or (token.isdigit() and pad in token)
    ):
        return None
    return token


def timeline(body, first, expected=None):
    native = chart.native_analysis(body, first, markers=True)
    if not native['ok'] or not native.get('markers'):
        raise ValueError('MiaCode 未能完整解析此转录，暂时只提供目录信息')
    counts = native['summary']
    actual = {k: counts[k + '_count'] for k in ('tap', 'hold', 'slide', 'touch', 'break')}
    actual['total'] = counts['note_count']
    if expected is not None and any((expected.get(k) or 0) != v for k, v in actual.items()):
        raise ValueError('转录物件数与目录不一致，已停止引用')
    # Preserve the true source cell. The renderer can interpret directives that
    # AstraNotes's simpler comma reader does not. The native marker supplies both clocks.
    lines = body.splitlines()
    events = []
    for item in native['markers']:
        t = round(item['second'], 5)
        kind = item['type']
        pad = item.get('touch_pad') or str(item['lane'])
        x = dict(t=t, p=pad, k=kind, line=item['line'])
        literal = cell_at(lines, item['line'], item['col'], pad)
        if literal:
            x['cell'] = literal
        if kind in ('slide', 'wifi'):
            x.update(
                move=round(item['slide_trace_second'], 5),
                end=round(item['end_second'], 5),
                tail=str(item['end_lane']),
                path=item.get('segment_keys', [])[:10],
                head=bool(item.get('has_head_star')),
            )
        if kind in ('hold', 'touch_hold'):
            x['end'] = round(item['end_second'], 5)
        if not all(math.isfinite(x[k]) for k in ('t', 'move', 'end') if k in x):
            raise ValueError('无效时间戳')
        events.append(x)
    events.sort(key=lambda a: a['t'])
    return events, actual, len(native['parse']['warnings'])


def windows(events):
    """Search for observations, not proof of intended fingering or official segment labels."""
    ts = [e['t'] for e in events]
    candidates = defaultdict(list)

    def add(tag, a, b, why, score=1):
        candidates[tag].append(dict(start=a, end=round(b, 5), why=why, weight=score))

    _, _, stars, chains = slide_context.annotate([dict(e) for e in events])
    for s in stars:
        if s['insert']:
            add('错位', s['t'], s['end'], s['offset_why'], 3)
        if len(s['path']) > 1:
            add(
                '连接滑动',
                s['t'],
                s['end'],
                f"一个起星含 {len(s['path'])} 段路径，不能据此判定为多星一笔画。",
            )
    for chain in chains:
        gap = max(abs(x['end'] - y['move']) for x, y in zip(chain, chain[1:]))
        add(
            '一笔画',
            chain[0]['t'],
            chain[-1]['end'],
            f"{len(chain)} 个独立星头，允许提前起星。尾键接下一起点，最大时间差 {1000*gap:.0f} ms。",
            len(chain),
        )
    # Only unambiguous single outer taps. Avoid inferring sweeps from simultaneous chords.
    taps = []
    for i, e in enumerate(events):
        is_single = (i == 0 or ts[i] - ts[i - 1] > 0.002) and (
            i == len(ts) - 1 or ts[i + 1] - ts[i] > 0.002
        )
        taps.append(int(e['p']) if is_single and e['k'] == 'tap' and e['p'].isdigit() else None)
    for i, x in enumerate(taps):
        if x is None:
            continue
        for tag in ('扫键', '交互', '纵连'):
            j = i + 1
            direction = None
            while j < len(taps) and j - i < 32 and taps[j] and 0.015 <= ts[j] - ts[j - 1] <= 0.16:
                delta = (taps[j] - taps[j - 1]) % 8
                if tag == '扫键':
                    if delta not in (1, 7) or direction not in (None, delta):
                        break
                    direction = delta
                elif tag == '交互':
                    if not delta or (j - i >= 2 and taps[j] != taps[j - 2]):
                        break
                elif delta:
                    break
                j += 1
            size = j - i
            if size >= ({'交互': 4, '扫键': 3, '纵连': 3}[tag]):
                ms = (ts[j - 1] - ts[i]) * 1000 / (size - 1)
                if tag == '扫键' and ms > 125:
                    continue
                if (
                    tag == '扫键'
                    and i
                    and taps[i - 1]
                    and (x - taps[i - 1]) % 8 == direction
                    and 0.015 <= ts[i] - ts[i - 1] <= 0.125
                ):
                    continue
                if tag == '扫键' and size >= 8:
                    tag = '转圈'
                label = {
                    '扫键': '同向邻键',
                    '转圈': '长距离同向邻键',
                    '纵连': '同键连续击打',
                    '交互': '两键轮换',
                }[tag]
                add(
                    tag,
                    ts[i],
                    ts[j - 1],
                    f'{size} 次{label}，平均间隔 {ms:.0f} ms。是否单手处理需另判。',
                    size,
                )
    out = {}
    for tag, items in candidates.items():
        selected = []
        for x in sorted(items, key=lambda z: (-z['weight'], z['start'])):
            if any(x['start'] <= y['end'] + 0.1 and y['start'] <= x['end'] + 0.1 for y in selected):
                continue
            selected.append(x)
            if len(selected) >= 12:
                break
        out[tag] = selected
    return out


def excerpt(events, focus, pre=0.35, span=3.2, limit=16):
    """Expose original observed cells and motion timing, never recreate a play-ready chart."""
    a = max(0, focus - pre)
    end = a + span
    table = []
    for e in events:
        if e['t'] >= end:
            break
        if e.get('end', e['t']) < a:
            continue
        if len(table) >= limit:
            break
        r = {k: v for k, v in e.items() if k != 'head'}
        if (
            table
            and r.get('cell')
            and r['cell'] == table[-1].get('cell')
            and r['t'] == table[-1]['t']
        ):
            r.pop('cell')
        table.append(r)
    return table
