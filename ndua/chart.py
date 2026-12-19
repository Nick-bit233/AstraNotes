"""Direct Simai storage, passive analysis and external checks. No note generation."""

import math
import os
import json
from pathlib import Path
import re
import tempfile
import subprocess
from collections import Counter
from . import turns

TOOLS = Path(os.getenv('NDUA_TOOLS', r'C:\LittleSoftware\Maimai fanmade'))
MURI = Path(
    os.getenv(
        'NDUA_MIACODE_MURI',
        Path(__file__).resolve().parents[1] / '.local/muri/miacode_muri_dump.exe',
    )
)
EDITOR = Path(os.getenv('NDUA_EDITOR', TOOLS / 'MajdataX-v6.2.0' / 'MajdataEdit-Neo.exe'))
LEVELS = {
    v: (i + 1,)
    for i, v in enumerate(
        ['Easy', 'Basic', 'Advanced', 'Expert', 'Master', 'Re:Master', 'Original']
    )
}


def legacy_body(state, duration):
    """Lossless read adapter for existing v1 projects. Never used for new authoring."""
    size = math.ceil((duration - 0.045 - state['first']) * state['bpm'] / 15)
    cells = [[] for _ in range(size)]
    for n in state.get('notes', []):
        t, k, l = n['t'], n['k'], str(n['l'])
        if k == 'hold':
            literal = f"{l}h[16:{n['d']}]"
        elif k == 'slide':
            literal = f"{l}-{n['e']}[16:{n['d']}]"
        else:
            literal = {'tap': l, 'touch': 'C', 'break': l + 'b'}[k]
        cells[t].append(literal)
    rows = [''.join('/'.join(cell) + ',' for cell in cells[i : i + 16]) for i in range(0, size, 16)]
    return f"({state['bpm']}){{16}}\n" + '\n'.join(rows) + '\nE\n'


def body(state, duration):
    if 'simai' in state:
        return state['simai']
    return legacy_body(state, duration) if state.get('notes') else ''


def clean(state, duration):
    if not isinstance(state, dict) or state.get('difficulty') not in LEVELS:
        raise ValueError('谱面难度无效')
    bpm, first = float(state['bpm']), float(state['first'])
    if not 0 < bpm <= 1000 or not 0 <= first < duration:
        raise ValueError('参考 BPM 或 first 超出范围')
    text = body(state, duration)
    if not isinstance(text, str) or len(text) > 180000:
        raise ValueError('Simai 正文过长')
    result = dict(simai=text, bpm=bpm, first=first, difficulty=state['difficulty'])
    for k, default in [
        ('title', 'Untitled'),
        ('artist', 'Unknown'),
        ('designer', 'AstraNotes'),
        ('level', state.get('masterLevel', '')),
    ]:
        value = str(state.get(k, default)).strip() or default
        if len(value) > 128 or any(c in value for c in '\r\n&\x00'):
            raise ValueError('元数据不能包含分隔符或换行')
        result[k] = value
    return result


def maidata(state, duration):
    if 'simai' not in state:
        slot = LEVELS[state['difficulty']][0]
        value = state.get('masterLevel', {2: '4', 3: '7', 4: '10', 5: '12'}.get(slot, ''))
    else:
        slot = LEVELS[state['difficulty']][0]
        value = state.get('level', '')
    headers = [f"&{key}={state[key]}" for key in ('title', 'artist', 'first')]
    headers += [
        '&des=' + state['designer'],
        '&clock_count=4',
        f'&lv_{slot}={value}',
        f"&des_{slot}={state['designer']}",
    ]
    return '\n'.join(headers) + f'\n&inote_{slot}=' + body(state, duration)


def safe(text):
    """Accept notation only. Never honor filenames, scripts, media or asset directives."""
    if not isinstance(text, str) or not text.strip() or len(text) > 180000:
        raise ValueError('请提供 Simai 正文')
    stripped = re.sub(r'\|\|[^\r\n]*', '', text)
    if '&' in text or not re.fullmatch(
        r"[\s0-9A-EbhfxpqsVzvw^<>*?!$@#.:,/\[\]{}()+\x60\-]+", stripped
    ):
        raise ValueError('包含非谱面字符，请移除头部字段、外部资源和非标准指令')
    return stripped


def fields_of(raw):
    return {
        m[1]: m[2]
        for m in re.finditer(r'(?m)^&([^=\s]+)=(.*?)(?=^&|\Z)', raw.lstrip('\ufeff'), re.S)
    }


def import_score(raw, slot, first, fallback_title):
    """Import exactly one difficulty. Never read media paths from maidata."""
    raw = raw.lstrip('\ufeff')
    fields = fields_of(raw)
    available = [n for n in (5, 6, 4, 3, 2, 1, 7) if fields.get(f'inote_{n}', '').strip()]
    slot = int(slot or (available or [5])[0])
    if not 1 <= slot <= len(LEVELS):
        raise ValueError('请选择有效的难度槽')
    text, offset = source(raw, slot, float(first or 0))
    try:
        bpm = beat_map(safe(text))[0][2]
    except (ValueError, OverflowError) as exc:
        raise ValueError('请检查谱面的起始 BPM 和分音') from exc
    return dict(
        simai=text, first=offset, bpm=bpm, difficulty=list(LEVELS)[slot - 1],
        title=fields.get('title', '').strip() or fallback_title,
        artist=fields.get('artist', ''), level=fields.get(f'lv_{slot}', ''),
        designer=fields.get(f'des_{slot}', '').strip() or fields.get('des', ''),
    )


def source(raw, slot, first):
    if '&inote_' in raw:
        fields = fields_of(raw)
        if f'inote_{slot}' not in fields:
            raise ValueError('文件中没有此难度')
        first = float(fields.get(f'first_{slot}', fields.get('first', first)) or 0)
        raw = fields[f'inote_{slot}']
    safe(raw)
    return raw, first


def movement_times(item, bpm, now):
    """Read standard Simai durations, no position or timing edits."""
    segments = []
    for branch in item.split('*'):
        expressions = re.findall(r'\[([^\]]+)\]', branch)
        if not expressions:
            continue
        try:
            total = 0.0
            wait = 0.0
            for i, expr in enumerate(expressions):
                scale = bpm
                delay = None
                if '##' in expr:
                    start, expr = expr.split('##', 1)
                    delay = float(start)
                if '#' in expr:
                    prefix, expr = expr.split('#', 1)
                    scale = float(prefix) if prefix else bpm
                if i == 0 and 'h' not in branch:
                    wait = delay if delay is not None else 60 / scale
                if ':' in expr:
                    divisor, count = expr.split(':')
                    total += 240 * int(count) / (int(divisor) * scale)
                else:
                    total += float(expr)
            if not math.isfinite(total + wait) or total < 0 or wait < 0:
                raise ValueError()
            segments.append(
                [round(now, 6), branch, round(now + wait, 6), round(now + wait + total, 6)]
            )
        except (ZeroDivisionError, ValueError, OverflowError):
            return None
    return segments


def unsupported_duration(item):
    """A duration on an ordinary tap disappears in MiaCode 2.0.1."""
    head = item.partition('[')[0]
    return '[' in item and 'h' not in head and not re.search(r'[-^<>Vvpqszw]', head)


DIGITS = r'\d+(?:\.\d+)?'


def beat_map(body):
    """Piecewise chart seconds -> quarter beats, independent from audio downbeat."""
    tempo = []
    t = beat = 0.0
    bpm = None
    div = 4
    for n, line in enumerate(body.splitlines(), 1):
        for m in re.finditer(r'\((' + DIGITS + r')\)|\{([^}]*)\}|,', line.split('||')[0]):
            if m[1]:
                bpm = float(m[1])
                if not 0 < bpm <= 5000:
                    raise ValueError('invalid BPM')
                tempo.append((t, beat, bpm, n))
            elif m[2] is not None:
                div = int(m[2])
                if div <= 0:
                    raise ValueError('invalid subdivision')
            else:
                if not bpm:
                    raise ValueError('no tempo')
                t += 240 / (bpm * div)
                beat += 4 / div
    if not tempo:
        raise ValueError('missing BPM')
    return tempo


def timing(text, first, final=True, *, judgements=None):
    """Read comma positions in continuous musical time, never rewrite the input."""
    errors = []
    rows = []
    movements = []
    events = []
    elapsed = float(first)
    bpm = None
    divisor = 4
    combo = 0
    by_kind = Counter()
    terminated = False
    try:
        src = safe(text)
    except ValueError as ex:
        return dict(errors=[str(ex)], rows=[], end=first, events=[], types={}, count=0, combo=0)
    for line_num, line in enumerate(src.splitlines(), 1):
        plain = re.sub(r'\s+', '', line)
        if not plain:
            continue
        start = elapsed
        if terminated:
            errors.append(f'L{line_num} 终止符 E 后仍有正文')
            break
        tokens = plain.split(',')
        last = tokens.pop()
        directives = re.fullmatch(r'(?:\(' + DIGITS + r'\)|\{\d+\})+', last)
        if last == 'E':
            terminated = True
        elif last and not directives:
            errors.append(f'L{line_num} 行末缺少逗号或终止符，末尾为 {last[-32:]}')
        for token in tokens:
            while token.startswith(('(', '{')):
                m = re.match(r'^\((\d+(?:\.\d+)?)\)|^\{(\d+)\}', token)
                if not m:
                    errors.append(f'L{line_num} 拍速或分音不完整')
                    break
                if m[1]:
                    bpm = float(m[1])
                else:
                    divisor = int(m[2])
                token = token[m.end() :]
            if not bpm or not 0 < bpm <= 1000 or not 0 < divisor <= 4096:
                errors.append(f'L{line_num} 缺少合法的起始 BPM 或分音')
                break
            if token:
                components = re.split(r'[/\x60]', token)
                if len(components) > 1:
                    by_kind['each'] += 1
                for item in components:
                    if not item or not re.fullmatch(
                        r'(?:[1-8]|[ABDE][1-8]|C[12]?)[^\(\){}]*', item
                    ):
                        errors.append(f'L{line_num} 非法音符 {item[:60]}')
                        continue
                    if item.count('[') != item.count(']') or re.search(r'\[\]|\[\[|\]\]', item):
                        errors.append(f'L{line_num} 时值括号错误 {item[:60]}')
                    if re.fullmatch('[1-8]+', item) and len(item) > 1:
                        by_kind['tap'] += len(item)
                        by_kind['each'] += 1
                        if judgements is not None:
                            judgements.extend((round(elapsed, 6), line_num, pad) for pad in item)
                        combo += len(item)
                        continue
                    if item[0] in 'ABCDE':
                        kind = 'touchHold' if 'h' in item else 'touch'
                    elif 'h' in item:
                        kind = 'hold'
                    elif re.search(r'[-^v<>Vpqszw]', item):
                        kind = 'slide'
                    elif 'b' in item:
                        kind = 'break'
                    else:
                        kind = 'tap'
                    measured = None
                    if kind == 'slide' and '[' not in item:
                        errors.append(f'L{line_num} 滑星缺少时值 {item}')
                    if unsupported_duration(item):
                        errors.append(
                            f'L{line_num} {item} 普通击打不能直接附时值，MiaCode 会漏掉这个音符。请作者明确选择击打、长按或滑星'
                        )
                    elif '[' in item:
                        measured = movement_times(item, bpm, elapsed)
                        if measured is None:
                            errors.append(f'L{line_num} 无效时值 {item[:80]}')
                        else:
                            movements.extend(measured)
                    if judgements is not None:
                        if kind != 'slide' or ('!' not in item and '?' not in item):
                            judgements.append((round(elapsed, 6), line_num, item))
                        if kind == 'slide' and measured:
                            for _, branch, _, end in measured:
                                judgements.append((end, line_num, '轨尾 ' + branch))
                    by_kind[kind] += 1
                    combo += 1 + (
                        int('!' not in item and '?' not in item) + item.count('*')
                        if kind == 'slide'
                        else 0
                    )
                events.append([round(elapsed, 6), line_num, token])
            elapsed += 240 / (bpm * divisor)
        if directives:
            for directive in re.findall(r'\([0-9.]+\)|\{\d+\}', last):
                if directive.startswith('('):
                    bpm = float(directive[1:-1])
                else:
                    divisor = int(directive[1:-1])
        rows.append([line_num, round(start, 6), round(elapsed, 6)])
        if len(errors) > 20:
            break
    if final and not terminated:
        errors.append('成稿缺少结尾 E')
    if not final and terminated:
        errors.append('非末段不应提前写 E')
    if not events:
        errors.append('尚未检测到音符')
    return dict(
        errors=errors,
        rows=rows,
        end=round(elapsed, 6),
        events=events,
        movements=movements,
        types=dict(by_kind),
        count=sum(v for k, v in by_kind.items() if k != 'each'),
        combo=combo,
    )


def muri_available():
    return MURI.is_file()


def native_analysis(text, first, *, markers=False):
    """MiaCode 2.0.1 MuriDump, using the same visible entries as its editor."""
    safe(text)
    if not muri_available():
        raise ValueError('缺少 MiaCode 无理检查器，参见 tools/build_muri.cmd')
    args = [str(MURI.resolve()), '--first', str(float(first))]
    # A source bundle may use the Qt runtime installed with MiaCode.
    from . import miacode
    env = {
        k: v for k, v in os.environ.items()
        if not any(word in k.upper() for word in ('API_KEY', 'AUTH_TOKEN', 'PASSWORD', 'SECRET'))
    }
    env['PATH'] = str(miacode.EXE.resolve().parent) + os.pathsep + env.get('PATH', '')
    if markers:
        args.append('--with-markers')
    with tempfile.TemporaryDirectory() as tmp:
        dst = Path(tmp) / 'report.json'
        proc = turns.run(
            args + ['--output', str(dst)],
            input=text.encode('utf8'),
            env=env,
            capture_output=True,
            cwd=tmp,
            timeout=60,
            creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0),
        )
        if proc.returncode not in (0, 2) or not dst.is_file():
            raise ValueError(f'MiaCode MuriDump 运行失败 ({proc.returncode})')
        result = json.loads(dst.read_text('utf8'))
    if not isinstance(result.get('visible_panel_entries'), list) or 'parse' not in result:
        raise ValueError('不兼容的 MiaCode MuriDump 输出')
    if not result['ok'] and not result['parse']['errors']:
        raise ValueError('MiaCode 解析未完成')
    return result


def muri(state, duration, *, markers=None):
    result = native_analysis(body(state, duration), state['first'], markers=markers is not None)
    if markers is not None:
        markers.extend(result.get('markers', []))
    entries = result['visible_panel_entries']
    static = sum(int(r['is_static']) for r in entries)

    def parse_info(key):
        return [f"L{e['line']}:{e['col']} {e['message']}" for e in result['parse'][key]]

    errors = parse_info('errors')
    warnings = parse_info('warnings')
    lines = [
        f"L{e['line']}:{e['col']} {e['occurrence_second']:.4f}s "
        f"{'静态' if e['is_static'] else '动态'} {e['kind']} {e['detail']}"
        for e in entries
    ]
    count = result['summary']['note_count']
    return dict(
        backend='MiaCode 2.0.1 · MuriDump',
        static=static,
        dynamic=len(entries) - static,
        objects=count,
        entries=[{k:e[k] for k in ('kind','occurrence_second','line','col','is_static','detail')}
                 for e in entries],
        syntax=errors[:30],
        warnings=warnings[:20],
        counts=result['summary'],
        log='\n'.join([f'MiaCode 面板 · {count} 个判定', *errors, *warnings, *lines])[:8000],
    )


def check(state, duration, *, final=True, expected_end=None, markers=None):
    parsed = timing(body(state, duration), state['first'], final)
    issues = parsed['errors']
    if parsed['events'] and parsed['events'][-1][0] >= duration:
        issues.append('最后一个起点位于歌曲之外')
    if expected_end is not None and abs(parsed['end'] - expected_end) > 0.05:
        issues.append(
            f"段末应接续 {expected_end:.5f}s，按逗号实测 {parsed['end']:.5f}s，偏差 {parsed['end']-expected_end:+.5f}s"
        )
    parsed['muri'] = None
    if not issues:
        try:
            report = muri(state, duration, markers=markers)
            parsed['muri'] = report
            issues.extend(report['syntax'])
        except (ValueError, subprocess.TimeoutExpired) as ex:
            issues.append(str(ex))
    return parsed
