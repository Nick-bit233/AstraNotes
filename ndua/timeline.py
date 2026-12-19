"""Read-only MiaCode playback data. No video production or conversation side effects."""

from collections import Counter
import json
import os
from pathlib import Path
import subprocess
import tempfile

from . import chart, hands, miacode

EXE = Path(os.getenv('NDUA_MIACODE_TIMELINE', chart.MURI.with_name('preview_timeline.exe')))
SOUNDS = ('tap_perfect', 'tap_ex', 'break_tap', 'touch', 'slide', 'break_slide', 'touch_hanabi')


def build(text, first):
    if not text.strip():
        return {'notes': [], 'paths': {}}
    chart.safe(text)
    if not EXE.is_file():
        return from_dump(text, first)
    env = {k: v for k, v in os.environ.items()
           if not any(key in k.upper() for key in ('API_KEY', 'AUTH_TOKEN', 'PASSWORD', 'SECRET'))}
    env['PATH'] = str(miacode.EXE.resolve().parent) + os.pathsep + env.get('PATH', '')
    with tempfile.TemporaryDirectory() as tmp:
        proc = subprocess.run(
            [str(EXE.resolve()), str(float(first))], cwd=tmp, env=env, timeout=20,
            input=text.encode('utf8'), capture_output=True,
            creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0),
        )
    if proc.returncode:
        raise ValueError('MiaCode 时间轴解析失败，请检查本机组件')
    return json.loads(proc.stdout)


def from_dump(text, first):
    """Older installations can still play notes from MuriDump's editor markers."""
    report = chart.native_analysis(text, first, markers=True)
    markers = report['markers']
    groups = Counter(m['each_group_id'] for m in markers)
    notes, paths = [], {}
    for m in markers:
        note = dict(t=m['second'], type=m['type'], lane=m['lane'],
                    each=m['each_group_id'] >= 0 and groups[m['each_group_id']] > 1)
        if m['end_second'] >= 0:
            note['end'] = m['end_second']
        if m['touch_pad']:
            note['point'] = [240 * v for v in hands.xy(m['touch_pad'])]
        if m['segment_keys']:
            note.update(star=True, headless=not m['has_head_star'], brk=m['head_break'],
                        ex=m['head_ex'], trackEach=m['slide_each'], segments=[])
            for key, start, length in zip(m['segment_keys'], m['segment_shoot_seconds'],
                                          m['segment_durations'], strict=True):
                note['segments'].append((key, start, length))
                if key not in paths:
                    paths[key] = [
                        [[round(v * 240, 1) for v in lane[round(i * (len(lane)-1) / 96)]]
                         for i in range(97)] for lane in hands.paths()[key]
                    ]
        notes.append(note)
    result = dict(notes=notes, paths=paths)
    if report['parse']['errors']:
        result['warning'] = '谱面存在语法错误，仅显示已解析的音符'
    return result
