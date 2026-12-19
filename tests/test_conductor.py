"""No network. Simulated responses are fixtures, the producer is always the model."""

import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from ndua import conductor as c, chart

READ = dict(action='understand', summary='听到两句', observations='有清晰的两处重音', bpm=120, first=1)
PLAN = dict(
    action='plan',
    summary='两句',
    level='12+',
    bpm=120,
    first=1,
    segments=[
        dict(name='甲', fromBar=1, toBar=1, intent='主题'),
        dict(name='乙', start=3, end=5, intent='应答'),
    ],
)
FIRST = '(120){8}1h[4:1]/7,8,,4,2,,3/8,,'
SECOND = '{4}2^4[4:1],7,,6b,\nE'
FIXED = '{4}2^4[4:1],8,,6b,\nE'
ACCEPT = dict(action='accept', summary='满足要求', satisfied=True)
FINISH = dict(action='finish', summary='确认完整', satisfied=True, level='12+')


def edit(text):
    return dict(action='write', text=text, summary='直接写入', inspect=[1.3])


class AgentLoop(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.folder = Path(self.tmp.name)
        self.config = ('https://example.invalid/v1', 'mock', None, True)
        c.write(self.folder / 'analysis.json', dict(duration=5.1))
        c.write(
            self.folder / 'project.json',
            dict(
                state=dict(title='private', bpm=120, first=1, simai='', difficulty='Master'), revision=1
            ),
        )
        self.job = c.new_session('mock', 'auto', '匿名制谱', connection='api')
        self.answers = []
        self.calls = []

        def response(role, payload, config, images, **kwargs):
            self.calls.append((payload, images, kwargs.get('audio')))
            return self.answers.pop(0)

        for m in (
            patch.object(c.agent, 'complete', side_effect=response),
            patch.object(c.perception, 'listen', return_value=({'duration': 5.1}, ['bga'], 'music')),
            patch.object(
                c,
                'attachments',
                side_effect=lambda folder, j: (
                    (['render'], 'mix', {'frames': 2}) if j.get('preview') else ([], None, {})
                ),
            ),
            patch.object(chart, 'muri', return_value=dict(static=0, dynamic=0, syntax=[], log='ok')),
            patch.object(
                c.miacode,
                'preview',
                return_value={
                    'start': 0,
                    'frame': 0,
                    'frames': 153,
                    'duration': 5.1,
                    'take': 't',
                    'file': 'm',
                },
            ),
            patch.object(c.miacode, 'extract', return_value=(Path('x'), False)),
        ):
            m.start()
            self.addCleanup(m.stop)

    def tearDown(self):
        self.tmp.cleanup()

    def drive(self):
        c.write(self.folder / 'goal.json', self.job)
        self.job = c.drive(self.folder, self.config, step_limit=36)
        return self.job

    def test_auto_revise_loop(self):
        self.answers = [
            READ,
            PLAN,
            edit(FIRST),
            ACCEPT,
            edit(SECOND),
            dict(action='patch', changes=[{'old': ',7,,', 'new': ',8,,'}], summary='模型修改'),
            ACCEPT,
            dict(action='revisit', section=1, summary='重新检查开头'),
            edit(FIRST.replace('3/8', '4/8')),
            ACCEPT,
            FINISH,
        ]
        j = self.drive()
        self.assertEqual(j['status'], 'complete', j.get('error'))
        self.assertEqual(j['parts'], [FIRST.replace('3/8', '4/8'), FIXED])
        state = c.read(self.folder / 'project.json')['state']
        self.assertEqual(state['simai'], FIRST.replace('3/8', '4/8') + '\n' + FIXED)
        self.assertTrue(chart.maidata(state, 5.1).endswith(state['simai']))
        self.assertEqual(len(j['versions']), 4)
        self.assertEqual(self.calls[0][1:], (['bga'], 'music'))
        self.assertEqual(self.calls[-1][1:], (['render'], 'mix'))
        self.assertNotIn('private', json.dumps(self.calls))
        self.assertEqual(j['actions'][-1]['action'], 'finish')
        self.assertFalse(self.answers)

    def test_stage_review(self):
        self.job['mode'] = 'review'
        self.answers = [
            READ,
            PLAN,
            dict(PLAN, summary='新计划'),
            edit(FIRST),
            ACCEPT,
            edit(SECOND),
            ACCEPT,
            FINISH,
        ]
        self.assertEqual(self.drive()['checkpoint'], 'understand')
        c.checkpoint(self.job, True)
        self.assertEqual(self.drive()['checkpoint'], 'plan')
        self.assertFalse(any(self.job['parts']))
        c.checkpoint(self.job, False, '重做规划')
        self.assertEqual(self.drive()['plan']['summary'], '新计划')
        self.assertEqual(self.calls[2][0]['feedback'][-1]['note'], '重做规划')
        for key in ['review', 'review', 'final']:
            c.checkpoint(self.job, True)
            self.assertEqual(self.drive()['checkpoint'], key, self.job.get('error'))
        self.assertEqual(self.job['status'], 'review')
        c.checkpoint(self.job, True)
        self.assertEqual(self.job['status'], 'complete')

    def test_no_auto_fill(self):
        self.answers = [
            READ,
            PLAN,
            edit('(120){4}2,,,'),
            edit(FIRST),
            ACCEPT,
            edit(SECOND),
            ACCEPT,
            FINISH,
        ]
        j = self.drive()
        self.assertEqual(j['status'], 'complete')
        self.assertTrue(self.calls[3][0]['checks']['errors'])
        self.assertEqual(self.calls[3][0]['currentText'], '(120){4}2,,,')
        self.assertEqual(self.calls[3][1], [])
        self.assertEqual(j['parts'][0], FIRST)

    def test_no_satisfaction_no_success(self):
        self.answers = [READ, PLAN, edit(FIRST)] + [dict(ACCEPT, satisfied=False)] * 3
        j = self.drive()
        self.assertEqual(j['status'], 'paused')
        self.assertNotIn('final', j)
        self.assertEqual(c.read(self.folder / 'project.json')['state']['simai'], FIRST)

    def test_interrupted(self):
        with c.lease(self.folder):
            self.assertTrue(c.occupied(self.folder))
        self.assertFalse(c.occupied(self.folder))
        (self.folder / 'pause.request').touch()
        self.assertEqual(self.drive()['status'], 'paused')
        self.assertEqual(self.calls, [])
