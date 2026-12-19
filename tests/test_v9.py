"""V9 selective-onset contract. Scripted agents, real notation and timing checks."""

from copy import deepcopy
from pathlib import Path
import unittest
from unittest.mock import patch

import numpy as np

from ndua import (
    action_groups,
    arranger,
    budget,
    chart,
    composition,
    conductor as c,
    configuration,
    fidelity,
    listening,
    music_review,
    rehearsal,
    sampling,
    section_source,
    v7,
)
from tests.test_v7 import run_plan


def taps(div, bars=4):
    return (
        '(120)'
        + ''.join(
            '{' + str(div) + '}' + ''.join(f'{i%8+1},' for i in range(b * div, (b + 1) * div)) + '\n'
            for b in range(bars)
        )
        + 'E'
    )


def recorded_job():
    seg = dict(
        start=0.0,
        end=8.0,
        barSeconds=2.0,
        beats=4,
        bpm=120,
        fromBar=1,
        toBar=4,
        barCount=4,
        allocation=dict(mixed=0, lead=0, windows=[[1, 4]]),
    )
    events = sampling.decode(
        seg, dict(bars=[[16, *range(16)]] * 4, summary='候选', rhythm='十六分', peaks=[])
    )
    return dict(
        arrangementVersion=9,
        plan=dict(segments=[seg]),
        movements=[{}],
        sampling=dict(sections=[events], locked=True),
        controls=budget.settings(0),
    )


class SelectiveTiming(unittest.TestCase):
    def test_new_and_resumed_defaults(self):
        j = c.new_session('test', 'auto', 'x', knowledge='local')
        self.assertEqual(j['arrangementVersion'], 10)
        self.assertTrue(j['stems'] and j['images'] and j['audio'])
        self.assertTrue(
            all(
                f(j)
                for f in (
                    sampling.required,
                    sampling.flexible,
                    rehearsal.enabled,
                    budget.enabled,
                    composition.active,
                    listening.active,
                )
            )
        )
        for v, expected in [(10, 'spec'), (9, 'spec'), (8, 'fourwave')]:
            a = c.new_session(
                'test', 'auto', 'x', knowledge='local', arrangement_version=v, separate=True
            )
            a['parts'] = ['']
            sampling.init(a)
            self.assertEqual((a['listenTrack'], a['listenView']), listening.presets()[expected])
        self.assertFalse(c.new_session('test', 'auto', 'x', knowledge='local', separate=False)['stems'])
        self.assertFalse(sampling.required(c.new_session('test', 'auto', 'x', knowledge='off')))

    def test_subset_not_coverage_and_not_mutable(self):
        j = recorded_job()
        original = deepcopy(j['sampling'])
        segs = j['plan']['segments']
        # Keep only the start of each repeated group. Chords count once.
        ev = [dict(t=n * 0.5, k='tap') for n in range(16) for _ in range(2)]
        ev.extend(
            [
                dict(t=0, k='slide', move=0.29, end=0.375),
                dict(t=1, k='hold', end=1.32),
                dict(t=1.19, k='slide', head=False, move=1.31, end=1.625),
            ]
        )
        for whole in (False, True):
            r = sampling.check(j, ev, segs, whole)
            self.assertFalse(r['failures'])
            row = r['sections'][0]
            self.assertEqual(row['attacks'], 16)
            self.assertEqual(row['tailPoints'], [0.375, 1.625])
            self.assertEqual(row['unusedCount'], 46)
            self.assertNotIn('missing', row)
            self.assertEqual(sampling.check(j, [], segs, whole)['failures'], [])
            bad = sampling.check(j, ev + [dict(k='touch', t=0.1875)], segs, whole)
            self.assertEqual(len(bad['failures']), 1)
            self.assertEqual(bad['sections'][0]['extra'], [0.1875])
            for t in (-0.1, 8.0, 8.1):
                self.assertTrue(sampling.check(j, ev + [dict(k='tap', t=t)], segs, whole)['failures'])
        self.assertEqual(j['sampling'], original)
        self.assertIn(
            '未兑现', sampling.check(dict(j, arrangementVersion=8), ev, segs, True)['failures'][0]
        )

    def test_tolerance_boundaries_and_cross_section_tail(self):
        j = recorded_job()
        a = j['plan']['segments'][0]
        b = dict(a, start=8, end=16, fromBar=5, toBar=8)
        j['plan']['segments'].append(b)
        j['movements'].extend([{}])
        j['movements'][0]['releaseTimes'] = [8.0]
        j['sampling']['sections'].append(dict(points=[8.0, 8.25, 8.5, 8.75]))
        partial = sampling.check(j, [dict(k='tap', t=8.25009)], [b])
        self.assertFalse(partial['failures'])
        self.assertEqual(partial['sections'][0]['unusedCount'], 2)
        self.assertEqual(partial['sections'][0]['tailPoints'], [8.0])
        whole = sampling.check(
            j, [dict(k='tap', t=8.25011), dict(k='hold', t=7.0, end=8.0)], [a, b], True
        )
        self.assertEqual(whole['sections'][1]['extra'], [8.25011])
        self.assertEqual(whole['sections'][1]['tailPoints'], [8.0])
        self.assertEqual(len(whole['failures']), 1)

    def test_review_scope(self):
        j = c.new_session('mock', 'auto', 'x', knowledge='local')
        for stage in ('select', 'transfer', 'adapt', 'compose', 'final', 'critique'):
            j['stage'] = stage
            _, message, _ = v7.frame(
                j,
                'x[[end]]',
                (
                    {}
                    if stage == 'critique'
                    else dict(lockedTiming=[] if stage == 'final' else dict(section=1))
                ),
            )
            self.assertNotIn(sampling.LOCK, message)
            self.assertIn(
                sampling.REVIEW_SELECTION if stage == 'critique' else sampling.SELECTIVE, message
            )
        j.update(arrangementVersion=8, stage='adapt')
        self.assertIn(sampling.LOCK, v7.frame(j, 'x[[end]]', dict(lockedTiming=dict(section=1)))[1])

    def test_sparse_plan_can_use_dense_keys_but_not_lose_stars(self):
        j = recorded_job()
        j['sampling']['sections'][0]['points'] = [i / 4 for i in range(32)]
        orig = [dict(k='tap', t=i / 8, beat=i / 4, p=str(i % 8 + 1)) for i in range(64)]
        actual = [dict(k='tap', t=i / 4, beat=i / 2, p=str(i % 8 + 1)) for i in range(32)]
        ref = dict(bars=4, bpm=120, events=orig)
        self.assertFalse(rehearsal.candidate(j, 0, ref)['tooManyGroups'])
        self.assertTrue(rehearsal.candidate(dict(j, arrangementVersion=8), 0, ref)['tooManyGroups'])
        g = section_source.protect(ref, j['plan']['segments'][0], 0, 'low', '顺行', 1)
        g.update(allowReduction=True, retimed=True)
        g['minTotal'].pop('hits', None)
        self.assertFalse(action_groups.verify(g, actual, 'low')['failures'])
        self.assertTrue(action_groups.verify(g, actual[:3], 'low')['failures'])
        self.assertTrue(rehearsal.check_paths([dict(move=0.5, beat=0, p='1', path=['1p5'])], actual))

    @unittest.skipUnless(chart.muri_available(), 'requires MiaCode')
    def test_full_loop_with_thinning_off_grid_retry_and_repair(self):
        from tests.test_conductor import AgentLoop

        loop = AgentLoop()
        loop.setUp()
        self.addCleanup(loop.tearDown)
        self.addCleanup(loop.doCleanups)
        j = loop.job = c.new_session(
            'mock',
            'auto',
            'test',
            knowledge='local',
            connection='api',
            reviewer=True,
            style=0,
            separate=False,
        )
        j.update(revision=1, handsEnabled=False)
        c.write(loop.folder / 'analysis.json', dict(duration=8.1, bpm=120, first=0))
        np.savez(loop.folder / 'features.npz', onset=np.ones(1620), env=np.ones(1620))

        def check(state, duration, markers=None):
            raw = chart.native_analysis(state['simai'], state['first'], markers=True)
            markers.extend(raw['markers'])
            return dict(static=0, dynamic=0, syntax=[], entries=[])

        c.chart.muri.side_effect = check
        c.attachments.side_effect = lambda *args: (['frame'], 'mix', dict(clipStart=0, frames=1))
        dense = taps(16)
        study = taps(8)
        final = taps(4)
        corrected = study.replace('1,2,', '1b,2,', 1)
        bad = study.replace('{8}1,2,', '{32}1,2,,,,,,,{8}', 1)
        ev = configuration.events_from(
            chart.native_analysis(dense, 0, markers=True)['markers'], dense, 0
        )
        src = dict(
            id='dx_other',
            clip=9,
            title='anonymous_source',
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
        observe = dict(action='observe', summary='盲审', motif='顺行', swap='无', space='无')
        repair = dict(
            action='critique',
            summary='退回',
            repair=[dict(id='S1', section=1, bars=[1, 4], reason='动机前后不连贯')],
            **{'pass': []},
        )
        loop.answers = [
            run_plan((4,)),
            dict(action='targets', summary='主唱', targets=[dict(bar=1, source='vocals', name='主唱')]),
            dict(action='mark', summary='十六分', rows=[[n, 16, *range(16)] for n in range(1, 5)]),
            dict(action='select', pick='R1', summary='顺行'),
            dict(action='write', text=bad, summary='超出起音范围'),
            dict(action='write', text=study, summary='整组减半'),
            dict(action='write', text=final, summary='再降一层'),
            observe,
            repair,
            dict(action='write', text=corrected, summary='恢复节奏层'),
            observe,
            dict(action='critique', summary='通过', repair=[], **{'pass': ['S1']}),
            dict(action='finish', summary='签收', satisfied=True),
        ]
        limits = dict(low=12, high=30, limits=dict(highMax=70, lightMin=0, continuousMax=12))
        with patch('ndua.budget.calibrate', return_value=limits), patch(
            'ndua.axes.calibrate', return_value=[]
        ), patch('ndua.composition.catalog', return_value=dict(tags=[], levels=[])), patch(
            'ndua.section_source.offer', return_value={'R1': src}
        ), patch(
            'ndua.listening.render_mix', return_value=np.zeros(8 * listening.SR)
        ), patch(
            'ndua.perception.wav', return_value='audio'
        ):
            j = loop.drive()
        self.assertEqual(j['status'], 'complete', (j['error'], j.get('diagnostic'), j['history'][-3:]))
        self.assertTrue(any('计划外起音' in row['summary'] for row in j['history']))
        self.assertEqual(j['sampling']['points'], 64)
        self.assertEqual(j['musicAudit']['timing']['sections'][0]['unusedCount'], 32)
        self.assertEqual(j['parts'], [corrected])
        self.assertEqual(j['movements'][0]['imitation'], study)
        self.assertEqual(len(j['independentReviews']), 2)
        self.assertEqual(loop.calls[8][0]['checks']['S1']['timing'], dict(section=1, extra=[]))
        self.assertNotIn('unusedCount', str(loop.calls[8][0]['measures']['timing']))
        self.assertEqual(j['movements'][0]['studyTiming'][0]['unusedCount'], 32)
        self.assertNotIn('lockedTiming', loop.calls[7][0])
        for n in (3, 4, 5, 6, 9):
            self.assertEqual(loop.calls[n][0]['lockedTiming']['policy'], 'allowedOnsets')
            self.assertIn(sampling.SELECTIVE, loop.calls[n][0]['instruction'])
        self.assertIn(rehearsal.IMITATE_SELECTIVE, loop.calls[4][0]['instruction'])
        self.assertIn(rehearsal.ADAPT_SELECTIVE, loop.calls[6][0]['instruction'])
        self.assertFalse(loop.answers)
