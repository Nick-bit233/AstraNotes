"""Synthetic only. Network and provider calls are mocked."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import json
from ndua import chart, conductor as c, extras, knowledge as kb, learning, patterns, storage
from tests import test_conductor as fixtures


def corpus():
    counts = dict(total=4, tap=4, hold=0, slide=0, touch=0, **{'break': 0})
    a = dict(
        id='dsht_chart',
        difficulty='master',
        type='std',
        noteCounts=counts,
        level='13+',
        serverIds=['jp'],
    )
    song = dict(id='dsng_song', title='Test Tune', artist='Composer', sheets=[a])
    dx = dict(
        schemaVersion=1,
        songs=[song],
        tags=[dict(id=1, localized_name={'zh-Hans': '扫键', 'en': 'Swipe'})],
        tagSongs=[dict(sheet_id='dsht_chart', tag_id=1)],
        aliases=[dict(song_id='dsng_song', name='别名')],
    )
    mai = dict(
        songs={'m': dict(title='Tｅst Tune', artist='Composer', type='standard')},
        tags=[],
        charts=[
            dict(
                id='4a745254-460f-4ad3-99ce-a0c7fc1258de',
                song_id='m',
                difficulty='MASTER',
                has_chart_data=True,
                notes=4,
                taps=4,
            )
        ],
    )
    return dx, mai


def fake_rows():
    return [
        dict(t=i * 0.08, p=str(pad), line=1, k='tap', cell=str(pad))
        for i, pad in enumerate([7, 8, 1, 2])
    ]


class Cases(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.p = Path(tmp.name) / 'project'
        self.p.mkdir()
        self.d = self.p.parent / 'knowledge'
        self.d.mkdir()
        self.data = kb.catalog(*corpus())
        storage.write(self.d / 'catalog.json', self.data)
        storage.write(self.p / 'project.json', dict(state=dict(title='Elsewhere')))
        path = kb.docfile(self.d, 'dsht_chart')
        path.parent.mkdir()
        rows = fake_rows()
        entry = self.data['sheets']['dsht_chart']
        storage.write(
            path,
            dict(
                id=entry['id'],
                player=entry['player'],
                events=rows,
                counts=entry['counts'],
                warnings=0,
                located=patterns.windows(rows),
            ),
        )

    def test_id_and_counts_require_unambiguous_match(self):
        self.assertIn('player', self.data['sheets']['dsht_chart'])
        for k, v in [('difficulty', 'EXPERT'), ('has_chart_data', False), ('taps', 3)]:
            x, y = corpus()
            y['charts'][0][k] = v
            self.assertNotIn('player', kb.catalog(x, y)['sheets']['dsht_chart'])
        x, y = corpus()
        y['charts'].append(dict(y['charts'][0]))
        self.assertNotIn('player', kb.catalog(x, y)['sheets']['dsht_chart'])

    def test_filters_and_wrong_chart(self):
        self.assertEqual(
            kb.search(
                self.d,
                dict(tag='swipe', level='13+', query='别名', difficulty='master', type='std'),
            )['total'],
            1,
        )
        self.assertEqual(kb.search(self.d, dict(type='dx'))['total'], 0)
        self.assertEqual(kb.search(self.d, dict(tags=['扫键', '一笔画']))['total'], 0)
        with self.assertRaises(ValueError):
            kb.study(self.d, dict(id='../secrets'))
        with self.assertRaises(ValueError):
            patterns.official_body('<html>ok</html>', self.data['sheets']['dsht_chart'])
        self.assertIsNone(kb.study(self.d, dict(id='dsht_chart', tag='一笔画'))['match'])
        self.assertTrue(kb.study(self.d, dict(id='dsht_chart', tag='扫键'))['match'])
        self.assertIsNone(kb.study(self.d, dict(id='dsht_chart', tag='扫键', at=0))['match'])

    def test_native_cell_position_uses_source_line_and_column(self):
        self.assertEqual(patterns.cell_at(['(150){4}1/4-6[4:1],2,'], 1, 11, '4'), '1/4-6[4:1]')
        self.assertIsNone(patterns.cell_at(['1,2,'], 1, 1, '3'))
        self.assertIsNone(patterns.cell_at(['1,||Comment'], 1, 6, '1'))

    def test_one_stroke_not_just_multiple_legs(self):
        start = dict(
            t=0, k='slide', head=True, p='1', move=0.5, end=1, tail='4', path=['1-3', '3-4']
        )
        second = dict(t=0.5, k='slide', head=True, p='4', move=1, end=1.5, tail='7', path=['4-7'])
        self.assertNotIn('一笔画', patterns.windows([start]))
        self.assertIn('一笔画', patterns.windows([start, second]))
        self.assertNotIn('一笔画', patterns.windows([start, dict(second, p='3')]))
        self.assertNotIn('错位', patterns.windows([start, second]))
        self.assertIn('错位', patterns.windows([start, dict(t=0.25, k='tap', p='7')]))
        self.assertIn('扫键', patterns.windows(fake_rows()))
        self.assertNotIn('扫键', patterns.windows([dict(x, t=1) for x in fake_rows()]))

    def test_peer_and_opt_out_cannot_request_material(self):
        with self.assertRaises(ValueError):
            c.new_session('mock', 'auto', 'x', knowledge='invalid')
        j = c.new_session('mock', 'auto', 'x')
        answer = dict(action='knowledge', op='search', tag='扫键')
        with patch.object(kb, 'load', side_effect=AssertionError('isolation failed')):
            for stage, mode in [
                ('critique', 'local'),
                ('write', 'off'),
            ]:
                j.update(stage=stage, knowledge=mode)
                self.assertFalse(learning.enabled(j))
                self.assertFalse(extras.serve(self.p, j, answer, ''))

    def test_no_target_or_network_in_local_mode(self):
        job = c.new_session('mock', 'auto', '创作一份扫键谱', knowledge='local')
        job.update(stage='plan', revision=1)
        with patch.object(kb, 'download', side_effect=AssertionError('no network')):
            self.assertTrue(learning.prompts(self.p, job, {})['library']['examples'])
            job['excludeSong'] = 'Test Tune'
            self.assertFalse(learning.prompts(self.p, job, {})['library']['examples'])
            self.assertTrue(
                learning.serve(
                    self.p, job, dict(action='knowledge', op='study', id='dsht_chart'), ''
                )
            )
            self.assertIn('error', job['pendingTool']['result'])
            self.assertFalse(job['parts'])

    def test_local_parser_malformed_download_does_not_replace(self):
        with patch.object(kb, 'download', return_value=('{}', 'etag')):
            with self.assertRaises(ValueError):
                kb.refresh(self.d)
        self.assertEqual(kb.summary(self.d)['sheets'], 1)

    def test_negation_is_not_a_positive_reference_request(self):
        self.assertNotIn('键盘谱', kb.detect(self.data, '不要纯键盘谱，星星排列要好看'))
        self.assertNotIn('扫键', kb.detect(self.data, '避免连续扫键'))
        self.assertIn('扫键', kb.detect(self.data, '不要纯键盘谱，增强扫键'))
        self.assertIn('扫键', kb.detect(self.data, '开头不要扫键，终段加扫键'))

    def test_recall_only_selected_authorised_studies(self):
        j = c.new_session('mock', 'auto', '扫键', knowledge='local')
        j.update(stage='plan', actions=[{}], revision=1)
        learning.serve(self.p, j, dict(action='knowledge', op='study', id='dsht_chart', tag='扫键'), '')
        self.assertEqual(learning.prompts(self.p, j, {})['library']['studied'][0]['turn'], 1)
        j.update(stage='write')
        selected = dict(activeSegment=dict(studyTurns=[-1, '1', 1, 1, 99]))
        self.assertEqual(len(learning.prompts(self.p, j, selected)['library']['recalled']), 1)
        self.assertFalse(learning.prompts(self.p, j, {})['library']['recalled'])
        j['excludeSong'] = '别名'
        self.assertFalse(learning.prompts(self.p, j, selected)['library']['recalled'])
        j.update(stage='critique', excludeSong='')
        self.assertNotIn('library', learning.prompts(self.p, j, selected))
        j.update(stage='write', knowledge='off')
        self.assertNotIn('library', learning.prompts(self.p, j, selected))

    @unittest.skipUnless(chart.muri_available(), 'MiaCode required')
    def test_manual_import_read_only(self):
        raw = '&title=Sample\n&lv_5=13\n&first=1\n&inote_5=(180){16}7,8,1,2,\nE'
        row = kb.local_import(self.d, raw, 5, ['扫键'])
        r = kb.study(self.d, dict(id=row['id'], tag='扫键'))
        self.assertEqual(r['events'][0]['t'], 1)
        self.assertEqual(r['match']['start'], 1)
        self.assertNotIn('simai', str(r).lower().replace('simai 秒', ''))
        self.assertTrue(learning.pin(self.d, dict(id=row['id'], tag='扫键')))

    def test_community_filters_actual_labels(self):
        records = [
            dict(title='No label', id='q', publicTags=[], levels=[''] * 4 + ['13']),
            dict(title='Hit', id='v', publicTags=['扫键'], levels=[''] * 4 + ['12', '13']),
        ]
        with patch('ndua.studio.catalog_download', return_value=json.dumps(records)) as req:
            res = kb.search(
                self.d, dict(tag='扫键', source='maj', difficulty='master'), online=True
            )
            self.assertEqual(res['total'], 1)
            self.assertEqual(res['results'][0]['id'], 'maj_v_5')
            self.assertEqual(req.call_args.args[2]['search'], 'tag:扫键')

    def test_no_raw_material_in_ordinary_turns(self):
        q = fixtures.AgentLoop()
        q.setUp()
        self.addCleanup(q.tearDown)
        self.addCleanup(q.doCleanups)
        q.folder = self.p
        c.write(self.p / 'analysis.json', dict(duration=5.1))
        c.write(
            self.p / 'project.json',
            dict(
                state=dict(title='Target', bpm=120, first=1, simai='', difficulty='Master'),
                revision=1,
            ),
        )
        q.job = c.new_session(
            'mock', 'auto', '扫键练习', connection='api', knowledge='local', separate=False
        )
        q.job['arrangementVersion'] = 1  # Resumed paired-phrase job with opt-in lookup
        q.answers = [
            fixtures.READ,
            dict(action='knowledge', op='search', tag='扫键'),
            dict(action='knowledge', op='study', id='dsht_chart', tag='扫键'),
            fixtures.PLAN,
            fixtures.edit(fixtures.FIRST),
            fixtures.ACCEPT,
            fixtures.edit(fixtures.SECOND),
            fixtures.ACCEPT,
            fixtures.FINISH,
        ]
        job = q.drive()
        self.assertEqual(job['status'], 'complete', job['error'])
        self.assertEqual(q.calls[1][0]['library']['examples'][0]['tag'], '扫键')
        self.assertEqual(q.calls[2][0]['toolResult']['total'], 1)
        self.assertEqual(q.calls[3][0]['toolResult']['events'][0]['p'], '7')
        self.assertNotIn('toolResult', q.calls[4][0])
        self.assertNotIn('examples', q.calls[4][0]['library'])
        self.assertEqual(job['parts'], [fixtures.FIRST, fixtures.SECOND])
        self.assertEqual(len(job['versions']), 2)
        self.assertEqual(job['actions'][2]['stage'], 'plan')
        turn = c.read(self.p / 'sessions' / job['id'] / 'turns/002-input.json')
        self.assertIn('knowledge library', turn['role'])
        self.assertNotIn('Do not use other chart data.', turn['payload']['instruction'])


if __name__ == '__main__':
    unittest.main()
