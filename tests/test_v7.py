"""Offline regression tests. Never creates a Codex thread or opens the studio."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from ndua import axes, budget, chart, conductor, section_source, v7, action_groups


def run_plan(lengths=(8, 8), mode='adapt', meter='4/4'):
    segs = []
    cursor = 1
    for count in lengths:
        segs.append(
            dict(
                name='段',
                fromBar=cursor,
                toBar=cursor + count - 1,
                meter=meter,
                voice='主声部',
                rhythm='切分',
                mood='稳',
                motion='由下转上',
                effort='留白',
                mixed=0,
                lead=0,
            )
        )
        cursor += count
    return dict(
        action='plan',
        summary='test',
        bpm=120,
        first=0,
        level='13',
        segments=segs,
        returns=(
            [
                dict(
                    firstBar=1,
                    againBar=lengths[0] + 1,
                    bars=min(lengths[:2]),
                    cue='重复',
                    keep='重音',
                    change='旋转',
                    mode=mode,
                )
            ]
            if len(segs) > 1
            else []
        ),
    )


class WholeSection(unittest.TestCase):
    def test_stem_inspect_note_is_not_a_frame_array(self):
        from ndua import positions
        grid = positions.Index(dict(bpm=120, first=0, simai=''), 10)
        out = positions.model_action(grid, dict(action='stem', stem='drums', start='B2:1',
                                               end='B3:1', inspect='核查鼓花'))
        self.assertEqual((out['start'], out['end']), (2, 4))
        self.assertEqual(out['summary'], '核查鼓花')
        self.assertNotIn('inspect', out)
        self.assertEqual(positions.model_action(grid, dict(action='preview', inspect=['B2:2']))['inspect'], [2.5])

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.folder = Path(self.tmp.name)
        self.job = conductor.new_session('mock', 'auto', 'task', knowledge='local', arrangement_version=7, style=0)
        self.job['revision'] = 1

    def plan(self, *args, **kwargs):
        with patch('ndua.budget.calibrate', return_value={}), patch(
            'ndua.axes.calibrate', return_value=[]
        ):
            v7.set_plan(self.folder, self.job, run_plan(*args, **kwargs), dict(duration=200))

    def test_version(self):
        self.assertEqual(self.job['arrangementVersion'], 7)
        self.assertTrue(budget.enabled(self.job))
        self.assertEqual(conductor.new_session('mock', 'auto', 'task')['arrangementVersion'], 1)
        self.assertEqual(
            conductor.new_session('mock', 'auto', 'task', knowledge='local', arrangement_version=6)[
                'arrangementVersion'
            ],
            6,
        )

    def test_lengths(self):
        self.assertEqual(section_source.lengths({'barCount': 2}), [])
        for n in (4, 8, 12, 16):
            spans = section_source.lengths({'barCount': n})
            self.assertEqual(spans[0], n)
            self.assertNotIn(2, spans)

    def test_short(self):
        self.plan((2, 8), 'compare')
        self.assertEqual(self.job['stage'], 'compose')
        self.assertEqual(self.job['budget']['windows'][0], [])

    def test_tiny_sections(self):
        with self.assertRaises(ValueError):
            self.plan((2, 2, 2))

    def test_copy(self):
        for meter, body in [('4/4', '{4}1,2,3,4,'), ('3/4', '{4}1,2,3,')]:
            self.plan(meter=meter)
            self.job['parts'][0] = '(120)' + body * 8
            v7.stage_section(self.job, 1)
            self.assertEqual(self.job['stage'], 'compose')
            text = section_source.copied_text(self.job, 1)
            result = chart.timing(text, 0)
            self.assertEqual(result['errors'], [])
            self.assertEqual(result['end'], 8 * int(meter[0]) * 0.5)
            self.assertEqual(result['combo'], 8 * int(meter[0]))

    def test_partial_cannot_commit_as_whole(self):
        self.plan((8, 12))
        self.job['parts'][0] = '(120){4}' + '1,2,3,4,' * 8
        v7.stage_section(self.job, 1)
        with self.assertRaises(ValueError):
            section_source.copied_text(self.job, 1)

    def test_timing(self):
        self.assertEqual(section_source.relocate('1-6[0.5##0.25]', 120, 240), '1-6[0.25##0.125]')
        self.assertEqual(section_source.relocate('1-6[4:1]', 120, 240), '1-6[4:1]')

    def test_spatial(self):
        self.assertEqual(axes.axis(1, 8), '垂直')
        self.assertEqual(axes.axis(8, 2), '1–5')
        self.assertEqual(axes.axis(3, 5), '4–8')
        self.assertEqual(axes.axis(1, 4), '水平')
        self.assertEqual(axes.axis(2, 7), '垂直')
        events = [dict(p=str(p), t=i * 0.3) for i in range(12) for p in (2, 7)]
        self.assertEqual(axes.measure(events)['longest'], 12)
        self.assertFalse(axes.measure(events[:2])['runs'])
        self.assertEqual(axes.measure([])['samples'], 0)

    def test_actual_dense_protection_with_rest(self):
        self.plan((8,))
        seg = self.job['plan']['segments'][0]
        events = [
            dict(p=str(p), beat=i, t=i * 0.5, k='tap')
            for i in range(32)
            if i // 4 != 3
            for p in ((1, 2) if i < 8 else (3,))
        ]
        row = dict(events=events, bars=8)
        group = section_source.protect(row, seg, 0, 'high', '持续双押', 1)
        self.assertFalse(action_groups.verify(group, events, 'high')['failures'])
        sparse = [e for e in events if e['p'] != '2']
        self.assertTrue(action_groups.verify(group, sparse, 'high')['failures'])
        with self.assertRaises(ValueError):
            section_source.protect(dict(row, bars=2), seg, 0, 'high', 'x', 1)

    def test_verdict(self):
        self.plan()
        j = self.job
        j.update(
            parts=['A', 'B'], blindDecision={'space': '无'}, musicAudit={'axes': {'sections': []}}
        )
        with self.assertRaises(ValueError):
            v7.verdict(
                j, dict(action='critique', summary='通过', repair=[], **{'pass': ['S1', 'S2']})
            )
        with patch('ndua.section_source.derive', return_value=[]):
            v7.verdict(
                j,
                dict(
                    action='critique',
                    summary='退回',
                    repair=[dict(id='L1', section=2, bars=[9, 16], reason='未递进')],
                    **{'pass': ['S1', 'S2']}
                ),
            )
        self.assertEqual(j['stage'], 'compose')
        self.assertEqual(j['index'], 1)
        self.assertEqual(j['groupRepairs'][0]['id'], 'L1')

    def test_blind_first(self):
        self.job['stage'] = 'critique'
        role, ins, payload = v7.frame(self.job, v7.BLIND + '[[end]]' + 'long report', {})
        self.assertNotIn('long report', ins)
        self.assertNotIn('checks', payload)
        self.assertNotIn('controls', payload)
        self.assertIn('独立', role)

    def test_compare_with_previous_section_without_cloning(self):
        self.plan(mode='compare')
        self.job['parts'][0] = '(120){4}' + '1,2,3,4,' * 8
        v7.stage_section(self.job, 1)
        self.assertEqual(self.job['stage'], 'select')
        self.assertEqual(self.job['movements'][1]['derived'], [])
        self.assertEqual(len(section_source.derive(self.job, 1, compare=True)[0]['workingBars']), 8)

    @unittest.skipUnless(chart.muri_available(), 'MiaCode not installed')
    def test_complete_review_loop(self):
        from tests.test_conductor import AgentLoop

        loop = AgentLoop()
        loop.setUp()
        self.addCleanup(loop.tearDown)
        self.addCleanup(loop.doCleanups)
        loop.job = conductor.new_session(
            'mock',
            'auto',
            'test',
            knowledge='local',
            arrangement_version=7,
            connection='api',
            reviewer=True,
            audio=False,
            style=0,
        )
        loop.job.update(revision=1, handsEnabled=False)
        conductor.write(loop.folder / 'analysis.json', dict(duration=5.1, bpm=120, first=0))

        def check(state, duration, markers=None):
            native = chart.native_analysis(state['simai'], state['first'], markers=True)
            markers.extend(native['markers'])
            return dict(static=0, dynamic=0, syntax=[], entries=[])

        conductor.chart.muri.side_effect = check
        conductor.attachments.side_effect = lambda *args: (
            ['frame'],
            None,
            dict(clipStart=0, frames=1),
        )
        initial = dict(action='observe', summary='观察', motif='短按', swap='无', space='无')
        loop.answers = [
            run_plan((2,)),
            dict(action='write', text='(120){4}1,3,4,5,7,8,,1,\nE', summary='写入'),
            initial,
            dict(
                action='critique',
                summary='退回',
                repair=[dict(id='S1', section=1, bars=[1, 2], reason='句尾需调整')],
                **{'pass': []}
            ),
            dict(action='write', text='(120){4}1,3,4,5,7,8,,2,\nE', summary='调整'),
            initial,
            dict(action='critique', summary='通过', repair=[], **{'pass': ['S1']}),
            dict(action='finish', summary='定稿', satisfied=True),
        ]
        with patch(
            'ndua.budget.calibrate',
            return_value=dict(
                low=4, high=16, limits=dict(highMax=70, lightMin=10, continuousMax=12)
            ),
        ), patch('ndua.axes.calibrate', return_value=[]), patch(
            'ndua.composition.catalog', return_value=dict(tags=[], levels=[])
        ):
            j = loop.drive()
        self.assertEqual(j['status'], 'complete', j.get('error'))
        self.assertEqual(len(j['independentReviews']), 2)
        self.assertNotIn('checks', loop.calls[2][0])
        self.assertIn('checks', loop.calls[3][0])
        self.assertNotIn('wholePlan', loop.calls[2][0])
        self.assertEqual(j['revision'], j['peerReport']['revision'])
