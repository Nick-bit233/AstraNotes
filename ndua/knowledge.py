"""Local, read-only learning material. No generation, score patching, or free-form network URLs."""

from collections import defaultdict, Counter
from pathlib import Path
import json
import time
import re
import math
import threading
from urllib.parse import quote
import requests

from . import chart, patterns, storage
from .patterns import norm

DX = 'https://miruku.dxrating.net/api/v1/dxdata'
MAI = 'https://mai-notes.com/data/manifest.json'
MAJ = 'https://majdata.net/api3/api/maichart/'
SLOTS = {'basic': 2, 'advanced': 3, 'expert': 4, 'master': 5, 'remaster': 6, 'original': 7}
TITLES = {v: k for k, v in SLOTS.items()}
# Questions for a reader, not recipes. No authored patterns are embedded.
GUIDES = {
    '错位': (
        '看起星与实际启动之间是否另有独立异位输入。先扣除一笔画接续星头和同组本位补拍，再检查是否需要回到滑星。',
        '纯连续双押拍划不自动算错位。仅启动时有单独异键的只在片段库勾选弱候选后展示。手序仍须复核。',
    ),
    '一笔画': (
        '追踪多个独立星头，允许后星提前拍下或变速。观察前一轨迹结束的位置和时刻能否自然接上下一条。',
        '一个星头带多段路径属于连接滑动，单凭路径长不能判作多星一笔画。',
    ),
    '扫键': (
        '观察外圈连续相邻键的间距、方向、手腕运动和出入手。比较扫前蓄势与扫后下一击的位置。',
        '相邻单点可能用双手交替。连续位置本身不能确定单手扫法。',
    ),
    '转圈': (
        '关注起点、方向、转过顶部时是否换手及最后一击后的回位。',
        '长距离邻键串也可能拆成两段扫键。',
    ),
    '交互': (
        '观察两键轮换的间距和结束手位，比较接长按或滑星时哪只手仍空闲。',
        '交替的旋律声部与实际左右手分工并不必然一致。',
    ),
    '纵连': (
        '分开观察同键连续击打的间隔与重音，检查前后占用是否支持换手。',
        '同位置的星头与滑行起点不应被当作两个轻击。',
    ),
    '连接滑动': ('查看同一星头下分段路径之间的折角与速度。', '区分单星多段和多星接续。'),
}
GUIDES.update(
    {
        '反手': (
            '分别看交叉前、交叉中和解开时的手位，比较换起手后的结果。',
            '左右键序不直接等于玩家手序。',
        ),
        '绝赞段': ('比较连续绝赞的音色、节拍位置和段落收束方式。', '总数无法定位集中区。'),
        '散打': ('观察落点变化范围、两手轮换和连打之间的重心恢复。', '密度和跨度需分开看。'),
        '星星谱': ('比较星头、启动、轨迹速度与另一手动作的分层。', '滑星数只是粗线索。'),
        '键盘谱': (
            '观察点按、长按、同押对音色的分工，以及各自的收尾。',
            '注意同一时刻的不同声部。',
        ),
        '跳拍': (
            '分辨连续两击是否呈长短交替，比较实际时距与拍长的比例。',
            '单独的反拍不足以说明跳拍。',
        ),
        '爆发': ('对比密集段和前后乐句的瞬时输入速率与恢复时间。', '平均物量会抹掉局部峰值。'),
        '拆弹': (
            '区分星头出现顺序和实际滑行顺序，观察哪条旋律提示启动。',
            '读谱难度与手速要求可能不同。',
        ),
        '体力谱': ('观察持续高负荷的长度、偏侧负担和可换手的间隙。', '占用时长不能直接预测疲劳。'),
        '高物量': ('区分同押、独立起点和滑星轨迹判定。', '总判定数不能代表点击频率。'),
        '定拍': (
            '观察某一手或某一轨是否维持同一脉冲，另一手如何变化。',
            '固定 BPM 不意味着所有动作都在正拍。',
        ),
        '大位移': ('看相邻动作间的距离、可用时间和是否换手。', '相隔较远的落点可能分属两手。'),
        '底力谱': ('分别评估交替、耐力、稳定性和读谱。', '综合评价，不对应唯一排列。'),
        '水': ('仅作社区相对难度评价。', '受标级和玩家擅长项影响。'),
        '诈称谱': ('结合标级考察超出预期的难点。', '社区主观评价不可直接作为等级修正规则。'),
    }
)

ALIAS = {
    '一笔画': ['一筆畫', '一筆書き', '连星', 'chain slide'],
    '错位': ['錯位', '海底捞', '海底撈', 'ウミユリ配置', 'umiyuri'],
    '扫键': ['掃鍵', '扫押', '扫键配置', 'swipe'],
    '连接滑动': ['連結スライド', '连滑'],
    '纵连': ['縱連', '縦連'],
    '交互': ['トリル'],
    '转圈': ['轉圈', '回转'],
}
_lock = threading.RLock()
_cache = {}


def clean(x, n=96):
    return ' '.join(str(x or '').split())[:n]


def download(url, etag='', limit=12000000):
    headers = {'User-Agent': 'AstraNotes/1 local chart study', 'Accept': 'application/json,text/html'}
    if etag:
        headers['If-None-Match'] = etag
    try:
        with requests.get(
            url, headers=headers, timeout=(6, 30), stream=True, allow_redirects=False
        ) as r:
            if r.status_code == 304 and etag:
                return None, etag
            if r.status_code != 200:
                raise ValueError(f'公开曲库 HTTP {r.status_code}，未替换已有缓存')
            buf = bytearray()
            for chunk in r.iter_content(65536):
                buf.extend(chunk)
                if len(buf) > limit:
                    raise ValueError('资料超过安全读取上限')
            return buf.decode('utf-8-sig'), r.headers.get('ETag', '')[:200]
    except requests.RequestException as e:
        raise ValueError('资料源暂时不可访问，可继续使用离线索引') from e


def catalog(dx, mai):
    if (
        dx.get('schemaVersion') != 1
        or not dx.get('songs')
        or not dx.get('tags')
        or not dx.get('tagSongs')
    ):
        raise ValueError('DXRating 数据版本或结构不符')
    tags = {}
    for t in dx['tags']:
        names = t['localized_name']
        name = names.get('zh-Hans') or names.get('en')
        definition = (t.get('localized_description') or {}).get('zh-Hans', '')
        definition = clean(re.sub(r'~~.*?~~', '', definition, flags=re.S).split('代表作品')[0], 150)
        tags[t['id']] = dict(
            name=name,
            aliases=list(dict.fromkeys([*names.values(), *ALIAS.get(name, [])])),
            description=definition if len(definition) > 3 else '',
            group=t.get('group_id'),
        )
    labels = defaultdict(list)
    for v in dx['tagSongs']:
        if v['tag_id'] in tags:
            labels[v['sheet_id']].append(tags[v['tag_id']]['name'])
    aliases = defaultdict(list)
    for a in dx.get('aliases', []):
        aliases[a['song_id']].append(clean(a['name'], 64))
    if not mai.get('songs') or not mai.get('charts'):
        raise ValueError('mai-notes 索引为空')
    ja = {x['id']: clean(x['name']) for x in mai['tags']}
    matches = defaultdict(list)
    for entry in mai['charts']:
        song = mai['songs'][entry['song_id']]
        key = (
            norm(song['title']),
            norm(song['artist']),
            {'standard': 'std', 'deluxe': 'dx'}.get(song['type']),
            norm(entry['difficulty']).replace(':', ''),
        )
        matches[key].append(entry)
    identity = Counter(
        (norm(x['title']), norm(x.get('artist')), s['type'], s['difficulty'])
        for x in dx['songs']
        for s in x['sheets']
    )
    sheets = {}
    for song in dx['songs']:
        sid = song['id']
        if not re.fullmatch('dsng_[0-9a-zA-Z_-]+', sid):
            raise ValueError('无效曲目编号')
        for v in song['sheets']:
            key = (norm(song['title']), norm(song.get('artist')), v['type'], v['difficulty'])
            cid = v['id']
            if not re.fullmatch('dsht_[0-9a-zA-Z_-]+', cid) or cid in sheets:
                raise ValueError('无效或重复的谱面编号')
            link = f"https://dxrating.net/songs/{sid}/{quote(v['type'],safe='')}/{quote(v['difficulty'],safe='')}"
            counts = v.get('noteCounts') or {}
            obj = dict(
                id=cid,
                song=sid,
                source='dx',
                title=clean(song['title']),
                artist=clean(song.get('artist')),
                genre=clean(song.get('category')),
                version=clean(v.get('version')),
                release=clean(v.get('releaseDate')),
                bpm=song.get('bpm'),
                designer=clean(v.get('noteDesigner')),
                type=v['type'],
                difficulty=v['difficulty'],
                level=clean(v.get('level')),
                constant=v.get('internalLevelValue'),
                servers=v.get('serverIds', []),
                tags=labels[cid],
                counts=counts,
                url=link,
            )
            if identity[key] == 1 and len(matches[key]) == 1 and all(key):
                note = matches[key][0]
                if (
                    note.get('has_chart_data') is True
                    and re.fullmatch('[0-9a-f-]{36}', note['id'])
                    and counts.get('total')
                    and all(
                        (counts.get(k) or 0) == (note.get(field) or 0)
                        for k, field in [
                            ('total', 'notes'),
                            ('tap', 'taps'),
                            ('hold', 'hold'),
                            ('slide', 'slide'),
                            ('touch', 'touch'),
                            ('break', 'breaks'),
                        ]
                    )
                ):
                    obj.update(
                        player=note['id'],
                        playerUrl='https://mai-notes.com/player/' + note['id'],
                        maiTags=[ja[x] for x in note.get('tags', []) if x in ja],
                    )
            sheets[cid] = obj
    if not any(x['tags'] for x in sheets.values()):
        raise ValueError('谱面标签关联失败')
    return dict(
        sheets=sheets,
        tags=list(tags.values()),
        aliases=dict(aliases),
        updated=dx.get('updatedAt'),
        maiUpdated=mai.get('generated_at'),
    )


def refresh(folder):
    folder.mkdir(exist_ok=True, parents=True)
    with _lock:
        raw = {}
        keys = {}
        for name, url in [('dx', DX), ('mai', MAI)]:
            old = storage.read(folder / (name + '.json'), {})
            body, etag = download(url, old.get('etag', '') if old.get('data') else '')
            raw[name] = json.loads(body) if body is not None else old['data']
            keys[name] = etag
        result = catalog(raw['dx'], raw['mai'])
        for name in raw:
            storage.write(folder / (name + '.json'), dict(data=raw[name], etag=keys[name]))
        storage.write(folder / 'catalog.json', result)
    return summary(folder)


def load(folder):
    path = folder / 'catalog.json'
    if not path.is_file():
        return dict(sheets={}, tags=[], aliases={})
    with _lock:
        stamp = path.stat().st_mtime_ns
        if path not in _cache or _cache[path][0] != stamp:
            data = storage.required(path)
            _cache[path] = (stamp, data)
        return _cache[path][1]


def concept(data, tag):
    for info in data['tags']:
        if norm(tag) in [norm(alias) for alias in [info['name'], *info['aliases']]]:
            return info['name']
    for name, aliases in ALIAS.items():
        if norm(tag) in [norm(s) for s in (name, *aliases)]:
            return name
    return clean(tag, 42)


def detect(data, text):
    x = norm(text)
    # A negated mention is not a request to inject an example of that pattern.
    # Keep the original user's sentence intact for the author.
    negative = re.compile(
        r'(?:不要|避免|拒绝|禁止|不想要|不需要|别|不要有|无需|少用|不采用|不用)'
        r'(?:写成|做成|做|写|变成|安排|使用|加入|出现|堆砌|有)?'
        r'(?:全程|全曲|大量|太多|连续|纯|的|都|是|只)*$'
    )

    def positive(alias):
        term = norm(alias)
        return len(term) > 1 and any(
            not negative.search(x[max(0, m.start() - 24):m.start()])
            for m in re.finditer(re.escape(term), x)
        )

    return [
        name
        for name in dict.fromkeys([*(i['name'] for i in data['tags']), *GUIDES])
        if any(positive(a) for a in [name, *ALIAS.get(name, [])])
    ][:4]


def guide(data, name):
    info = next((t for t in data['tags'] if t['name'] == name), {})
    read, caution = GUIDES.get(name, ('', ''))
    return dict(tag=name, description=info.get('description', ''), observe=read, caution=caution)


def valid_id(s):
    if not isinstance(s, str) or not re.fullmatch(
        r'(?:dsht_[\w-]{1,64}|maj_[a-zA-Z0-9_-]{1,80}_[1-7]|loc_[0-9a-f]{16})', s, re.ASCII
    ):
        raise ValueError('请使用检索结果中的谱面 ID')
    return s


def docfile(folder, cid):
    return folder / 'studies' / (valid_id(cid) + '.json')


def maj_results(folder, term, online=False):
    path = folder / 'community.json'
    old = storage.read(path, {})
    if online and term and time.time() - old.get('queries', {}).get(term, 0) > 3600:
        from .studio import catalog_download

        text = catalog_download(MAJ + 'list', 4000000, dict(sort='', search='tag:' + term))
        items = json.loads(text)
        if not isinstance(items, list):
            raise ValueError('Majdata Net 格式异常')
        found = {}
        for x in items[:60]:
            mid = x.get('id', '')
            if not re.fullmatch('[a-zA-Z0-9_-]{1,80}', mid):
                continue
            tags = list(
                dict.fromkeys(
                    clean(tag, 42)
                    for tag in (x.get('tags') or []) + (x.get('publicTags') or [])
                    if isinstance(tag, str)
                )
            )
            if norm(term) not in [norm(a) for a in tags]:
                continue
            for num, level in enumerate((x.get('levels') or [])[:7], 1):
                if not level or num == 1:
                    continue
                cid = f'maj_{mid}_{num}'
                found[cid] = dict(
                    id=cid,
                    majId=mid,
                    title=clean(x.get('title')),
                    artist=clean(x.get('artist')),
                    source='maj',
                    type='fan',
                    difficulty=TITLES[num],
                    level=clean(level, 14),
                    designer=clean(x.get('designer')),
                    uploader=clean(x.get('uploader')),
                    tags=tags,
                    url='https://majdata.net/song?id=' + mid,
                    scope='投稿标签，未细分难度',
                )
        folder.mkdir(parents=True, exist_ok=True)
        with _lock:
            old = storage.read(path, {})
            old.setdefault('sheets', {}).update(found)
            old.setdefault('queries', {})[term] = time.time()
            storage.write(path, old)
    return old.get('sheets', {})


def indexed(folder):
    """Verified catalog entries in the published segment database, keyed by stable ID."""
    from . import segments
    if not segments.available(folder):
        return {}
    path = folder / 'segments/library.sqlite3'
    catalog = load(folder)['sheets']
    stamp = (path.stat().st_mtime_ns, id(catalog))
    with _lock:
        if path not in _cache or _cache[path][0] != stamp:
            rows = {}
            with segments.database(folder) as db:
                for cid, meta in db.execute('SELECT cid, meta FROM docs'):
                    item = json.loads(meta)
                    target = catalog.get(cid)
                    if target and 'locators' in item and all(
                        item.get(k) == target.get(k)
                        for k in ('id','type','difficulty','title','artist','counts')
                    ):
                        rows[cid] = item
            _cache[path] = stamp, rows
        return _cache[path][1]


def observations(doc):
    if doc.get('version', 0) < 3:
        return patterns.windows(doc['events'])
    return doc['located']


def summary(folder):
    data = load(folder)
    sheets = list(data['sheets'].values())
    counts = Counter(k for e in sheets for k in e['tags'])
    return dict(
        sheets=len(sheets),
        songs=len({e['song'] for e in sheets}),
        updated=data.get('updated'),
        tags=[dict(**guide(data, t['name']), n=counts[t['name']]) for t in data['tags']],
        tagged=sum(bool(e['tags']) for e in sheets),
        matched=sum('player' in e for e in sheets),
        maj=len(maj_results(folder, '')),
        indexed=len(indexed(folder)),
        cached=len({x.stem for x in (folder / 'studies').glob('*.json')} | indexed(folder).keys()),
    )


def tags_for(data, req):
    tags = req.get('tags') or ([req['tag']] if req.get('tag') else [])
    if isinstance(tags, str):
        tags = re.split(r'[,，、/]', tags)
    if not isinstance(tags, list):
        raise ValueError('标签格式错误')
    return list(dict.fromkeys(concept(data, x) for x in tags if clean(x)))[:4]


def blocked(item, exclude):
    title = norm(item['title'])
    return bool(title and title in exclude)


def search(folder, req, *, online=False, exclude=(), limit=12):
    data = load(folder)
    source = req.get('source', 'all')
    if source not in ('all', 'dx', 'maj', 'local'):
        raise ValueError('资料来源不存在')
    tags = tags_for(data, req)
    query = clean(req.get('query'), 80)
    if query and not tags and concept(data, query) in {t['name'] for t in data['tags']}:
        tags = [concept(data, query)]
        query = ''
    term = norm(query)
    items = []
    located = {}
    warnings = []
    if source in ('dx', 'all'):
        items.extend(data['sheets'].values())
    if source in ('local', 'all'):
        items.extend(storage.read(folder / 'local.json', {}).values())
    if source in ('maj', 'all'):
        try:
            items.extend(maj_results(folder, tags[0] if tags else '', online).values())
        except (ValueError, KeyError, TypeError) as ex:
            warnings.append('自制谱使用缓存。' + str(ex)[:80])
            items.extend(maj_results(folder, '').values())
    compiled = indexed(folder) if source in ('dx','all') else {}
    available = {x.stem for x in (folder / 'studies').glob('*.json')} | compiled.keys()
    results = []
    server = req.get('server')
    wanted = norm(req.get('difficulty')).replace(':', '')
    level = norm(req.get('level'))
    for x in items:
        if blocked(x, exclude) or (wanted and wanted != norm(x['difficulty'])):
            continue
        if level and level != norm(x['level']):
            continue
        if req.get('type') and x['type'] != req['type']:
            continue
        if server and server not in x.get('servers', []):
            continue
        if tags:
            pool = {norm(t) for t in x['tags'] + x.get('maiTags', [])}
            if not all(norm(t) in pool for t in tags):
                continue
        if term and not any(
            term in norm(field)
            for field in [
                x['title'],
                x['artist'],
                x.get('designer'),
                x.get('uploader'),
                x['id'],
                *data['aliases'].get(x.get('song'), []),
            ]
        ):
            continue
        cached = x['id'] in available
        if req.get('cachedOnly') and not cached:
            continue
        if req.get('readableOnly') and not (cached or x.get('player') or x['source'] == 'maj'):
            continue
        indexed_doc = compiled.get(x['id'])
        if indexed_doc and indexed_doc.get('transcription'):
            x = dict(x, transcription=indexed_doc['transcription'], playerUrl=indexed_doc['playerUrl'])
        if cached and tags:
            evidence = (indexed_doc['locators'] if indexed_doc else
                        observations(storage.required(docfile(folder, x['id']))))
            located[x['id']] = sum(t in evidence for t in tags)
        results.append(dict(x, cached=cached, located=located.get(x['id'], 0)))
    results.sort(
        key=lambda r: (
            -r['located'],
            not r['cached'],
            not bool(r.get('player') or r['source'] != 'dx'),
            r['difficulty'] != 'master',
            not bool(r.get('servers')),
            len(r['tags']),
            r['title'],
            r['id'],
        )
    )
    start = max(0, int(req.get('offset', 0)))
    if not data['sheets']:
        warnings.append('尚未同步 DXRating 目录')
    return dict(
        total=len(results),
        offset=start,
        results=results[start : start + limit],
        concepts=[guide(data, n) for n in tags],
        warnings=warnings,
    )


def metadata(folder, cid, exclude=()):
    valid_id(cid)
    if cid.startswith('dsht_'):
        x = load(folder)['sheets'].get(cid)
    elif cid.startswith('maj_'):
        x = maj_results(folder, '').get(cid)
    else:
        x = storage.read(folder / 'local.json', {}).get(cid)
    if not x or blocked(x, exclude):
        raise ValueError('此谱不可用或与当前作品同曲')
    return x


def local_import(folder, raw, slot, tags):
    import uuid

    if not isinstance(raw, str) or len(raw) > 600000:
        raise ValueError('仅支持小于 60 万字符的 Simai 文本')
    if slot not in TITLES:
        raise ValueError('难度无效')
    try:
        body, first = chart.source(raw, slot, 0)
    except (KeyError, OverflowError) as e:
        raise ValueError('无法确定谱面时间轴') from e
    fields = {k: clean(v) for k, v in re.findall(r'(?m)^&(\w+)=([^\r\n]*)', raw.lstrip('\ufeff'))}
    key = 'loc_' + uuid.uuid4().hex[:16]
    entry = dict(
        id=key,
        source='local',
        type='local',
        difficulty=TITLES[slot],
        level=fields.get(f'lv_{slot}', ''),
        title=fields.get('title') or '本地转录',
        artist=fields.get('artist', ''),
        designer=fields.get(f'des_{slot}', fields.get('des', '')),
        tags=tags,
        url='',
        scope='用户标注',
    )
    analyze(folder, entry, body, first)
    with _lock:
        index = storage.read(folder / 'local.json', {})
        index[key] = entry
        storage.write(folder / 'local.json', index)
    return entry


def analyze(folder, item, body, first):
    if not math.isfinite(first) or abs(first) > 7200:
        raise ValueError('无效时钟')
    events, counts, warnings = patterns.timeline(body, first, item.get('counts'))
    evidence = patterns.windows(events)
    try:
        tempo = chart.beat_map(body)
    except (ValueError, OverflowError):
        tempo = []
    result = dict(
        id=item['id'],
        player=item.get('player'),
        events=events,
        counts=counts,
        first=first,
        warnings=warnings,
        located=evidence, tempo=tempo,
        when=time.time(),
        version=3,
    )
    path = docfile(folder, item['id'])
    path.parent.mkdir(exist_ok=True, parents=True)
    storage.write(path, result)
    return result


def study(folder, req, *, online=False, exclude=()):
    if req.get('clip') is not None:
        from . import segments
        return segments.study(folder, req, exclude)
    item = metadata(folder, req.get('id'), exclude)
    data = load(folder)
    path = docfile(folder, item['id'])
    doc = storage.read(path)
    if doc and (
        doc.get('id') != item['id']
        or doc.get('player') != item.get('player')
        or (
            item.get('counts')
            and any((item['counts'].get(k) or 0) != v for k, v in doc['counts'].items())
        )
    ):
        doc = None
    if doc:
        doc['located'] = observations(doc)
    elif item['source'] == 'dx' and item['id'] in indexed(folder):
        from . import segments
        import zlib
        with segments.database(folder) as db:
            row = db.execute('SELECT data FROM timeline WHERE cid=?', (item['id'],)).fetchone()
            if not row:
                raise ValueError('片段索引已变化，请重新查询')
            doc = json.loads(zlib.decompress(row[0]))
        if doc['id'] != item['id'] or any(
            (item['counts'].get(k) or 0) != v for k, v in doc['counts'].items()
        ):
            raise ValueError('片段来源与目录不符')
        doc['first'] = 0
        if 'located' not in doc:
            doc['located'] = patterns.windows(doc['events'])
        src = indexed(folder)[item['id']]
        if src.get('transcription'):
            item = dict(item, playerUrl=src['playerUrl'], transcription=src['transcription'])
    if not doc:
        if not online:
            raise ValueError('本地未缓存此谱段。请先在资料库点选读取，或开启在线参考。')
        if item.get('player'):
            text, _ = download('https://mai-notes.com/player/' + item['player'], limit=1500000)
            body = patterns.official_body(text, item)
            first = 0
        elif item['source'] == 'maj':
            from .studio import catalog_download

            raw = catalog_download(MAJ + item['majId'] + '/chart', 600000)
            if '&inote_' not in raw:
                raise ValueError('未返回 Simai 文本')
            body, first = chart.source(raw, SLOTS[item['difficulty']], 0)
        else:
            raise ValueError('仅有曲目资料，未匹配可校验的转录。')
        doc = analyze(folder, item, body, first)
    tag = concept(data, req.get('tag', ''))
    matches = doc['located'].get(tag, [])
    idx = max(0, int(req.get('index', 0)))
    if matches and idx >= len(matches):
        raise ValueError('片段编号超出可用范围')
    focus = matches[idx] if matches else None
    ev = doc['events']
    last = max(e.get('end', e['t']) for e in ev)
    explicit = req.get('at') not in ('', None)
    from . import positions
    grid = positions.reference_index(doc)
    t = focus['start'] if focus else ev[0]['t']
    if explicit:
        t = grid.resolve(req['at']) if grid else float(req['at'])
    if not min(0, ev[0]['t']) <= t <= last:
        raise ValueError('超出转录时间范围')
    start = round(t, 5)
    if explicit:
        focus = None
    return positions.reference_locations(dict(
        sheet=item,
        tag=tag,
        concept=guide(data, tag),
        index=idx,
        match=focus,
        candidates=[{k: v for k, v in c.items() if k != 'weight'} for c in matches],
        detected={k: len(v) for k, v in doc['located'].items()},
        at=start,
        last=last,
        counts=doc['counts'],
        warnings=doc['warnings'],
        clock='转录相对秒，未校准录音' if item['source'] == 'dx' else 'Simai 秒，含 first',
        scope=(
            '启发式候选，需结合上下文确认'
            if focus
            else '自选时间，未验证配置' if explicit else '只展示开头，未定位到此配置'
        ),
        events=patterns.excerpt(ev, start, pre=0 if explicit else 0.26, span=4.5 if focus else 3.2),
        fields='t 起点秒 / p 键区 / k 类型 / move 启动 / end 结束 / path 路径 / line 行 / cell 原始谱格；共押谱格只列一次',
    ), grid)


def public_search(result, limit=4):
    rows = []
    for x in result['results'][:limit]:
        rows.append(
            {
                k: x[k]
                for k in (
                    'id',
                    'title',
                    'type',
                    'difficulty',
                    'level',
                    'source',
                    'tags',
                    'designer',
                    'cached',
                    'url',
                )
                if k in x
            }
            | dict(readable=x['cached'] or x.get('player') is not None or x['source'] == 'maj')
        )
    for row in rows:
        row['tags'] = row.get('tags', [])[:10]
    return dict(result, results=rows, scope='标签指整谱或整个投稿，不是段落标注。')


def condensed(doc, limit=12):
    return {k: v for k, v in doc.items() if k not in ('candidates', 'events', 'sheet')} | dict(
        sheet={k: v for k, v in doc['sheet'].items() if k not in ('servers', 'counts', 'maiTags')},
        events=doc['events'][:limit],
        candidateCount=len(doc['candidates']),
    )
