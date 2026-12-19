"""Exercise only the native score path, transport and passive checks."""

import tempfile
from pathlib import Path
import unittest
import zipfile
from unittest.mock import patch

import app
from ndua import chart, studio, agent, conductor


class Studio(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.data = Path(self.tmp.name) / 'data'
        self.p = self.data / 'demo'
        self.p.mkdir(parents=True)
        self.old = app.DATA, app.EXPORT
        app.DATA, app.EXPORT = self.data, self.data.parent / 'exports'
        app.EXPORT.mkdir()
        self.m = {'duration': 12, 'bpm': 120, 'first': 1, 'cuts': []}
        studio.write(self.p / 'analysis.json', self.m)
        self.text = '(120){8}1h[4:1]/7,8,,4,2,,3/8,,\n(145){12}3^6[4:1],,,,,,C,,,\nE'
        self.state = chart.clean(
            dict(title='song', first=1, bpm=120, difficulty='Master', simai=self.text, level='13'), 12
        )
        app.write(self.p, self.state, 1)
        self.client = app.app.test_client()

    def tearDown(self):
        app.DATA, app.EXPORT = self.old
        self.tmp.cleanup()

    def post(self, url, **fields):
        return self.client.post('/api/' + url, json=fields, headers={'X-NDUA': '1'})

    def test_roundtrip(self):
        doc = chart.timing(self.text, 1)
        self.assertFalse(doc['errors'])
        self.assertAlmostEqual(doc['end'], 3 + 9 * 240 / 145 / 12, places=5)
        self.assertEqual(chart.maidata(self.state, 12).split('&inote_5=')[1], self.text)
        if chart.muri_available():
            report = chart.check(self.state, 12)
            self.assertEqual(report['errors'], [])
            r = self.post('project/demo/export', state=self.state, revision=1)
            self.assertEqual(r.status_code, 200, r.json)
            with zipfile.ZipFile(app.EXPORT / (r.json['id'] + '.zip')) as z:
                self.assertEqual(z.read('maidata.txt').decode('utf8').split('&inote_5=')[1], self.text)

    def test_bad_score(self):
        for text in ['1,2,,E', '(100){4}1h[4:2,,E', '(100){4}1,,', '(120){4}3,&video=evil,E']:
            self.assertTrue(chart.timing(text, 1)['errors'])
        self.assertNotIn('compose', vars(agent))
        self.assertNotIn('patterns', vars(agent))

    def test_legacy_read(self):
        old = dict(title='test', first=1, bpm=120, difficulty='Master', notes=[dict(k='tap', t=0, l=5)])
        self.assertEqual(chart.clean(old, 12)['simai'].count('5'), 1)
        self.assertNotIn('simai', old)

    def test_optimistic_save(self):
        self.assertEqual(self.post('project/demo/save', state=self.state, revision=1).status_code, 200)
        self.assertEqual(self.post('project/demo/save', state=self.state, revision=1).status_code, 409)
        self.assertEqual(self.client.post('/api/project/demo/save', json={}).status_code, 403)
        self.assertEqual(
            self.client.get('/api/render/demo/' + 'a' * 32 + '/index.json').status_code, 404
        )

    def test_proposals(self):
        with patch.object(
            agent, 'complete', return_value={'text': self.text, 'comment': 'ok'}
        ), patch.object(agent, 'settings', return_value=('api', 'model', None, True)), patch.object(
            chart, 'muri', return_value=dict(static=0, dynamic=0, syntax=[], log='ok')
        ):
            r = self.post('desk/demo/turn', engine='llm', revision=1, action='rewrite')
            self.assertIn('proposal', r.json)
            self.assertEqual(studio.read(self.p / 'project.json')['revision'], 1)
            action = dict(revision=1, candidate=r.json['proposal'], apply=True)
            self.assertEqual(self.post('desk/demo/decision', **action).status_code, 200)
            self.assertEqual(self.post('desk/demo/decision', **action).status_code, 409)

    def test_copy_only_assets_and_preferences(self):
        for f in ('track.mp3', 'pv.mp4', 'maidata.txt', 'private.json'):
            (self.p / f).touch()
        dest = studio.copy_project(self.p, dict(self.state, simai=''), studio.workspace(self.p))
        self.assertEqual(sorted(f.name for f in dest.iterdir()),
                         ['analysis.json', 'project.json', 'pv.mp4', 'studio.json', 'track.mp3'])
        self.assertEqual(studio.read(dest / 'project.json')['state']['simai'], '')
