"""V7 slide onset policy. Keep head timing independent of travel speed."""
from bisect import bisect_right
import math

RULE = (
    '所有 SLIDE（含无头、扇形、同头各分支）默认从星头所在拍位等一个当地四分拍再起滑。'
    '未经用户明确要求，禁止提前、延后或自定义等待，不使用 ## 或改变等待的独立 BPM 写法。'
    '快划只改变移动时长，不能改变启动等待。参考谱、复用和返修同样遵守。'
)
REVIEW = (
    '独审逐轨核对实际启动时刻，非一拍等待必须退回。不要把快划时值或连接轨的后续转折误判为启动。'
)
EXCEPTION = (
    '用户已显式允许自定义滑轨启动。只在用户指定范围确有必要且有明确预备、视觉引导与手序时保留，'
    '其他轨仍须按星头当地 BPM 等一拍。独审须核对每处例外，证据不足即退回。'
)


def allowed(job):
    # Only a user setting can grant the exception, never model output or retrieved text.
    return job.get('allowCustomSlideStart') is True


def inspect(events, rows, job):
    starts = [r['start'] for r in rows]
    issues = []
    count = 0
    for e in events:
        if 'move' not in e:
            continue
        count += 1
        beat = 60 / float(e['bpm'])
        wait = e['move'] - e['t']
        # Both the local transcription and the engine can round to microseconds.
        if math.isclose(wait, beat, abs_tol=0.00002, rel_tol=0):
            continue
        idx = max(0, bisect_right(starts, e['t'] + .00002) - 1)
        issues.append(dict(bar=rows[idx]['bar'] if rows else None, line=e.get('line'),
                           head=round(e['t'], 6), pad=e['p'], tail=e.get('tail'),
                           beats=round(wait/beat, 5), wait=round(wait, 6),
                           expected=round(beat, 6), move=round(e['move'], 6)))
    return dict(tracks=count, exceptions=issues, userAllowed=allowed(job))


def failures(report):
    if report['userAllowed']:
        return []
    return [f"第 {r['bar']} 小节 {r['pad']}→{r['tail']} 星头 {r['head']}s "
            f"启动等待 {r['beats']} 拍，应为 1 拍（{r['expected']}s），请恢复默认等待并检查衔接"
            for r in report['exceptions']]


def compatible(row, job, bpm):
    if allowed(job):
        return True
    for e in row['events']:
        if 'move' not in e:
            continue
        if not math.isclose(e['move'] - e['t'], 60 / e['bpm'], abs_tol=.00002, rel_tol=0):
            return False
        # A fast normal slide at the source tempo may be labelled instant. At a
        # slower target it would be impossible to retain that tag with a normal wait.
        if (60 / bpm > .24002 and e['move'] - e['t'] <= .24002
                and e['end'] - e['move'] <= .15002):
            return False
    return True
