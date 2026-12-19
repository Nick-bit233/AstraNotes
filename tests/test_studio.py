import json
import base64
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path

import app
from ndua import studio, conductor, chart, agent, maiplay


class DeskTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.old = app.DATA
        app.DATA = Path(self.tmp.name)
        self.folder = app.DATA / 'demo'
        self.folder.mkdir()
        self.m = dict(duration=10, bpm=120, first=1, cuts=[])
        studio.write(self.folder / 'analysis.json', self.m)
        self.state = chart.clean(
            dict(simai='', difficulty='Master', title='Test', bpm=120, first=1), 10
        )
        app.write(self.folder, self.state, 1)
        self.c = app.app.test_client()

    def tearDown(self):
        app.DATA = self.old
        self.tmp.cleanup()

    def post(self, path, **kw):
        return self.c.post(
            '/api/desk/demo/' + path, json=dict(revision=1, **kw), headers={'X-NDUA': '1'}
        )

    @unittest.skipUnless(maiplay.available(), 'requires MaiPlay')
    def test_hands_offline_and_temporary_body(self):
        original = '(120){4}7/2,3,,4,\nE'
        app.write(self.folder, dict(self.state, simai=original), 1)
        event = self.post('turn', prompt='/hands 1 1.4').json
        self.assertIn('MaiPlay', event['reply'])
        compact = json.loads(event['trace'][0]['detail'])
        self.assertEqual(compact['end'], 1.4)
        self.assertNotIn('tracks', compact)
        temp = '&first=0\n&first_5=2\n&inote_5=(120){4}1,2,\nE'
        args = {'from': 1.9, 'to': 2.1, 'simai': temp, 'engine': 'maiplay'}
        report = self.post('hands', **args).json
        self.assertEqual(report['fullChart']['notes'], 2)
        self.assertEqual(report['rows'][0]['pad'], '1')
        self.assertEqual(report['rows'][0]['time'], 2)
        self.assertEqual(studio.read(self.folder / 'project.json')['state']['simai'], original)
        self.post('preferences', disabled=['hands'])
        self.assertEqual(self.post('hands', **args).status_code, 403)

    def test_read_only_and_stale(self):
        self.post('preferences', memory='left', disabled=['clip', 'frame'])
        res = self.post('turn', prompt='/clip 2 3', at=0)
        self.assertTrue(res.json['error'])
        self.assertEqual(self.post('render', kind='clip', at=0).status_code, 403)
        self.assertEqual(self.c.get('/api/desk/demo').json['memory'], 'left')
        self.assertEqual(self.c.get('/api/render/demo/' + '0' * 32 + '/source.mp4').status_code, 404)
        self.assertEqual(self.c.get('/api/project/demo').json['revision'], 1)
        self.assertEqual(
            self.c.post(
                '/api/desk/demo/turn', json={'revision': 5}, headers={'X-NDUA': '1'}
            ).status_code,
            409,
        )

    def test_direct_vision(self):
        r = self.c.post(
            '/api/profile',
            json={'base': 'http://127.0.0.1:10087/v1', 'model': 'test', 'key': 'sensitive'},
            headers={'X-NDUA': '1'},
        )
        profile = r.json
        self.assertNotIn('key', profile)
        path = self.folder / 'renders' / 'take'
        path.mkdir(parents=True)
        (path / 'a.png').write_bytes(b'placeholder')
        with patch.object(
            studio.miacode,
            'preview',
            return_value=dict(kind='frame', start=3, fps=30, frames=1, take='take', file='a.png'),
        ), patch.object(
            agent, 'complete', side_effect=[{'tool': 'frame', 'comment': 'inspect'}, {'comment': 'OK'}]
        ) as llm:
            r = self.post('turn', engine='llm', profile=profile['id'], prompt='inspect', vision=True)
            self.assertEqual(r.json['reply'], 'OK')
            self.assertTrue(llm.call_args.args[3][0].startswith('data:image/png;base64,'))
        text = (self.folder / 'studio.json').read_text(encoding='utf8')
        self.assertNotIn('base64', text)
        self.assertNotIn('sensitive', text)

    def test_native_manual_edit_invalidates_confirmation(self):
        original = '(120){4}1,2,3,4,'
        state = dict(self.state, simai=original, level='12')
        app.write(self.folder, state, 1)
        job = conductor.new_session('test', 'review', 'task')
        job.update(
            plan=dict(bpm=120, first=1, level='12', segments=[dict(start=1, end=3)]),
            parts=[original],
            revision=1,
            status='review',
            checkpoint='review',
            accepted=[1],
        )
        studio.write(self.folder / 'goal.json', job)
        self.assertEqual(
            self.c.post(
                '/api/project/demo/save', json=dict(state=state, revision=1), headers={'X-NDUA': '1'}
            ).status_code,
            409,
        )
        changed = '(120){4}7,2,3,4,'
        r = self.post('manual', section=1, text=changed, engine='llm')
        self.assertEqual(r.status_code, 200, r.json)
        g = studio.read(self.folder / 'goal.json')
        self.assertEqual(g['stage'], 'inspect')
        self.assertFalse(g['accepted'])
        self.assertEqual(studio.read(self.folder / 'project.json')['state']['simai'], changed)
        self.assertEqual(self.c.get('/api/desk/demo/version/2').json['state']['simai'], changed)

    def test_chat_prefers_current_style_during_draft_and_can_keep_a_separate_copy(self):
        job = conductor.new_session('test', 'auto', 'UNRELATED_TASK')
        job.update(stage='design', status='running', directions={'1': {'idea': 'UNRELATED_PLAN'}})
        studio.write(self.folder / 'goal.json', job)
        self.post('preferences', memory='相反的旧偏好', disabled=[])
        prompt = '仅第 2 小节改成指定谱师的风格，保留其他部分'
        result = dict(tool='rewrite', text='(120){4}1,2,7,8,5,8,6,7,\nE', comment='选段改稿')
        with patch.object(studio, 'config_for', return_value=('api','test',None,True)), \
                patch.object(agent, 'complete', return_value=result) as llm, \
                patch.object(chart, 'muri', return_value=dict(syntax=[], static=0, dynamic=0)), \
                patch.object(conductor, 'advance', side_effect=AssertionError('automatic path')):
            for action in ('auto','rewrite'):
                e = self.post('turn', action=action, engine='llm', prompt=prompt, start=2, end=2).json
                self.assertIn('proposal', e, e)
                role, ctx = llm.call_args.args[:2]
                self.assertIn('本轮 prompt', role)
                self.assertIn('谱师风格', role)
                self.assertEqual(ctx['selectedBars'], [2, 2])
                self.assertEqual(ctx['prompt'], prompt)
                self.assertNotIn('UNRELATED', json.dumps(ctx))
                self.assertFalse({'task','plan','arrangement','vocabulary','configurationAudit'} & ctx.keys())
        self.assertEqual(studio.read(self.folder/'goal.json'), job)
        self.assertEqual(self.post('decision', candidate=e['proposal'], apply=True).status_code, 409)
        app.write(self.folder, dict(self.state, simai='(120){4}3,4,'), 2)
        saved = self.post('decision', candidate=e['proposal'], saveAs=True).json
        copy = self.folder.parent / saved['id']
        self.assertEqual(studio.read(copy / 'project.json')['state']['simai'], result['text'])
        self.assertFalse((copy / 'goal.json').exists())
        self.assertEqual(studio.read(self.folder / 'project.json')['revision'], 2)
        self.assertEqual(studio.read(self.folder / 'goal.json'), job)

    def test_invalid_profile(self):
        self.assertEqual(
            self.c.post(
                '/api/profile',
                json=dict(base='http://host.invalid', model='test', key='fake'),
                headers={'X-NDUA': '1'},
            ).status_code,
            400,
        )
        with self.assertRaises(ValueError):
            studio.config_for({'profile': 'expired'})
