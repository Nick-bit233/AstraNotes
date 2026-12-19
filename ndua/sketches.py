"""Bind hand-drawn playfields to the current score's musical clock."""

import base64
from io import BytesIO

from PIL import Image

from . import chart


LIMIT = 10
PREFIX = 'data:image/png;base64,'
BRIEF = (
    '这是草图转谱请求。sketches 按 image 从 1 起与前面的 PNG 逐张对应，description 是各图的补充说明。'
    '图上 1 至 8 是顺时针键位，C 在中央。彩色笔迹可表示任意音符、组合、方向、手势或动作轨迹，'
    '不预设颜色、图形和音符类型的对应关系。结合各图说明、音乐与上下文理解意图，不把底图辅助线当作音符。'
    '请用 rewrite 编写或修改各图 start 到 end 的并集，含起点、不含终点。selection 和 selectedBars 仅供定位。'
    '保持拍速和范围外每个音符的起拍、写法不变，空谱也从曲首首拍起用空逗号补足到指定拍位。'
    '如有工具观察帧，它们排在所有草图之后，不属于草图。'
)


def validate_png(url):
    if not isinstance(url, str) or not url.startswith(PREFIX) or len(url) > 3_000_000:
        raise ValueError('草图需为画板生成的 PNG，每张编码后最多 3 MB')
    try:
        raw = base64.b64decode(url[len(PREFIX):], validate=True)
        with Image.open(BytesIO(raw), formats=['PNG']) as image:
            if image.width != image.height or image.width > 1024 or image.is_animated:
                raise ValueError()
            image.verify()
        with Image.open(BytesIO(raw), formats=['PNG']) as image:
            image.load()
    except (ValueError, SyntaxError, OSError, Image.DecompressionBombError) as exc:
        raise ValueError('草图 PNG 无效，请重新附上画板') from exc


def prepare(rows, grid):
    """Only lightweight, server-derived captions may enter the project history."""
    if not isinstance(rows, list) or not 1 <= len(rows) <= LIMIT:
        raise ValueError('每次请附上 1 至 10 张草图')
    captions, images = [], []
    for index, row in enumerate(rows, 1):
        if not isinstance(row, dict):
            raise ValueError('草图格式无效')
        bar, span, half = row.get('bar'), row.get('span', 1), row.get('half', 0)
        if (type(bar) is not int or type(span) not in (float, int) or span not in (.5, 1, 2)
                or type(half) is not int or half not in (0, 1) or (half and span != .5)
                or not 1 <= bar <= len(grid.bars) - int(span == 2)):
            raise ValueError(f'草图 {index} 的小节范围或粒度无效')
        _, beat, size = grid.bars[bar-1]
        start = beat + half * size / 2
        end = beat + (size / 2 if span == .5 and not half else size)
        if span == 2:
            end += grid.bars[bar][2]
        if grid.seconds(start) >= grid.duration - 1e-7:
            raise ValueError(f'草图 {index} 的起拍已超出曲末')
        left, right = grid.label(grid.seconds(start)), grid.label(grid.seconds(end))
        if row.get('start', left) != left or row.get('end', right) != right:
            raise ValueError(f'草图 {index} 的拍位已变化，请重新确认范围')
        description = row.get('description', '')
        if not isinstance(description, str) or len(description) > 500:
            raise ValueError('每张草图的说明最多 500 字')
        validate_png(row.get('image'))
        images.append(row['image'])
        captions.append(dict(image=index, bar=bar, span=span, half=half, start=left,
                             end=right, description=description.strip()))
    return captions, images


def check_scope(grid, captions, state, candidate, check):
    """Compare note starts, ignoring line wrapping, rests and subdivision changes."""
    windows = [grid.window(row['start'], row['end']) for row in captions]

    def outside(events):
        return [(t, token) for t, _, token in events
                if not any(a - 1e-6 <= t < b - 1e-6 for a, b in windows)]

    before = chart.timing(state['simai'], state['first'], final=state['simai'].strip().endswith('E'))
    if outside(before['events']) != outside(check['events']):
        raise ValueError('候选谱改动了草图范围外的音符，已拦截。请保留范围外的原谱后重试。')
    tempo = []
    for _, q, bpm, _ in chart.beat_map(chart.safe(candidate)):
        if not tempo or tempo[-1][1] != bpm:
            tempo.append((round(q, 6), bpm))
    expected = [(round(q, 6), bpm) for _, q, bpm in grid.tempo]
    if tempo != expected:
        raise ValueError('候选谱改变了工程拍速或变速位置，已拦截。请保持原拍速后重试。')
