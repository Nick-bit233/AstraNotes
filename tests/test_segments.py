"""Offline contract tests. Integration cases require the compiled local sample."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from ndua import learning, motifs, patterns, segments, slide_shapes, storage
from tools.segment_collect import ROOT


def tap(t, p):
    return dict(t=t, p=str(p), k='tap', beat=t * 2, bpm=120, line=1, col=1)


def star(t, p, q, d=0.25):
    return dict(
        tap(t, p),
        k='slide',
        head=True,
        path=[f'{p}-{q}'],
        move=t + 0.5,
        end=t + 0.5 + d,
        tail=str(q),
    )


class SegmentUnit(unittest.TestCase):
    def test_time_boundary(self):
        def names(ev):
            return set(x['tag'] for x in motifs.analyze(ev))

        s = star(0, 1, 5)
        self.assertNotIn('错位', names([s, tap(0, 4)]))
        self.assertIn('错位', names([s, tap(0.5, 4)]))
        self.assertNotIn('错位', names([s, tap(0.25, 1), tap(0.5, 1)]))
        self.assertIn('一笔画', names([s, star(0.25, 5, 1)]))
        self.assertNotIn('一笔画', names([dict(s, path=['1-5', '5-1'])]))

    def check_offset(self, events, expected):
        ev = sorted(events, key=lambda x: x['t'])
        results = motifs.analyze(ev)
        names = {name for r in results for name in [r['tag'], *r['attrs']]}
        self.assertEqual('错位' in names, expected, names)
        self.assertEqual('错位' in patterns.windows(ev), expected)
        if not expected:
            self.assertFalse({'换手启动星星', '慢错位', '错位交互'} & names)
        return names

    def test_launch_only_is_weak(self):
        ev = [star(0, 1, 5), tap(0.5, 4)]
        rows = [r for r in motifs.analyze(ev) if r['tag'] == '错位']
        self.assertTrue(rows[0]['weak'])
        self.assertNotIn('错位', patterns.windows(ev))

    def test_handoffs_and_independent_inserts(self):
        heads = [star(0, 1, 5), star(0.25, 5, 2), star(0.5, 2, 6)]
        self.assertIn('一笔画', self.check_offset(heads, False))
        self.check_offset(heads + [tap(0.125, 8)], True)
        self.check_offset([heads[0], star(0.25, 4, 8)], True)
        self.check_offset([heads[0], dict(heads[1], head=False)], False)
        self.check_offset([heads[0], tap(0.005, 4), tap(0.495, 3)], False)
        self.check_offset([heads[0], tap(0.5, 1), tap(0.5, 4)], False)
        self.check_offset([heads[0], tap(0.25, 2), tap(0.5, 1), tap(0.5, 4)], True)

    def test_synchronised_and_relay_chords(self):
        pairs = [
            star(0, 1, 4),
            star(0, 5, 8),
            star(0.5, 1, 4),
            star(0.5, 5, 8),
            tap(1, 1),
            tap(1, 5),
        ]
        names = self.check_offset(pairs, False)
        self.assertTrue({'双押星星阵列', '拍划'} <= names)
        self.assertNotIn('拍划', self.check_offset(pairs[:4], False))
        self.check_offset(pairs + [tap(0.25, 7)], True)
        relay = [
            x
            for i in range(4)
            for x in (
                star(i * 0.5, 1 if i % 2 else 8, 5 if i % 2 else 4),
                tap(i * 0.5, 8 if i % 2 else 1),
            )
        ]
        self.assertIn('连续双押错位拍划', self.check_offset(relay, False))
        self.assertIn(
            '海底谭', self.check_offset(relay + [tap(0.25 + i * 0.5, 3) for i in range(4)], True)
        )

    def test_two_parallel_handoffs_and_reversing_chords(self):
        pair_chain = [star(0, 1, 4), star(0, 5, 8), star(0.25, 4, 1), star(0.25, 8, 5)]
        self.assertIn('一笔画', self.check_offset(pair_chain, False))

        def names(pairs):
            events = [tap(i * 0.1, p) for i, pair in enumerate(pairs) for p in pair]
            return {r['tag'] for r in motifs.analyze(events)}

        self.assertNotIn('双押扫键', names([(1, 5), (2, 6), (1, 5), (2, 6)]))
        self.assertIn('双押扫键', names([(1, 5), (6, 2), (3, 7)]))

    def test_boundaries_and_evidence(self):
        def tags(ev):
            return {x['tag']: x for x in motifs.analyze(ev)}

        trill = [tap(0, 3)] + [tap(0.25 + 0.125 * i, k) for i, k in enumerate([1, 5, 1, 5])]
        self.assertEqual(tags(trill)['交互']['ids'], {1, 2, 3, 4})
        self.assertNotIn('伪双押', tags([tap(0, 1), tap(0, 2), tap(0.025, 4)]))
        self.assertNotIn('伪双押', tags([star(0, 1, 4), tap(0.025, 4)]))
        self.assertIn('伪双押', tags([tap(0, 1), tap(0.025, 4)]))
        self.assertEqual(
            tags([tap(0, 1), tap(0.09, 2), tap(0.4, 6), tap(0.49, 7)])['二连扫']['ids'],
            {0, 1, 2, 3},
        )
        self.assertEqual(
            tags([tap(t, 1) for t in (0, 0.375, 0.75, 1)])['332 节奏型']['ids'], {0, 1, 2, 3}
        )
        holds = [dict(tap(0, 1), k='hold', end=0.5), dict(tap(0.5, 3), k='hold', end=1)]
        self.assertIn('交替 HOLD', tags(holds))
        self.assertNotIn('交替 HOLD', tags([holds[0], dict(holds[1], end=0.4, t=0.2)]))
        self.assertIn('伪 HOLD', tags([dict(holds[0], end=0.05)]))
        self.assertIn(
            'HOLD 锁手星星', tags([star(0, 2, 6, 1), dict(tap(0.75, 7), k='hold', end=1.25)])
        )
        self.assertNotIn(
            'HOLD 锁手星星', tags([star(0, 2, 6), dict(tap(0.75, 7), k='hold', end=1.25)])
        )

    def test_merged_groups(self):
        items = [
            tap(i * 0.105, p)
            for i, p in enumerate([1, 5, 1, 5, 2, 6, 2, 6, 3, 7, 3, 7, 4, 8, 4, 8])
        ]
        rows = [r for r in motifs.analyze(items) if r['tag'] == '位移交互']
        self.assertTrue(any(r['start'] == 0 and r['core'] == items[-1]['t'] for r in rows))

    def test_shapes(self):
        for token, (_, example, _) in slide_shapes.GUIDE.items():
            self.assertEqual(slide_shapes.tokens(example), token)
            self.assertEqual(slide_shapes.query(example), ('raw', example))
        self.assertEqual(slide_shapes.query('1bx-4[2:1]q7[2:1]-2[1:1]b'), ('raw', '1-4q7-2'))
        self.assertEqual(slide_shapes.query('pp qq'), ('shape', 'pp qq'))
        self.assertEqual(slide_shapes.query('1-4[4:1]*-6[4:1]'), ('bundle', '1-4*-6'))
        with self.assertRaises(ValueError):
            slide_shapes.query('1V5')

    def test_isolation(self):
        with patch.object(segments, 'database', side_effect=AssertionError('unexpected read')):
            for stage, mode in [
                ('critique', 'online'),
                ('write', 'off'),
            ]:
                for op in ('segments', 'shapes', 'study'):
                    self.assertFalse(
                        learning.serve(
                            None,
                            dict(stage=stage, knowledge=mode, connection='api'),
                            dict(op=op, clip=1),
                            '',
                        )
                    )

    def test_server_guard(self):
        import app

        with tempfile.TemporaryDirectory() as tmp, patch.object(app, 'DATA', Path(tmp)):
            folder = app.DATA / 'demo'
            folder.mkdir()
            storage.write(folder / 'project.json', {})
            client = app.app.test_client()
            for job in (dict(stage='critique'),):
                storage.write(folder / 'goal.json', job)
                for op in ('segments', 'shapes', 'study', 'pin', 'segment_info'):
                    result = client.post(
                        '/api/desk/demo/knowledge',
                        headers={'X-NDUA': '1'},
                        json={'op': op, 'clip': 1},
                    )
                    self.assertEqual(result.status_code, 403)


@unittest.skipUnless(segments.available(ROOT), 'requires assembled local SQLite reference')
class SegmentData(unittest.TestCase):
    def test_filter_launch_only_by_default(self):
        data = segments.info(ROOT)
        if not data['stats'].get('weakLaunchClips'):
            self.skipTest('requires an index with launch-only evidence')
        strong = segments.search(ROOT, dict(tag='错位'), limit=2)
        all_rows = segments.search(ROOT, dict(tag='错位', includeWeak=True), limit=2)
        self.assertEqual(all_rows['total'] - strong['total'], data['stats']['weakLaunchClips'])
        self.assertEqual(
            strong['total'], next(x['n'] for x in data['labels'] if x['tag'] == '错位')
        )
        self.assertTrue(all(not x['weak'] for x in strong['results']))

    def test_published_offset_anchors_and_lower_levels(self):
        from ndua import knowledge as kb

        with segments.database(ROOT) as db:
            if segments.value(db, 'labels')['rev'] < 251:
                self.skipTest('requires current classifiers')
            for cid, at, tag, offset in [
                ('dsht_8twzvx374x', 58.828125, '一笔画', False),
                ('dsht_d8xsqt6rsa', 44.307692, '连续双押错位拍划', False),
                ('dsht_jxnmx39rwt', 60.25, '海底谭', True),
            ]:
                matches = segments.search(ROOT, dict(tag=tag, id=cid), limit=40)['results']
                hit = next(r for r in matches if abs(r['start'] - at) < 0.001)
                rows = db.execute(
                    '''SELECT h.tag FROM evidence a JOIN evidence b ON a.eid=b.eid
                    JOIN hits h ON b.pid=h.pid WHERE a.pid=? AND a.eid%1000000=?''',
                    (hit['clip'], hit['focus']),
                )
                self.assertEqual('错位' in {r[0] for r in rows}, offset)
                if not offset:
                    self.assertNotIn('错位', hit['tags'])
        for level in ('basic', 'advanced', 'expert'):
            result = segments.search(ROOT, dict(difficulty=level), limit=1)
            if result['results']:
                row = result['results'][0]
                self.assertEqual(row['difficulty'], level)
                doc = kb.study(ROOT, dict(id=row['id']), online=False)
                self.assertEqual(doc['sheet']['difficulty'], level)
                self.assertTrue(doc['events'])

    def test_official_study_pages_and_filter(self):
        from ndua import conductor as c

        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            folder = root / 'trial'
            folder.mkdir()
            storage.write(folder / 'project.json', dict(state=dict(title='other song')))
            j = c.new_session('test', 'auto', 'test', knowledge='local')
            j.update(sectionCount=[4, 5], stage='design', officialOnly=True, revision=1)
            hit = segments.search(ROOT, dict(difficulty='master'), limit=1)['results'][0]
            load = segments.study
            with patch.object(
                learning.segments,
                'study',
                side_effect=lambda _, req, exclude: load(ROOT, req, exclude),
            ):
                j['actions'].append({})
                learning.serve(
                    folder, j, dict(action='knowledge', op='study', clip=hit['clip'], bars=12), ''
                )
                report = j['pendingTool']['result']
                self.assertEqual(report['sheet']['source'], 'dx')
                self.assertEqual(report['studyTurn'], 1)
                self.assertTrue(report['passage']['cells'])
                self.assertTrue(all(0 <= row[0] < 48 for row in report['passage']['cells']))
            with patch.object(learning.kb, 'study', side_effect=AssertionError('wrong source')):
                j['actions'].append({})
                learning.serve(folder, j, dict(action='knowledge', op='study', id='loc_abc'), '')
                self.assertIn('error', j['pendingTool']['result'])
            self.assertFalse(j['parts'])

    def test_contiguous_author_passage_respects_exclusions(self):
        options = dict(
            tags=['错位', 'SLIDE 夹键'], path='复合曲线', timing='快慢交替', partner='等待期插键'
        )
        study = segments.passage(ROOT, options, 160, '13+')
        self.assertEqual(study['matched'], '错位')
        self.assertGreater(len(study['cells']), 12)
        self.assertTrue(all(0 <= b < 32 for b, cell in study['cells']))
        self.assertTrue(study['slides']['paths'])
        self.assertTrue(any(abs(b - study['focus']) < 0.001 for b, cell in study['cells']))
        alternate = segments.passage(ROOT, options, 160, '13+', [segments.norm(study['title'])])
        self.assertNotEqual(alternate['title'], study['title'])

    def test_guides_and_queries(self):
        s = segments.info(ROOT)
        self.assertEqual(len(s['labels']), 103)
        self.assertEqual(
            s['stats']['sheets'],
            sum(
                s['stats'].get(k, 0)
                for k in ('basic', 'advanced', 'expert', 'master', 'remaster', 'utage')
            ),
        )
        guide = segments.guide(ROOT, {})
        self.assertEqual(len(guide['shapes']), 13)
        for name, rows in guide['common'].items():
            self.assertTrue(rows, name)
            q = segments.search(ROOT, dict(shape=rows[0]['shape'], whole=name == '连接'), limit=2)
            self.assertEqual(q['total'], rows[0]['count'])
        for raw in ['1V35', '1-5-1', '1>5*<5', '- p', 'pp', 'qq', 'w']:
            q = segments.search(ROOT, dict(shape=raw), limit=1)
            self.assertTrue(q['results'], raw)
            ref = segments.study(ROOT, q['results'][0])
            self.assertLessEqual(len(ref['events']), 16)
            self.assertTrue(ref['keys'])

    def test_rank_random_filters(self):
        x = segments.search(ROOT, dict(tag='错位', type='dx', difficulty='Re:MASTER'))
        self.assertTrue(x['results'])
        self.assertTrue(
            all(r['difficulty'] == 'remaster' and r['type'] == 'dx' for r in x['results'])
        )
        scores = [r['score'] for r in x['results']]
        self.assertEqual(scores, sorted(scores, reverse=True))

        def page(seed, at=0):
            r = segments.search(
                ROOT, dict(tags=['交互', '位移交互'], sort='random', seed=seed, offset=at)
            )
            return [x['clip'] for x in r['results']]

        a = page(421)
        self.assertTrue(a)
        self.assertEqual(a, page(421))
        self.assertNotEqual(a, page(422))
        self.assertFalse(set(a) & set(page(421, len(a))))

    def test_real_passages(self):
        for tag, cid, at in [
            ('海底谭', 'dsht_jxnmx39rwt', 60.25),
            ('一笔画', 'dsht_7rq69cydfs', 102.85714),
            ('一笔画', 'dsht_8twzvx374x', 58.828125),
            ('墓守圈', 'dsht_jsdab4qbtn', 113.033),
            ('白潘圈', 'dsht_8rsgpcbmn6', 70.4),
            ('CYCLES', 'dsht_pegyqwmqqg', 86.666667),
            ('死镰', 'dsht_3wptc75cjk', 27.69),
            ('如龙', 'dsht_q9k3a8hgmy', 96),
        ]:
            result = segments.search(ROOT, dict(tag=tag, id=cid), limit=40)
            self.assertTrue(any(abs(x['start'] - at) < 0.01 for x in result['results']), (tag, cid))
        q = segments.search(ROOT, dict(tag='一笔画', shape='p'), limit=2)
        self.assertTrue(q['results'])
        for hit in q['results']:
            self.assertIn('p', slide_shapes.tokens(hit['path']).split())
            obs = segments.study(ROOT, hit)
            self.assertTrue(
                any(e['t'] == obs['at'] and e.get('notation') == hit['path'] for e in obs['events'])
            )
            with self.assertRaises(ValueError):
                segments.study(ROOT, dict(hit, id='bad'))

    def test_author_and_same_song(self):
        hit = segments.search(ROOT, dict(tag='海底谭'), limit=1)['results'][0]
        with tempfile.TemporaryDirectory() as tmp, patch.object(
            learning, 'exclusions', return_value=set()
        ):
            job = dict(
                stage='plan',
                revision=1,
                knowledge='local',
                connection='api',
                id='test',
                actions=[],
                history=[],
            )
            folder = Path(tmp) / 'demo'
            local_study = segments.study
            local_search = segments.search
            with patch.object(
                segments, 'search', side_effect=lambda _, *a, **k: local_search(ROOT, *a, **k)
            ), patch.object(
                segments, 'study', side_effect=lambda _, *a, **k: local_study(ROOT, *a, **k)
            ):
                self.assertTrue(
                    learning.serve(
                        folder, job, dict(op='segments', tag='海底谭', sort='random'), ''
                    )
                )
                rows = job['pendingTool']['result']['results']
                self.assertEqual(len(rows), 4)
                self.assertTrue(
                    learning.serve(
                        folder,
                        job,
                        dict(op='study', **{k: hit[k] for k in ('clip', 'id', 'focus')}),
                        '',
                    )
                )
                self.assertLessEqual(len(job['pendingTool']['result']['events']), 12)
        pin = learning.pin(ROOT, hit)
        self.assertEqual(pin['anchor'], hit['start'])
        self.assertEqual(segments.study(ROOT, pin)['clip'], hit['clip'])
        blocked = {segments.norm(hit['title'])}
        with self.assertRaises(ValueError):
            segments.study(ROOT, hit, exclude=blocked)
        self.assertEqual(
            segments.search(ROOT, dict(tag='海底谭', id=hit['id']), exclude=blocked)['total'], 0
        )
