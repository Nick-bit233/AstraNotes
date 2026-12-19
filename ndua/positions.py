"""Shared chart coordinates. Seconds are only the transport clock."""
from bisect import bisect_right
import math
import re

from . import chart


HELP = (
    '谱面位置优先写 B小节:拍（从 1 起，四分音符一拍，可用小数，B3:2.5 表示第 3 小节第 2.5 拍），'
    '也可用 C序号，如 C1 到 C32 含首尾。按谱面时序计，空拍不计，同押逐个计，长按计起点，'
    '滑星有头计星头，每条轨道计终点。同刻依正文顺序。B 终点不含该拍。'
    '音视频工具兼容数字秒数。不要将秒数当作小节。'
)


class Index:
    def __init__(self, state, duration, plan=None, *, tempo=()):
        self.duration = duration
        first = float(state.get('first', 0))
        bpm = float(state.get('bpm', 120))
        if not 0 <= first < duration or not 0 < bpm <= 1000:
            raise ValueError('请检查谱面的首拍与 BPM')
        text = state.get('simai', '')
        self.notes = []
        self.tempo = [(first+t, q, rate) for t, q, rate, *_ in tempo]
        doc = {'end': first}
        if text.strip():
            try:
                for sec, beat, bpm, _ in chart.beat_map(chart.safe(text)):
                    if not 0 < bpm <= 1000:
                        raise ValueError()
                    if not self.tempo or self.tempo[-1][2] != bpm:
                        self.tempo.append((first + sec, beat, bpm))
                doc = chart.timing(text, first, text.strip().endswith('E'), judgements=self.notes)
                if doc['errors'] or len(self.notes) != doc['combo']:
                    self.notes.clear()
                self.notes.sort(key=lambda note: note[0])
            except (ValueError, OverflowError, ZeroDivisionError):
                self.tempo.clear()
                self.notes.clear()
        self.source = 'Simai' if self.tempo else '参考网格'
        parts = [p for p in (plan or {}).get('segments', []) if 'beats' in p and 'fromBar' in p]
        meters = {p['fromBar']: p['beats'] for p in parts}
        if not self.tempo:
            self.tempo = [(first, 0, float(state.get('bpm', 120)))]
        # A partial score has no tempo directives for the unwritten sections.
        for part in parts:
            if not text.strip() or (self.notes and part['start'] >= doc['end'] - 1e-5):
                t = part['start']
                if t >= self.tempo[-1][0] and part['bpm'] != self.tempo[-1][2]:
                    self.tempo.append((t, self.beat(t), part['bpm']))
        self.bars = []
        q, size = 0, 4
        while self.seconds(q) < duration - 1e-7:
            size = meters.get(len(self.bars) + 1, size)
            if not 0 < size <= 396:
                raise ValueError('拍号无效')
            self.bars.append((self.seconds(q), q, size))
            q += size
        if not self.bars:
            self.bars.append((first, 0, 4))
        self.times = [n[0] for n in self.notes]

    @staticmethod
    def _segment(rows, value, column):
        i = bisect_right(rows, value + 1e-7, key=lambda r: r[column])
        return rows[max(0, i - 1)]

    def beat(self, t):
        sec, q, bpm = self._segment(self.tempo, t, 0)
        return q + (t - sec) * bpm / 60

    def seconds(self, beat):
        sec, q, bpm = self._segment(self.tempo, beat, 1)
        return sec + (beat - q) * 60 / bpm

    def label(self, t):
        if t < self.tempo[0][0] - 1e-6:
            return '首拍前'
        if t >= self.duration - 1e-7:
            return '曲末'
        q = round(self.beat(t), 4)
        bar = max(1, bisect_right(self.bars, q, key=lambda r: r[1]))
        beat = round(q - self.bars[bar-1][1] + 1, 4)
        return f'B{bar}:{beat:g}'

    def resolve(self, value, *, end=False):
        ref = str(value).strip().upper()
        if ref in ('曲首', 'START'):
            return 0
        if ref in ('曲末', 'END'):
            return self.duration
        m = re.fullmatch(r'C([1-9]\d*)', ref)
        if m:
            n = int(m[1])
            if n > len(self.notes):
                raise ValueError(f'Combo 超出范围，当前可定位 {len(self.notes)} 个判定')
            t = self.times[n-1]
            if t >= self.duration:
                raise ValueError('此 Combo 超出音频范围')
            if end:
                # Keep the last judgement and all simultaneous actions in the media window.
                i = bisect_right(self.times, t)
                t = min(self.duration, self.times[i] if i < len(self.times) else self.duration,
                        self.seconds(self.beat(t) + 1))
        elif m := re.fullmatch(r'B?([1-9]\d*):(\d+(?:\.\d+)?)', ref):
            bar, beat = int(m[1]), float(m[2])
            if end and bar == len(self.bars)+1 and beat == 1:
                return self.duration
            if bar > len(self.bars) or not 1 <= beat < self.bars[bar-1][2]+1:
                raise ValueError('小节或拍号超出范围')
            t = self.seconds(self.bars[bar-1][1]+beat-1)
        else:
            try:
                t = float(value)
            except (TypeError, ValueError) as exc:
                raise ValueError('请使用小节:拍（如 3:2.5）或 Combo（如 C24）') from exc
        if not 0 <= t <= self.duration or (not end and t == self.duration):
            raise ValueError('位置超出音频范围')
        return t

    def window(self, start, end):
        a, b = self.resolve(start), self.resolve(end, end=True)
        if b <= a or (all(re.fullmatch(r'[cC]\d+', str(v)) for v in (start,end))
                      and int(start[1:]) > int(end[1:])):
            raise ValueError('所选范围无效，请检查先后顺序')
        return a, b

    def selection(self, refs):
        if not isinstance(refs, (tuple, list)) or len(refs) != 2:
            raise ValueError('选区需要起点和终点')
        start, end = [v.strip() if isinstance(v, str) else v for v in refs]
        a, b = self.window(start, end)
        result = dict(start=start, end=end, beats=[self.label(a), self.label(b)])
        if all(re.fullmatch(r'[cC]\d+', str(v)) for v in (start, end)):
            lo, hi = int(start[1:]), int(end[1:])
            result['beats'][1] = self.label(self.times[hi-1])
            result['notes'] = []
            for n in range(lo, hi+1) if hi-lo < 96 else (lo, hi):
                t, line, item = self.notes[n-1]
                result['notes'].append([n, self.label(t), line, item])
        return result

    def mentions(self, prompt):
        """Resolve explicit references even when a long chart has sparse model anchors."""
        found = {}
        for match in re.finditer(
            r'(?<![a-z0-9])(?:B(\d+:\d+(?:\.\d+)?)|C(\d+)|(\d+)\s*combo|combo\s*(\d+))'
            r'(?![a-z0-9])', prompt, re.I
        ):
            ref = 'B'+match[1] if match[1] else 'C'+(match[2] or match[3] or match[4])
            try:
                t = self.resolve(ref)
                found[ref] = dict(position=self.label(t))
                if ref.startswith('C'):
                    _, line, token = self.notes[int(ref[1:])-1]
                    found[ref].update(line=line, token=token)
            except ValueError:
                found[ref] = dict(error='超出当前谱面范围')
            if len(found) >= 24:
                break
        return found

    def hand_report(self, data):
        """Add musical positions to the model's bounded page, preserving raw motion data."""
        if not str(data.get('fields', '')).startswith('start,end,'):
            return data
        def locate(row):
            return [self.label(row[0]), self.label(row[1]), *row]
        return dict(data, fields='fromBeat,toBeat,' + data['fields'],
                    page=[locate(row) for row in data['page']],
                    firstAlerts=[locate(row) for row in data['firstAlerts']])

    def diagnostics(self, report):
        """Keep the original media clock for physical checks and add navigable score positions."""
        if not report or not report.get('entries'):
            return
        for entry in report['entries']:
            if 'occurrence_second' in entry:
                entry['position'] = self.label(entry['occurrence_second'])
        if report.get('log'):
            report['log'] = re.sub(
                r'(?m)^(L\d+:\d+ )(\d+\.\d+)s ',
                lambda m: f'{m[1]}{self.label(float(m[2]))} ({m[2]}s) ', report['log']
            )

    def public(self):
        return dict(source=self.source, tempo=self.tempo, bars=self.bars, combos=self.times)

    def context(self):
        # Bounded anchors let a model look up score lines without a second full copy.
        stride = max(1, math.ceil(len(self.notes)/64))
        return dict(source=self.source, bars=len(self.bars), combo=len(self.notes),
                    tempo=[[self.label(t), bpm] for t, _, bpm in self.tempo[:96]],
                    meter=[[i+1, size] for i, (_, _, size) in enumerate(self.bars)
                           if not i or size != self.bars[i-1][2]][:64],
                    anchors=[[f'C{i+1}', self.label(t), f'L{line}']
                             for i, (t,line,_) in enumerate(self.notes) if i % stride == 0])


def model_action(index, result):
    """Resolve only protocol positions. first, media offsets and durations stay in seconds."""
    def ref(v):
        return isinstance(v, str) and (':' in v or v.upper().startswith('C')
                                       or v.upper() in ('START', 'END', '曲首', '曲末'))

    def window(row, left='start', right='end'):
        if ref(row.get(left)) or ref(row.get(right)):
            row[left], row[right] = index.window(row[left], row[right])

    action = result.get('action')
    if action in ('listen', 'preview', 'hands', 'stem', 'lyrics', 'phrasing'):
        window(result)
        window(result, 'compareStart', 'compareEnd')
    if action == 'rehearse':
        for name in ('a', 'b'):
            part = result.get(name, {})
            if ref(part.get('start')):
                part['start'] = index.resolve(part['start'])
    for field in ('findings', 'anchors'):
        for item in result.get(field) or []:
            if isinstance(item, dict):
                value = item.get('position', item.get('second'))
                if ref(value):
                    item['second'] = index.resolve(value)
    if action in ('hands', 'stem', 'listen', 'lyrics') and isinstance(result.get('inspect'), str):
        # A read-only request may describe its purpose in this field. Only frame
        # selection arrays are positions, never the characters of an observation.
        note = result.pop('inspect')
        if not result.get('summary'):
            result['summary'] = note
    if result.get('inspect'):
        result['inspect'] = [index.resolve(t) if ref(t) else t for t in result['inspect']]
    return result


def reference_index(doc):
    """A reference has its own clock. Old caches without tempo keep their media clock."""
    tempo = doc.get('tempo')
    if not tempo:
        return None
    first = doc.get('first', 0)
    last = max(e.get('end', e['t']) for e in doc['events'])
    if first < 0 or last > 1800 or not all(0 < row[2] <= 1000 for row in tempo):
        return None
    return Index(dict(first=first), last+1, tempo=tempo)


def reference_locations(report, grid):
    if grid:
        report['position'] = grid.label(report['at'])
        report['lastPosition'] = grid.label(report['last'])
        report['clock'] = '转录谱小节:拍，四分音符一拍'
        for row in report['events']:
            row['position'] = grid.label(row['t'])
            if 'end' in row:
                row['finish'] = grid.label(row['end'])
                row['begin'] = grid.label(row.get('move', row['t']))
        for row in report.get('candidates', []) + report.get('overlaps', []):
            row['range'] = [grid.label(row['start']), grid.label(row['end'])]
    return report
