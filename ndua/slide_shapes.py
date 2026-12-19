"""Shape tokens for retrieval only. Never emits or rewrites the chart being authored."""

import re

GUIDE = {
    '-': ('直线', '1-5', '比较跨区直线和穿心直线，注意下一击位于哪一侧。'),
    '^': ('短弧', '1^4', '沿外周取短弧，跨半圈或更长时需指定方向。'),
    '>': ('右弧', '1>4', '按起点看向右的弧线。上半圈起点顺时针，下半圈相反。'),
    '<': ('左弧', '1<6', '按起点看向左的弧线，跨过上下半圈要重新判断方向。'),
    'v': ('过心折线', '1v3', '经中心转向，观察转折后外圈是否还有输入。'),
    'V': ('外键折线', '1V35', '中间数字是折点，末位才是终点。比较折点前后的行程。'),
    'p': ('p 环绕', '1p5', '绕中心转出。和 q 对照时留意入环与收手。'),
    'q': ('q 环绕', '1q5', '与 p 方向相对，适合比较相同首尾下的不同路线。'),
    'pp': ('大 p', '1pp5', '侧环绕行，pp 是一个形状，不表示两条 p。'),
    'qq': ('大 q', '1qq5', '与 pp 对照，检查侧环和下一条星的空间关系。'),
    's': ('s 闪电', '1s5', '连续折线至对侧，留意折角和滑行总时长。'),
    'z': ('z 闪电', '1z5', '与 s 镜向，留意第二次变向。'),
    'w': ('扇形 WIFI', '1w5', '向对侧展开，中线和两侧共同构成一条扇形星。'),
}
TOKEN = re.compile(r'pp|qq|[-^<>vVpqszw]')
STEP = re.compile(r'(?:pp|qq|[-^<>vpqszw]|V[1-8])[1-8]')
ALIASES = {
    '直线': '-',
    '短弧': '^',
    '左弧': '<',
    '右弧': '>',
    '过心折线': 'v',
    '外键折线': 'V',
    '大p': 'pp',
    '大q': 'qq',
    '扇形': 'w',
    'wifi': 'w',
    'WIFI': 'w',
    '大V': 'V',
}
FORMATS = {
    '连接': '同一轨依次经过多段，如 1-4q7-2[1:2]。可统一写总时长，或逐段写时长。',
    '分支': '星头后用 * 并列路径，如 1-4[4:1]*-6[4:1]。共享星头不等于两个独立起点。',
    '同押': '用 / 连接同一格的独立物件，如 1-5[4:1]/5-1[4:1]，观察两侧的交接。',
    '接续': '连续独立星头，按起星先后比较相邻两条路径。不能单凭形状认定一笔画。',
    '时间': '常规等待一拍。[4:1] 指滑行一拍，[160#8:3] 改用局部 BPM，[0.5##1.2] 分别指定等待和滑行秒数。',
}
REFERENCE = 'https://w.atwiki.jp/simai/pages/1002.html'


def strip_time(text):
    return re.sub(r'\[[^\[\]]*\]|[bx!?@$]|\s+', '', text)


def route(raw):
    if (
        not raw
        or raw[0] not in '12345678'
        or ''.join(STEP.findall(raw[1:])) != raw[1:]
        or len(raw) < 3
    ):
        raise ValueError('路径需要起点、形状和落点，例如 1-5、1V35 或 1-4q7-2')
    return STEP.findall(raw[1:])


def tokens(raw):
    return ' '.join(TOKEN.findall(raw))


def query(value):
    """A single token, a token chain, an exact route or simultaneous routes."""
    value = str(value or '').strip()
    if not value:
        return None
    if len(value) > 180:
        raise ValueError('请缩短路径')
    if value in ('连接', '分支', '同押', '接续'):
        return ('mode', value)
    value = ALIASES.get(value, value).replace('·', ' ').replace('+', ' ')
    for op in ('→', '*', '/'):
        if op in value and not re.search('[1-8]', value):
            parts = [part.split() for part in value.split(op)]
            if any(not part or any(k not in GUIDE for k in part) for part in parts):
                raise ValueError('组合符号两侧需要有效形状')
            return (
                'next' if op == '→' else 'pair',
                (' ' + op + ' ').join(' '.join(part) for part in parts),
            )
    if re.search(r'[1-8]', value):
        raw = strip_time(value)
        if '/' in raw or '*' in raw:
            for branch in raw.split('/'):
                for i, part in enumerate(branch.split('*')):
                    route((branch[0] if i else '') + part)
            return 'bundle', raw
        route(raw)
        return 'raw', raw
    pieces = value.split()
    if not all(p in GUIDE for p in pieces):
        raise ValueError('请用 Simai 路径或用空格分隔形状，如 - p、pp、V、w')
    return 'shape', ' '.join(pieces)
