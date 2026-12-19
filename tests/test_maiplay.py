"""Offline checks of the MaiPlay bridge, window projection and tool contract."""

import json
from pathlib import Path
import subprocess
import unittest
from unittest.mock import patch

from ndua import hands, maiplay


class Routing(unittest.TestCase):
    def test_default_and_fixed_start(self):
        with patch.object(maiplay, 'available', return_value=True), patch.object(
            maiplay, 'simulate', return_value={'engine': 'maiplay'}
        ) as run:
            self.assertEqual(hands.simulate('1', 0, 1, 2)['engine'], 'maiplay')
            with self.assertRaisesRegex(ValueError, '起手'):
                hands.simulate('1', 0, 1, 2, '2', '7', engine='maiplay')
            run.assert_called_once()
        with patch.object(maiplay, 'available', return_value=False), patch.object(
            hands.chart, 'native_analysis', return_value={'ok': True, 'markers': []}
        ):
            auto = hands.simulate('1', 0, 1, 2)
            self.assertEqual(auto['engine'], 'estimate')
            self.assertIn('未安装', auto['backend'])
            with self.assertRaisesRegex(ValueError, '缺少 MaiPlay'):
                hands.simulate('1', 0, 1, 2, engine='maiplay')

    def test_failure_never_silently_switches_engine(self):
        with patch.object(maiplay, 'available', return_value=True), patch.object(
            maiplay, 'BRIDGE', Path(__file__)
        ), patch.object(maiplay, '_last', None), patch.object(
            maiplay.subprocess, 'run', side_effect=subprocess.TimeoutExpired('dotnet', 120)
        ) as run, patch.object(hands.chart, 'native_analysis') as other:
            for _ in range(2):
                with self.assertRaisesRegex(ValueError, '120'):
                    hands.simulate('(120){4}1,', 0, 0, 1)
            self.assertEqual(run.call_count, 2)
            with self.assertRaises(ValueError):
                hands.simulate('&inote_5=1,', 0, 0, 1)
            other.assert_not_called()

    def test_contact_clipping(self):
        frames = [[0, 0, 0, 0], [1, 2, 0, 1], [2, 2, 2, 0]]
        self.assertEqual(maiplay._slice(frames, .5, 1.5),
                         [[.5, 1, 0, 0], [1, 2, 0, 1], [1.5, 2, 1, 1]])
        self.assertEqual(maiplay._slice(frames, 1, 2), frames[1:])

    def test_motion_alerts_can_occur_between_strokes(self):
        plan = dict(version='fixture', tracks={}, buttonRadius=1, fullChart={}, notes=[],
                    speedViolations=[dict(hand='R', startTime=.8, endTime=1.25)],
                    collisions=[dict(startTime=2, endTime=2.3)])
        with patch.object(maiplay, '_plan', return_value=plan):
            report = maiplay.simulate('1', 0, 1, 2, hands.xy)
        self.assertEqual(report['rows'], [])
        self.assertEqual(report['flags'], {'overspeed': 1})
        self.assertEqual(hands.compact(report)['firstMotionAlerts'][0]['at'], 1)


@unittest.skipUnless(maiplay.available(), 'build the MaiPlay bridge to run integration tests')
class MaiPlay(unittest.TestCase):
    def test_unassigned_hit_between_holds_and_cache(self):
        raw = '(120){4}7h[1:1]/2h[1:1],\n3,,,4,,\nE'
        with patch.object(maiplay, '_last', None), patch.object(
            maiplay, '_run', wraps=maiplay._run
        ) as run:
            part = hands.simulate(raw, 1, 1.25, 2)
            before = hands.simulate(raw, 1, 1.25, 1.5)
            self.assertEqual(run.call_count, 1)
            self.assertEqual(part['occupiedSeconds'], dict(L=.75, R=.75))
            self.assertEqual(part['flags'], {'gap': 1, 'miss': 1})
            self.assertFalse(part['fullChart']['isSolved'])
            self.assertEqual(before['flags'], {})
            self.assertEqual(before['fullChart'], part['fullChart'])
            row = part['rows'][-1]
            self.assertEqual((row['hand'], row['line'], row['col'], row['start']), ('?', 2, 1, 1.5))
            self.assertEqual(row['grade'], 'Miss')
            self.assertTrue(part['rows'][0]['carried'] and part['rows'][0]['continues'])
            other = hands.simulate(raw, 3, 1.25, 2)
            self.assertEqual(other['rows'], [])
            self.assertEqual(run.call_count, 2)

    def test_cluster_is_covered_without_extra_hand_or_time(self):
        report = hands.simulate('(120){4}A1/B1/E1,,,,\nE', 1, 0, 4)
        self.assertEqual(report['windowGrades'], {'Critical Perfect': 3})
        self.assertFalse(report['flags'])
        self.assertEqual(sum(bool(r['coveredBy']) for r in report['rows']), 2)
        self.assertAlmostEqual(sum(report['occupiedSeconds'].values()), .025, places=4)
        self.assertTrue(report['fullChart']['isSolved'])

    def test_wifi_cohead_clipped_slide_and_compact_page(self):
        raw = '(120){4}1-3-6[2:1],,,,3w7[4:2],,,,\n1-4[4:1]*-6[4:1],,,,\nE'
        report = hands.simulate(raw, 0, 0, 8)
        self.assertEqual(report['windowGrades'], {'Critical Perfect': 7})
        self.assertEqual(report['count'], 8)
        wifi = [r for r in report['rows'] if r['kind'] == 'wifi']
        self.assertEqual({r['hand'] for r in wifi}, {'L', 'R'})
        self.assertEqual(len({r['id'] for r in wifi}), 1)
        self.assertEqual([r['kind'] for r in report['rows'] if r['line'] == 2],
                         ['star', 'slide', 'slide'])
        self.assertEqual({r['pad'] for r in report['rows'][-2:]}, {'1-4', '1-6'})
        part = hands.simulate(raw, 0, .65, 1.02)
        self.assertTrue(part['rows'][0]['carried'])
        self.assertEqual(part['rows'][0]['route'][0][0], .65)
        self.assertEqual(part['rows'][0]['route'][-1][0], 1.02)
        page = hands.compact(report, 6, 3)
        self.assertEqual(len(page['page']), 2)
        self.assertNotIn('tracks', page)
        self.assertNotIn('route', json.dumps(page))
        self.assertIn('grade', page['fields'])

    def test_bad_notation_has_source_location(self):
        with self.assertRaisesRegex(ValueError, '第 2 行'):
            hands.simulate('(120){4}1,\n6[4:1],,\nE', 0, 0, 5)
