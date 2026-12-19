"""Offline tests for the arrangement stage, score evidence and independent reading."""

from copy import deepcopy
import unittest
from unittest.mock import patch

from ndua import chart, conductor as c, extras, phrasing
from tests import test_conductor as fixture


def marker(second, lane, kind='tap', end=-1, **kwargs):
    return dict(second=second, lane=lane, type=kind, end_second=end, **kwargs)


def arrangement():
    plan = deepcopy(fixture.PLAN)
    for part in plan['segments']:
        part.update(motion='同侧起手，空手接尾', rhythm='主唱，省掉底鼓')
    plan.update(pair=dict(a=1, b=2, keep='保留动机', develop='第二次交换声部'))
    return plan


class PhraseTests(unittest.TestCase):
    def test_default_is_the_paired_phrase_workflow(self):
        from ndua import arrangement as options, direction
        job = c.new_session('test', 'auto', 'x')
        self.assertEqual(job['arrangementVersion'], 1)
        self.assertEqual(job['phrasingVersion'], 1)
        self.assertFalse(options.enabled(job))
        self.assertFalse(direction.active(job))
        loop = fixture.AgentLoop()
        loop.setUp()
        self.addCleanup(loop.doCleanups)
        self.addCleanup(loop.tearDown)
        c.write(loop.folder / 'analysis.json', dict(duration=34,bpm=120))
        arc = [dict(start=1,end=33,cue='歌声',feeling='舒展',body='抬腕',omit='杂音')]
        proposal = arrangement()
        loop.answers = [dict(fixture.READ,arc=arc), proposal]
        with patch.object(c.perception,'listen',return_value=({'duration':34},[],None)):
            c.advance(loop.folder,job,('codex://local','test',None,True))
            c.advance(loop.folder,job,('codex://local','test',None,True))
        self.assertEqual(job['stage'],'rehearse')
        self.assertNotIn('sectionCount',loop.calls[1][0])
        self.assertNotIn('vocabulary',loop.calls[1][0])
        self.assertIn(c.phrasing.PLAN,loop.calls[1][0]['instruction'])

    def test_marker_windows_boundaries_and_carry(self):
        markers = [
            marker(0.5, 8, 'hold', 1.5),
            marker(1, 3), marker(1.5, 6),
            marker(2, 1, 'slide', 3, end_lane=5, has_head_star=True),
            marker(2, 1, 'slide', 3, end_lane=3, has_head_star=False),
            marker(2, 2), marker(2.5, 8), marker(3, 2), marker(3, 7),
            marker(4, 0, 'touch'),
        ]
        before = deepcopy(markers)
        first = phrasing.describe(markers, 1, 3, 120)
        self.assertEqual(first['bars'], [4])
        self.assertEqual(first['sameSidePairs'], [1, 1])
        self.assertEqual(first['oppositeEnds'], [1, 2])
        self.assertEqual(first['soloTaps'], 1)
        other = phrasing.describe(markers, 3, 5.5, 120)
        self.assertEqual(other['bars'], [2, 0])
        self.assertEqual(other['sameSidePairs'], [0, 1])
        self.assertEqual(other['touches'], 1)
        self.assertEqual(markers, before)

    def test_invalid_pair_and_arc(self):
        plan = arrangement()
        phrasing.validate_plan(plan)
        plan['pair']['b'] = 1
        with self.assertRaises(ValueError):
            phrasing.validate_plan(plan)
        with self.assertRaises(ValueError):
            phrasing.validate_arc([dict(start=0, end=50)], 10)
        with self.assertRaises(ValueError):
            phrasing.compare('unused', 0, 120, 80, dict(start=1, end=70))

    def test_actual_hand_assignment_not_path_endpoints(self):
        row = dict(hand='L', kind='tap', pad='2', start=1)
        report = dict(rows=[row, dict(row, hand='R'), dict(row, carried=True),
                            dict(row, kind='slide'), dict(row, hand='?')])
        summary = phrasing.hand_roles(report)
        self.assertEqual(summary['assignedOuterStarts'], 2)
        self.assertEqual(summary['oppositeHalf'], 1)

    def test_stale_measurement_not_served(self):
        j = c.new_session('mock', 'auto', 'x')
        j.update(plan=arrangement(), analysis=fixture.READ, revision=3, parts=['', ''],
                 phraseEvidence={'stale': True}, phraseRevision=2)
        self.assertNotIn('phraseEvidence', c.author_context(j))

    def test_alternating_tools_keep_only_same_version_author_observations(self):
        j = c.new_session('mock', 'auto', 'x')
        j.update(stage='review', revision=3)
        for turn, (tool, rev) in enumerate([('hands', 2), ('stem', 3), ('hands', 3)], 1):
            j['history'].append(dict(stage='review', tool=tool, revision=rev, turn=turn,
                                     request=dict(action=tool), observed=dict(count=turn),
                                     summary='查看本段'))
        j['pendingTool'] = {'for': 'review', 'action': 'hands', 'revision': 3, 'result': {}}
        obs = extras.prepare(None, j, '', {}, [], None)[2]['recentInspections']
        self.assertEqual([row['turn'] for row in obs], [2, 3])
        j.pop('pendingTool')
        j.update(window=[1.0, 4.0], actions=[{}] * 4)
        c.log(j, '核对原曲', tool='listen')
        j.pop('window')
        payload = extras.prepare(None, j, '', {}, [], None)[2]
        self.assertEqual(payload['recentInspections'][-1]['observed']['window'], [1, 4])
        self.assertNotIn('toolResult', payload)
        for record in j['history']:
            record['stage'] = 'critique'
        j.update(stage='critique')
        self.assertEqual(extras.recent_inspections(j), [])
        j.update(stage='review', revision=4)
        self.assertEqual(extras.recent_inspections(j), [])

    def test_author_only_rehearsal_stays_out_of_score_and_peer(self):
        loop = fixture.AgentLoop()
        loop.setUp()
        self.addCleanup(loop.doCleanups)
        self.addCleanup(loop.tearDown)
        loop.job.update(reviewer=True, revision=1)
        plan = arrangement()
        study = dict(action='rehearse', summary='作者内部短句',
                     a=dict(start=1, text='(120){4}8/7,6,,,', exit='收'),
                     b=dict(start=3, text='(120){4}3,4/5,,,', exit='放'))
        peer = dict(action='critique', summary='检查', findings=[])
        loop.answers = [
            fixture.READ, plan, dict(study, a=dict(study['a'], start=4)), study,
            fixture.edit(fixture.FIRST), fixture.ACCEPT,
            fixture.edit(fixture.SECOND), fixture.ACCEPT, peer,
            dict(peer, formReview='1秒短促，3秒松开'),
            fixture.FINISH, dict(fixture.FINISH, formReview='保留开头，收尾松开'),
        ]

        def checked(state, duration, *, markers=None):
            if markers is not None:
                markers.extend([marker(1, 2), marker(1, 3), marker(3, 8)])
            return dict(static=0, dynamic=0, syntax=[], log='ok')

        raw = dict(ok=True, parse=dict(errors=[]), markers=[], visible_panel_entries=[])
        with patch.object(c, 'attachments', return_value=([], None, dict(clipStart=0))), \
                patch.object(c.perception, 'wav', return_value='audio'), \
                patch.object(chart, 'native_analysis', return_value=raw), \
                patch.object(chart, 'muri', side_effect=checked):
            j = loop.drive()
        self.assertEqual(j['status'], 'complete', j.get('error'))
        self.assertEqual(len(j['versions']), 2)
        self.assertEqual(j['parts'], [fixture.FIRST, fixture.SECOND])
        self.assertEqual(loop.calls[4][0]['scoreSoFar'], '')
        self.assertIn('pairedStudies', loop.calls[4][0])
        self.assertEqual(loop.calls[6][0]['relatedPassages'][0]['actual'], fixture.FIRST)
        peer_input = loop.calls[8][0]
        for key in ('pairedStudies', 'plan', 'analysis', 'library', 'relatedPassages'):
            self.assertNotIn(key, peer_input)
        self.assertEqual(len(peer_input['phraseEvidence']['windows']), 1)
        self.assertEqual(len(j['phraseEvidence']['windows']), 2)
        self.assertIn('formReview', loop.calls[9][0]['protocol'])
        self.assertIn('formReview', loop.calls[-1][0]['diagnostic'])
        self.assertIn('formReview', loop.calls[-1][0]['independentReview'])

    def test_tool_protocol_is_revision_bound(self):
        loop = fixture.AgentLoop()
        loop.setUp()
        self.addCleanup(loop.doCleanups)
        self.addCleanup(loop.tearDown)
        j = loop.job
        j.update(revision=2, stage='review', plan=arrangement())
        ans = dict(action='phrasing', start=1, end=3, compareStart=3, compareEnd=5)
        raw = dict(ok=True, parse=dict(errors=[]), markers=[marker(1, 5), marker(4, 8)])
        with patch.object(chart, 'native_analysis', return_value=raw):
            self.assertTrue(extras.serve(loop.folder, j, ans, fixture.FIRST))
        def payload():
            return extras.prepare(loop.folder, j, '', {}, [], None)[2]
        self.assertEqual(len(payload()['toolResult']['windows']), 2)
        j['revision'] += 1
        self.assertNotIn('toolResult', payload())

    def test_peer_remembers_completed_checks_beyond_last_six(self):
        loop = fixture.AgentLoop()
        loop.setUp()
        self.addCleanup(loop.doCleanups)
        self.addCleanup(loop.tearDown)
        job = loop.job
        notes = [
            dict(request=dict(action='hands'), observed=dict(count=3)),
            dict(request=dict(action='stem', source='drums'), observed=dict(source='drums')),
            dict(request=dict(action='stem', source='other'), observed=dict(error='unavailable')),
        ] + [dict(request=dict(action='listen', start=1, end=3), observed=dict(source='original'))] * 7
        job.update(stage='critique', revision=2, plan=arrangement(), parts=[fixture.FIRST],
                   peerNotes=notes, check=dict(muri={}), audio=False)
        loop.answers = [dict(action='critique', summary='已复核')]
        with patch.object(c, 'attachments', return_value=([], None, dict(clipStart=0))):
            c.critique(loop.folder, job, loop.config)
        ctx = loop.calls[-1][0]
        self.assertEqual(ctx['completedInspections'],
                         dict(hands=True, stems=['drums'], originalWindows=[[1, 3]]))
        self.assertNotIn('plan', ctx)
        self.assertNotIn('studies', ctx)
