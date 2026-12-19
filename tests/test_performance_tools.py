"""All notation here is synthetic. No external models, old projects or network."""

from pathlib import Path
import json
import tempfile
import unittest
from unittest.mock import patch
from ndua import chart, conductor as c, extras, hands, stems, studio
from tests import test_conductor as fix


@unittest.skipUnless(chart.muri_available(), 'requires MiaCode MuriDump')
class Native(unittest.TestCase):
    def test_editor_matches_visible_entries(self):
        raw = '(150){4}1,1/3/6,2/2,4h[2:2],4,,,7,\nE'
        full = chart.native_analysis(raw, 1.25)
        check = chart.muri(dict(simai=raw, first=1.25), 6)
        visible = full['visible_panel_entries']
        self.assertEqual(check['static'] + check['dynamic'], len(visible))
        self.assertIn('MultiTouch', check['log'])
        self.assertIn('Overlap', check['log'])
        self.assertIn('1.6500', check['log'])
        self.assertIn('MiaCode', check['backend'])
        self.assertFalse(chart.native_analysis('(120){4}4[1:1],,,2,\nE', 0)['ok'])

    def test_left_right_and_offset(self):
        raw = '(120){4}7/2,2,7,,\nE'
        a = hands.simulate(raw, 1, 1, 4, '7', '2')
        b = hands.simulate(raw, 1, 1, 4, '2', '7')
        self.assertEqual(a['rows'][0]['hand'], 'L')
        self.assertEqual(b['rows'][0]['hand'], 'R')
        self.assertEqual(a['rows'][0]['start'], 1)
        self.assertFalse(a['flags'])
        self.assertEqual(hands.simulate(raw, 1, 0, 0.5)['rows'], [])
        self.assertEqual(hands.compact(a, 2, 1)['page'][0][0], 1.5)
        with self.assertRaises(ValueError):
            hands.simulate(raw, 0, 0, 1, '9', '2')
        with self.assertRaises(ValueError):
            hands.simulate(raw, 0, 2, 1)

    def test_hold_carried_across_edges(self):
        s = hands.simulate('(120){4}7h[1:1]/2h[1:1],3,,,4,,\nE', 0, 0.25, 1, engine='estimate')
        self.assertEqual(s['occupiedSeconds'], dict(L=0.75, R=0.75))
        self.assertTrue(s['rows'][0]['carried'] and s['rows'][0]['continues'])
        self.assertEqual(s['flags']['busy'], 1)
        self.assertEqual(s['rows'][2]['hand'], '?')

    def test_bezier_slide_wifi_and_cohead(self):
        raw = '(120){4}1-3-6[2:1],,,,3w7[4:2],,,,1-4[4:1]*-6[4:1],,,,\nE'
        full = hands.simulate(raw, 0, 0, 8, engine='estimate')
        types = [r['kind'] for r in full['rows']]
        self.assertEqual(types.count('star'), 3)
        self.assertEqual(types.count('wifi'), 2)
        self.assertEqual(types.count('slide'), 3)
        partial = hands.simulate(raw, 0, 0.65, 1.02, engine='estimate')
        self.assertTrue(partial['rows'][0]['carried'])
        self.assertAlmostEqual(partial['rows'][0]['route'][0][0], 0.65)
        self.assertEqual(partial['rows'][0]['route'][-1][0], 1.02)
        self.assertNotEqual(partial['rows'][0]['route'][0][1:], list(hands.xy(1)))

    def test_whole_song_is_paged(self):
        report = hands.simulate('(120){4}' + '7,2,8,1,' * 180 + '\nE', 1, 0, 361, engine='estimate')
        self.assertEqual(report['count'], 720)
        self.assertEqual(len(hands.compact(report)['page']), 16)
        self.assertEqual(len(hands.compact(report, 712)['page']), 8)

    def test_terminal_tool_failure_does_not_edit(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            j = c.new_session('mock', 'auto', 'study', connection='api')
            j.update(stage='review', parts=[fix.FIRST], revision=1, plan=fix.PLAN)
            c.write(folder / 'analysis.json', {'duration': 5.1})
            call = dict(action='hands', left='7', right='9', start=2, end=3)
            self.assertTrue(extras.serve(folder, j, call, c.score(j)))
            self.assertIn('error', j['pendingTool']['result'])
            self.assertEqual(j['parts'], [fix.FIRST])


class SeparateReview(unittest.TestCase):
    def setUp(self):
        self.fixture = fix.AgentLoop()
        self.fixture.setUp()
        self.addCleanup(self.fixture.tearDown)
        self.addCleanup(self.fixture.doCleanups)
        self.f = self.fixture.folder

    @unittest.skipUnless(chart.muri_available(), 'requires MiaCode')
    def test_no_plan_leak_no_write_critique_and_revisit(self):
        q = self.fixture
        q.job.update(reviewer=True, revision=1)
        report = dict(
            action='critique',
            summary='独立意见',
            findings=[dict(second=1.2, observation='回看起点')],
        )
        q.answers = [
            fix.READ,
            fix.PLAN,
            fix.edit(fix.FIRST),
            fix.ACCEPT,
            fix.edit(fix.SECOND),
            fix.ACCEPT,
            dict(action='hands', start=1, end=5, summary='查占用'),
            dict(action='write', text='must-never-be-published'),
            report,
            dict(action='revisit', section=1, summary='作者返修'),
            fix.edit(fix.FIRST.replace('3/8', '4/8')),
            fix.ACCEPT,
            report,
            fix.FINISH,
        ]

        def mix(folder, j):
            return (
                (['render'], 'original', dict(clipStart=0, duration=5.1))
                if j.get('preview')
                else ([], None, {})
            )

        with patch.object(c, 'attachments', side_effect=mix), patch.object(
            c.perception, 'wav', return_value='music'
        ):
            job = q.drive()
        self.assertEqual(job['status'], 'complete', job.get('error'))
        self.assertEqual(len(job['versions']), 3)
        self.assertEqual(job['peerReport']['revision'], job['revision'])
        self.assertEqual(sum(x['tool'] == 'critique' for x in job['history']), 2)
        self.assertNotIn('must-never', c.score(job))
        peer = q.calls[6][0]
        for field in ('plan', 'understanding', 'revisionHistory', 'earlierPublicDecisions'):
            self.assertNotIn(field, peer)
        self.assertIn('page', q.calls[7][0]['toolResult'])
        self.assertNotIn('toolResult', q.calls[8][0])
        self.assertNotIn('toolResult', q.calls[9][0])
        self.assertIn('independentReview', q.calls[9][0])
        self.assertIn('independentReview', q.calls[-1][0])

    def test_stem_return_one_turn(self):
        q = self.fixture
        j = q.job
        j.update(stage='understand', stems=True, revision=1)
        c.write(self.f / 'analysis.json', {'duration': 5.1, 'bpm': 120})
        q.answers = [
            dict(action='stem', stem='vocals', start=1, end=3, summary='voice'),
            fix.READ,
            fix.PLAN,
        ]
        with patch.object(stems, 'ensure'), patch.object(
            stems, 'profile', return_value={'short': 1}
        ), patch.object(
            stems,
            'excerpt',
            return_value=({'window': [1, 3], 'stem': 'vocals'}, ['spectrogram'], 'voice'),
        ):
            c.observe(self.f, j, q.config)
            c.observe(self.f, j, q.config)
            c.plan(self.f, j, q.config)
        self.assertEqual(q.calls[1][2], 'voice')
        self.assertIn('toolResult', q.calls[1][0])
        self.assertNotIn('toolResult', q.calls[2][0])
        self.assertNotIn('voice', q.calls[2][1])
        self.assertEqual(j['parts'], ['', ''])


if __name__ == '__main__':
    unittest.main()
