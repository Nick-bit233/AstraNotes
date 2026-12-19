"""The author chooses every instant. Tests supply decisions, never predicted peaks."""

from copy import deepcopy
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from ndua import (
    chart,
    conductor,
    configuration,
    music_review,
    rehearsal,
    sampling,
    section_source,
    v7,
)
from tests.test_v7 import run_plan

LIMITS = dict(low=4, high=24, limits=dict(continuousMax=12, lightMin=0, highMax=100))


def sample(bars, peaks=None):
    return dict(
        action='sample', summary='听取主音', rhythm='听到的拍位', bars=bars, peaks=peaks or []
    )


class AuthorTiming(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.d = Path(self.temp.name)
        self.j = conductor.new_session('mock', 'auto', '自选', knowledge='local', style=0, arrangement_version=8)
        self.j.pop('singleVoice',None)  # legacy point-only sessions
        with patch('ndua.budget.calibrate', return_value=LIMITS), patch(
            'ndua.axes.calibrate', return_value=[]
        ):
            v7.set_plan(self.d, self.j, run_plan((4, 4)), dict(duration=16.1))
        self.segs = self.j['plan']['segments']

    def submit(self, *answers):
        for a in answers:
            sampling.commit(self.d, self.j, a)

    def freeze(self):
        self.submit(
            sample([[4, 0, 1, 2, 3]] * 4),
            sample([[4, 0, 1, 2, 3]] * 4),
            dict(action='lock', summary='确认'),
        )

    def test_gate_until_every_section_is_checked(self):
        self.assertEqual(self.j['stage'], 'sample')
        self.submit(sample([[4, 0, 2]] * 4))
        self.assertEqual(self.j['index'], 1)
        with self.assertRaises(ValueError):
            section_source.offer(self.d, self.j, 0)
        with self.assertRaises(ValueError):
            self.submit(dict(action='lock'))
        self.submit(sample([[4, 0]] * 4))
        self.assertEqual(self.j['stage'], 'sample_review')
        with self.assertRaises(ValueError):
            v7.stage_section(self.j, 0)
        self.submit(dict(action='resample', section=1, summary='提早卸力'))
        self.assertEqual(self.j['index'], 0)
        self.submit(sample([[4, 0]] * 4), dict(action='lock', summary='通过'))
        self.assertEqual(self.j['stage'], 'select')
        path = self.d / 'sessions' / self.j['id'] / 'sampling.json'
        self.assertTrue(conductor.read(path)['locked'])
        with self.assertRaises(ValueError):
            self.submit(sample([[4, 0, 1]] * 4))

    def test_grid_and_meter(self):
        seg = dict(self.segs[0], beats=3, barSeconds=1.5)
        a = sampling.decode(seg, sample([[12, 0, 1, 2], [20, 0, 1, 2, 3, 4], [4], [8, 5]]))
        self.assertEqual(a['counts'], [3, 5, 0, 1])
        self.assertAlmostEqual(a['points'][1], 1 / 6, 6)
        self.assertAlmostEqual(a['points'][-1], 5.75)
        with self.assertRaisesRegex(ValueError, '超出实际录音'):
            sampling.decode(dict(seg, audioEnd=4), sample([[4, 0]] * 4))
        for bad in [[4, 3], [4, 1, 1], [4, 2, 0], [3, 2], [4, -1], [4, False]]:
            with self.assertRaises(ValueError):
                sampling.decode(seg, sample([bad] * 4))

    def test_moved_and_missing_attacks_fail(self):
        self.freeze()
        events = [dict(k='tap', t=0.5 * i) for i in range(32)]
        self.assertFalse(sampling.check(self.j, events, self.segs, True)['failures'])
        events[20]['t'] += 0.125
        report = sampling.check(self.j, events, self.segs, True)
        self.assertEqual(report['sections'][1]['extra'], [10.125])
        self.assertEqual(report['sections'][1]['missing'], [10.0])
        self.assertEqual(len(report['failures']), 2)

    def test_tail_credit_without_duplicate_hit(self):
        self.freeze()
        events = [dict(k='tap', t=0.5 * i) for i in range(32) if i not in (1, 3, 16)]
        events.extend(
            [
                dict(k='hold', t=0, end=0.5),
                dict(k='slide', t=0, move=0.5, end=1.5),
                dict(k='touch_hold', t=7, end=8),
            ]
        )
        actual = sampling.check(self.j, events, self.segs, True)
        self.assertFalse(actual['failures'])
        self.assertEqual(actual['sections'][0]['tailPoints'], [0.5, 1.5])
        self.j['movements'][0]['releaseTimes'] = [8]
        self.assertFalse(
            sampling.check(self.j, [e for e in events if e['t'] >= 8], self.segs[1:])['failures']
        )
        events.pop()
        self.assertTrue(sampling.check(self.j, events, self.segs, True)['failures'])

    def test_no_release_credit_for_movement_start(self):
        self.freeze()
        a = sampling.check(self.j, [dict(k='slide', t=0, move=0.5, end=2)], self.segs[:1])
        self.assertIn(0.5, a['sections'][0]['missing'])
        self.assertNotIn(2, a['sections'][0]['missing'])

    def test_genuine_outlier_needs_reason_before_search(self):
        self.submit(sample([[8, 0, 2, 3, 4, 6]] + [[4, 0, 1, 2, 3]] * 3), sample([[4, 0]] * 4))
        self.assertEqual(len(self.j['sampling']['questions']), 1)
        with self.assertRaisesRegex(ValueError, 'Q1'):
            self.submit(dict(action='lock'))
        self.submit(dict(action='lock', keep={'Q1': '独立军鼓重音'}))
        self.assertTrue(self.j['sampling']['locked'])

    def test_peak_tail_cannot_decelerate(self):
        peaks = [dict(start=[1, 0], release=[5, 0])]
        self.submit(sample([[8, *range(8)]] * 3 + [[8, 0, 2, 4, 6]], peaks), sample([[4, 0]] * 4))
        self.assertTrue(self.j['sampling']['failures'])
        with self.assertRaisesRegex(ValueError, '降速'):
            self.submit(dict(action='lock'))
        self.submit(
            dict(action='resample', section=1, summary='复听断口'),
            sample([[8, *range(8)]] * 4, peaks),
            dict(action='lock'),
        )
        self.assertEqual(self.j['sampling']['sections'][0]['peaks'][0]['b'], 8)

    def test_shift_quota_to_previous_section_without_new_onsets(self):
        self.j['controls'].update(style=50)
        self.j['budget']['controls'] = self.j['controls']
        self.j['budget']['mixedMin'] = 1
        self.segs[1]['allocation']['mixed'] = 1
        self.submit(sample([[4, 0]] * 4), sample([[4, 0], [4], [4], [4]]))
        with self.assertRaisesRegex(ValueError, 'capacity'):
            self.submit(dict(action='lock'))
        self.submit(dict(action='lock', allocation=[[1, 0], [0, 0]]))
        self.assertEqual(self.segs[1]['allocation']['mixed'], 0)
        self.assertEqual(len(self.j['sampling']['sections'][1]['points']), 1)

    def test_reference_fit_uses_only_author_times(self):
        self.freeze()
        ref = dict(events=[dict(k='hold', beat=0, t=0, end=0.5, p='1')], bars=4, bpm=120)
        row = rehearsal.candidate(self.j, 0, ref)
        self.assertEqual((row['sourceGroups'], row['targetPoints'], row['tails']), (1, 16, 1))
        ref['events'] = [dict(k='tap', beat=i / 2, t=i / 4, p='1') for i in range(20)]
        with self.assertRaisesRegex(ValueError, '起音组'):
            v7.choose(self.d, self.j, dict(action='select', pick='x', summary='试选'), {'x': ref})

    def test_whole_group_retiming(self):
        def ev(b, p):
            return dict(k='tap', beat=b, p=str(p), t=b / 2)

        a = [ev(0, 1), ev(0, 2), ev(1, 3), ev(2, 4)]
        b = [ev(1, 1), ev(1, 2), ev(3, 3), ev(5, 4)]
        original = deepcopy(b)
        retimed, err = sampling.align(a, b)
        self.assertFalse(err)
        self.assertEqual([x['beat'] for x in retimed], [0, 0, 1, 2])
        self.assertEqual(b, original)
        b[1]['beat'] = 1.5
        self.assertTrue(sampling.align(a, b)[1])

    @unittest.skipUnless(chart.muri_available(), 'MiaCode')
    def test_native_tail_and_repair_lock(self):
        self.submit(sample([[4, 0, 1, 2, 3]] * 4), sample([[4, 0]] * 4), dict(action='lock'))
        body = '(120){4}1h[4:1],,2,3,\n1-4[4:1],8,,6,\n3,4,5,6,\n8,1,2,4,'
        events, _ = music_review.parse_excerpt(self.j, 0, body)
        result = sampling.check(self.j, events, [self.segs[0]])
        self.assertFalse(result['failures'])
        self.assertEqual(result['sections'][0]['tailPoints'], [0.5, 3])
        self.j['parts'][0] = body
        self.j['movements'][0]['draft'] = body
        v7.revisit(self.j, 0, '整段更换', {'reselect': True})
        self.assertEqual(self.j['sampling']['sections'][0]['points'], [x / 2 for x in range(16)])
