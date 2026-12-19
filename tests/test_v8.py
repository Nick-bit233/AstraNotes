"""Offline V8 tests: deterministic musical fixtures and isolated, scripted author turns."""

from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import numpy as np
from ndua import chart, conductor, configuration, rehearsal as studies, sampling
from ndua import v7
from tests.test_v7 import run_plan


def slide(*keys, beat=0):
    return dict(
        beat=beat, move=beat + 0.5, t=beat, p=keys[0][0], path=list(keys), tail=keys[-1][-1]
    )


class ShapeGuard(unittest.TestCase):
    def test_anchor_span_and_density_checks_before_writing(self):
        segment = dict(
            start=0,
            barSeconds=2,
            bpm=120,
            barCount=8,
            fromBar=1,
            toBar=8,
            allocation=dict(windows=[[1, 4], [5, 8]], mixed=1, lead=0),
        )
        job = dict(plan=dict(segments=[segment]), controls=dict(style=60))
        row = dict(events=[dict(t=0, beat=0, p='1', k='tap')], bpm=120, bars=8)
        self.assertTrue(studies.candidate(job, 0, row)['insufficientStarts'])
        segment['referenceBars'] = [3, 6]
        row['bars'] = 4
        fit = studies.candidate(job, 0, row)
        self.assertEqual(fit['suggestedAt'], 3)
        self.assertFalse(fit['insufficientStarts'])

    def test_actual_assembly_rechecks_the_original_paths(self):
        seg = dict(start=0, barSeconds=2, fromBar=1, toBar=4)
        original = slide('1p5')
        item = dict(imitation='approved', groups=[dict(target=[1, 4], events=[original])])
        j = dict(movements=[item], plan=dict(segments=[seg]))
        self.assertFalse(studies.audit(j, [original], [seg])['failures'])
        self.assertTrue(studies.audit(j, [slide('1-5')], [seg])['failures'])
        self.assertTrue(studies.audit(j, [], [seg])['failures'])

    def test_reused_section_checks_actual_source(self):
        a = dict(start=0, barSeconds=2, fromBar=1, toBar=4)
        b = dict(start=8, barSeconds=2, fromBar=5, toBar=8)
        same = slide('1p5')
        link = dict(id='L1', section=1, source=[1, 4], target=[5, 8])
        j = dict(
            parts=['A', 'B'],
            movements=[dict(slideEvents=[same], groups=[]), dict(groups=[], derived=[link])],
            plan=dict(segments=[a, b]),
        )
        self.assertFalse(studies.audit(j, [dict(same, t=8)], [b])['failures'])
        self.assertTrue(studies.audit(j, [dict(slide('1q5'), t=8)], [b])['failures'])
        self.assertTrue(studies.audit(j, [slide('1q5'), dict(same, t=8)], [a, b])['failures'])

    def test_shift_arc_and_family(self):
        guard = studies.check_paths
        self.assertFalse(guard([slide('1-5')], [slide('2-6')]))
        self.assertFalse(guard([slide('1-5')], [slide('1-4')]))
        self.assertFalse(guard([slide('1>4')], [slide('4<7')]))
        self.assertFalse(guard([slide('1^3')], [slide('1>3')]))
        for a, b in [
            ('1p5', '1q5'),
            ('1p5', '1pp5'),
            ('1-5', '1>5'),
            ('1-5', '2-4'),
            ('1V35', '1v5'),
            ('1w5', '1-5'),
            ('1s5', '1z5'),
            ('1<7', '1>7'),
            ('1>4', '1>3'),
        ]:
            self.assertTrue(guard([slide(a)], [slide(b)]), (a, b))

    def test_chains_heads_order(self):
        guard = studies.check_paths
        self.assertTrue(guard([slide('1-4', '4p6')], [slide('1-6')]))
        self.assertTrue(guard([slide('1-4', '4p6')], [slide('1p4', '4-6')]))
        same = [slide('1-4'), slide('1p6')]
        self.assertFalse(guard(same, same[::-1]))
        self.assertTrue(guard(same, [slide('1-4'), slide('2p6')]))
        self.assertTrue(guard(same, [slide('1-4'), slide('1p6', beat=1)]))
        self.assertTrue(
            guard([slide('1-4'), slide('5p8', beat=1)], [slide('5p8'), slide('1-4', beat=1)])
        )
        self.assertTrue(
            guard([slide('1-4'), slide('1-4', beat=1)], [slide('1-4'), slide('5-8', beat=1)])
        )


class WholeImitation(unittest.TestCase):
    def test_version_and_prompts(self):
        j = conductor.new_session('mock', 'auto', 'draft', knowledge='local', arrangement_version=8)
        self.assertTrue(studies.enabled(j))
        for stage in ('understand', 'select', 'transfer', 'adapt', 'final'):
            j['stage'] = stage
            self.assertIn(studies.RULE, v7.frame(j, 'prompt[[end]]', {})[1])
        self.assertFalse(studies.enabled(conductor.new_session('mock', 'auto', 'chat')))
        self.assertFalse(
            studies.enabled(
                conductor.new_session(
                    'mock', 'auto', 'old', knowledge='local', arrangement_version=7
                )
            )
        )

    def test_reuse_and_reselect(self):
        with tempfile.TemporaryDirectory() as t:
            d = Path(t)
            j = conductor.new_session('mock', 'auto', 'draft', knowledge='local', style=0, arrangement_version=8)
            j.pop('singleVoice',None)  # resume the previous protocol
            with patch(
                'ndua.budget.calibrate',
                return_value=dict(
                    low=3, high=24, limits=dict(continuousMax=12, lightMin=0, highMax=90)
                ),
            ), patch('ndua.axes.calibrate', return_value=[]):
                v7.set_plan(d, j, run_plan(), dict(duration=33))
            self.assertEqual(j['stage'], 'sample')
            for _ in range(2):
                sampling.commit(
                    d,
                    j,
                    dict(
                        action='sample',
                        summary='主声部',
                        rhythm='稳定',
                        bars=[[4, 0, 1, 2, 3]] * 8,
                        peaks=[],
                    ),
                )
            sampling.commit(d, j, dict(action='lock', summary='全曲通过'))
            j['parts'][0] = '(120){4}' + '1,2,3,4,' * 8
            v7.stage_section(j, 1)
            self.assertEqual(j['stage'], 'adapt')
            self.assertEqual(len(j['movements'][1]['derived'][0]['workingBars']), 8)
            m = j['movements'][0]
            m.update(imitation='old', failedStudy='fail', studyAlignment=100)
            v7.revisit(j, 0, '换参考', dict(reselect=True))
            self.assertEqual(j['stage'], 'select')
            self.assertNotIn('imitation', m)
            self.assertNotIn('failedStudy', m)

    @unittest.skipUnless(chart.muri_available(), 'requires MiaCode')
    def test_complete_pipeline(self):
        from tests.test_conductor import AgentLoop

        loop = AgentLoop()
        loop.setUp()
        self.addCleanup(loop.tearDown)
        self.addCleanup(loop.doCleanups)
        j = loop.job = conductor.new_session(
            'mock',
            'auto',
            'test',
            knowledge='local',
            connection='api',
            reviewer=True,
            arrangement_version=8,
            audio=False,
            style=0,
        )
        j.update(revision=1, handsEnabled=False)
        conductor.write(loop.folder / 'analysis.json', dict(duration=8.1, bpm=120, first=0))
        flux = np.zeros(1620)
        flux[0::100] = 1
        np.savez(loop.folder / 'features.npz', onset=flux, env=np.ones(1620))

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
        initial = dict(action='observe', summary='观察', motif='轮答', swap='无', space='无')
        body = '(120){4}1,2,3,4,\n5,6,7,8,\n1,2,3,4,\n5,6,7,8,\nE'
        raw = chart.native_analysis(body, 0, markers=True)
        ev = configuration.events_from(raw['markers'], body, 0)
        src = dict(
            id='dx_other',
            clip=9,
            title='privateRef',
            designer='d',
            version='x',
            start=0,
            end=8,
            level='13',
            bars=4,
            events=ev,
            bpm=120,
            matches=[],
            cells=[[e['beat'], e['p']] for e in ev],
        )
        loop.answers = [
            run_plan((4,)),
            dict(action='voice_plan',summary='主唱',changes=[dict(bar=1,stem='vocals',name='主唱',reason='清晰的唱句开头')]),
            dict(
                action='sample',
                summary='听取主奏',
                rhythm='四分',
                bars=[[4, 0, 1, 2, 3]] * 4,
                peaks=[],
            ),
            dict(action='voice_check',summary='清晰起音',remove=[]),
            dict(action='lock', summary='整体确认'),
            dict(action='select', pick='R1', summary='轮答'),
            dict(action='write', text=body, summary='完整仿写'),
            dict(action='write', text=body.replace('1,2,', '1b,2,', 1), summary='首拍加强'),
            initial,
            dict(action='critique', summary='通过', repair=[], **{'pass': ['S1']}),
            dict(action='finish', summary='签收', satisfied=True),
        ]
        with patch(
            'ndua.budget.calibrate',
            return_value=dict(
                low=12, high=25, limits=dict(highMax=70, lightMin=10, continuousMax=12)
            ),
        ), patch('ndua.axes.calibrate', return_value=[]), patch(
            'ndua.composition.catalog', return_value=dict(tags=[], levels=[])
        ), patch(
            'ndua.section_source.offer', return_value={'R1': src}
        ):
            j = loop.drive()
        self.assertEqual(j['status'], 'complete', j.get('error'))
        self.assertEqual(j['parts'][0].count('1b'), 1)
        self.assertEqual(j['movements'][0]['imitation'], body)
        self.assertEqual(j['versions'][0]['turn'], 8)
        self.assertEqual(loop.calls[2][0]['voiceSpans'][0]['name'],'主唱')
        self.assertEqual(loop.calls[7][0]['imitation'], body)
        self.assertEqual(loop.calls[5][0]['lockedTiming']['counts'], [4] * 4)
        self.assertEqual(loop.calls[6][0]['lockedTiming'], loop.calls[7][0]['lockedTiming'])
        self.assertIn('studyTiming', loop.calls[7][0])
        for req, _, _ in loop.calls[:5]:
            self.assertNotIn('pool', req)
            self.assertNotIn('catalog', req)
            self.assertNotIn('availableTags', req)
            self.assertNotIn('transients', req.get('media',{}))
        self.assertNotIn('privateRef', str(loop.calls[8][0]))
        self.assertNotIn('lockedTiming', loop.calls[8][0])
        self.assertIn('timing', loop.calls[9][0]['checks']['S1'])
        self.assertIn('paths', loop.calls[9][0]['checks']['S1'])
