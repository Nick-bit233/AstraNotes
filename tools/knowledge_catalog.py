"""Refresh metadata or warm a small set of reference examples, never call an LLM."""

import argparse
import json
from pathlib import Path

from ndua import knowledge as kb, storage


def warm(folder, seeds):
    for name in ['错位', '一笔画', '扫键']:
        try:
            kb.maj_results(folder, name, True)
        except ValueError as e:
            print(name, str(e))
    for seed in seeds:
        try:
            row = kb.metadata(folder, seed['id'])
            if kb.norm(seed['title']) != kb.norm(row['title']):
                raise ValueError('标题已变化')
            doc = kb.study(folder, dict(id=row['id'], tag=seed['tags'][0]), online=True)
            print(row['id'], doc['sheet']['title'], doc['scope'], flush=True)
        except (ValueError, OSError) as e:
            print(seed['id'], str(e), flush=True)


def report(folder, out, seeds):
    """Small evidence export, intentionally excludes full source charts and user imports."""
    out.mkdir(exist_ok=True, parents=True)
    stats = kb.summary(folder)
    data = kb.load(folder)
    observations = []
    totals = 0
    cells = 0
    for seed in seeds:
        try:
            raw = storage.required(kb.docfile(folder, seed['id']))
            sheet = kb.metadata(folder, seed['id'])
            totals += len(raw['events'])
            cells += sum('cell' in e for e in raw['events'])
            for tag in seed['tags']:
                sample = kb.study(folder, dict(id=seed['id'], tag=tag))
                observations.append(
                    dict(
                        id=seed['id'],
                        title=sheet['title'],
                        type=sheet['type'],
                        difficulty=sheet['difficulty'],
                        tag=tag,
                        url=sheet['url'],
                        player=sheet.get('playerUrl'),
                        match=sample['match'],
                        clock=sample['clock'],
                        scope=sample['scope'],
                    )
                )
        except (ValueError, OSError):
            continue
    stats.update(
        fetchedSamples=len({a['id'] for a in observations}),
        markers=totals,
        cellMarkers=cells,
        linkedAndTagged=sum(
            bool(v['tags']) and bool(v.get('player')) for v in data['sheets'].values()
        ),
    )
    storage.write(
        out / 'catalog-check.json',
        dict(
            source='Data from DXRating (dxrating.net), mai-notes, Majdata Net',
            statistics=stats,
            observations=observations,
        ),
    )
    from ndua import learning

    # The planner uses only explicitly selected public references in this dry run.
    choices = []
    samples = []
    preferred = {'错位': 'ウミユリ海底譚', '一笔画': 'Garakuta Doll Play', '扫键': 'Fragrance'}
    for x in observations:
        item = dict(id=x['id'], tag=x['tag'])
        if preferred[x['tag']] == x['title']:
            choices.append(item)
        samples.append(kb.condensed(kb.study(folder, item), 10))
    samples.sort(
        key=lambda s: (
            s['match'] is None,
            s['sheet']['title'] != preferred.get(s['tag']),
            s['sheet']['source'] != 'dx',
        )
    )
    if len(choices) == 3:
        job = dict(
            stage='plan',
            knowledge='local',
            task='创作以错位、一笔画和扫键为主的 MASTER，结合乐句做变化。',
            studyPins=choices,
        )
        request = learning.prompts(folder.parent / '__public_demo__', job, {'task': job['task']})
    else:
        request = dict(status='请先运行 --warm 准备公开样例')
    storage.write(out / 'observation-examples.json', request)
    template = Path(__file__).with_name('study.html').read_text('utf8')
    plot = (
        (Path(__file__).parents[1] / 'web/knowledge.js')
        .read_text('utf8')
        .split('// Read-only chart study')[0]
    )
    html = template.replace('__GRAPH__', plot).replace(
        '__EXAMPLES__', json.dumps(samples, ensure_ascii=False).replace('<', r'\u003c')
    )
    (out / 'index.html').write_text(html, 'utf8')
    print(out, len(observations), 'tag observations,', totals, 'markers,', cells, 'source cells')


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--refresh', action='store_true', help='Refresh DXRating and mai-notes metadata')
    p.add_argument(
        '--warm',
        action='store_true',
        help='Read the small public sample set and three Majdata tags',
    )
    p.add_argument(
        '--report', type=Path, help='Write the local verification and example observations'
    )
    p.add_argument('--query')
    p.add_argument('--source', choices=('all', 'maj', 'dx', 'local'), default='all')
    p.add_argument('--tag')
    p.add_argument('--study', help='Study a previously cached sheet id')
    args = p.parse_args()
    folder = Path(__file__).resolve().parents[1] / 'data' / 'knowledge'
    seeds = storage.required(Path(__file__).with_name('reference_seeds.json'))
    if args.refresh:
        kb.refresh(folder)
    if args.warm:
        warm(folder, seeds)
    if args.report:
        report(folder, args.report, seeds)
    if args.study:
        result = kb.study(folder, dict(id=args.study, tag=args.tag))
    elif args.query or args.tag:
        result = kb.search(folder, dict(query=args.query, tag=args.tag, source=args.source))
    else:
        result = kb.summary(folder)
        result.pop('tags')
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
