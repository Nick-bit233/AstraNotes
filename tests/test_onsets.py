"""Project reference ownership, isolated suggestions, and reuse by the actual writer."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
import app
from ndua import studio, storage, onsets, sampling, listening, timbre, conductor

META = dict(duration=8, first=0, bpm=120, bga=False)
HEAD = {'X-NDUA': '1'}


def job(folder):
    j = conductor.new_session('model', 'auto', 'test', knowledge='local', style=0, separate=False)
    s = dict(
        start=0,
        end=8,
        bpm=120,
        fromBar=1,
        toBar=4,
        barCount=4,
        beats=4,
        barSeconds=2,
        audioEnd=8,
        allocation=dict(windows=[[1, 4]], mixed=0, lead=0),
        effort='主歌',
    )
    j.update(
        plan=dict(segments=[s], level='13', first=0, bpm=120),
        budget=dict(
            controls=j['controls'],
            mixedMin=0,
            leadMin=0,
            count=1,
            windows=[[[1, 4]]],
            pressure=dict(low=8, high=28, limits=dict(highMax=70, lightMin=0, continuousMax=12)),
        ),
        movements=[dict(attempted=[], groups=[], uses=[])],
        layout=dict(links=[]),
        parts=[''],
        revision=1,
        listenView='spec',
        listenTrack='target',
        listenReview=False,
        pauseAfterSampling=True,
        voicePlan=[dict(name='主唱', stem='vocals', bar=1, last=4, start=0, end=8)],
        listenRows=[dict(rows=[[n, 16, 0, 4] for n in range(1, 5)], summary='test', turn=1)],
        sampling=dict(locked=False),
    )
    path = folder / 'sessions' / j['id'] / 'listening'
    path.mkdir(parents=True, exist_ok=True)
    timbre.write_audio(path / 'target.wav', np.zeros(128000, dtype='f4'))
    return j


class OnsetTest(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.root = Path(t.name)
        self.d = self.root / 'demo'
        self.d.mkdir()
        state = patch.object(app, 'DATA', self.root)
        state.start()
        self.addCleanup(state.stop)
        storage.write(self.d / 'analysis.json', META)
        app.initialize(self.d, 'source', META)
        self.client = app.app.test_client()
        self.url = '/api/desk/demo/onsets'

    def current(self):
        return self.client.get(self.url).get_json()

    def save(self, d):
        return self.client.post(
            self.url, headers=HEAD, json={k: d[k] for k in ('revision', 'chartRevision', 'work')}
        )

    def seeded(self):
        j = job(self.d)
        listening.lock(self.d, j)
        storage.write(self.d / 'goal.json', j)
        return j

    def test_same_project_persists_and_conflicts(self):
        state = storage.required(self.d / 'project.json')
        d = self.current()
        self.assertEqual(len(d['bars']), 4)
        d['work'] = dict(
            points=[dict(id='u1', t=0.375, end=2.5)], marks={'1': dict(note='跨节', name='test')}
        )
        self.assertEqual(self.save(d).status_code, 200)
        self.assertEqual(self.save(d).status_code, 409)
        self.assertEqual(self.current()['work'], d['work'])
        self.assertEqual(state, storage.required(self.d / 'project.json'))
        self.assertFalse((self.d / 'goal.json').exists())
        self.assertEqual(self.client.post(self.url, json={}).status_code, 403)

    def test_handoff_and_fork(self):
        j = self.seeded()
        self.assertEqual((j['status'], j['checkpoint']), ('review', 'sample_review'))
        ref = self.current()
        self.assertIn('target', ref['channels'])
        self.assertEqual(len(ref['work']['points']), 8)
        ref['work']['points'][1].update(t=0.75, end=3)
        ref['work']['marks']['1'] = dict(name='吉他', note='重新听过')
        self.assertEqual(self.save(ref).status_code, 200)
        onsets.apply_to_job(self.d, j, self.current())
        self.assertEqual(j['sampling']['sections'][0]['points'][:2], [0, 0.75])
        self.assertEqual(sampling.view(j, 0)['longSounds'], [[0.75, 3]])
        self.assertEqual(j['voicePlan'][0]['name'], '吉他')
        self.assertEqual(j['sampling']['sections'][0]['counts'], [2] * 4)
        self.assertEqual(
            storage.required(self.d / 'sessions' / j['id'] / 'sampling.json')['sections'][0][
                'points'
            ][1],
            0.5,
        )
        fork = studio.copy_project(
            self.d, storage.required(self.d / 'project.json')['state'], studio.workspace(self.d)
        )
        self.assertTrue((fork / 'onsets' / 'target.wav').is_file())
        d = self.current()
        d['work']['points'].pop()
        self.save(d)
        self.assertEqual(len(storage.required(fork / onsets.FILE)['work']['points']), 8)
        self.assertEqual(len(self.current()['work']['points']), 7)

    def test_previous_project_recovery(self):
        j = self.seeded()
        (self.d / onsets.FILE).unlink()
        self.assertEqual(self.current()['source'], j['id'])
        d = self.current()
        d['work']['points'].pop()
        self.save(d)
        onsets.captured(self.d, j)
        self.assertEqual(len(self.current()['work']['points']), 7)

    def test_invalid_edit_rejected(self):
        for points in [
            [dict(t=8, id='bad')],
            [dict(t=1, end=0.5, id='p1')],
            [dict(t=0.5, id='p1'), dict(t=0.5, id='p2')],
        ]:
            doc = self.current()
            doc['work']['points'] = points
            self.assertEqual(self.save(doc).status_code, 400)
        self.assertEqual(self.current()['revision'], 0)

    @patch('ndua.onset_desk.listening.render_mix', return_value=np.zeros(32000, dtype='f4'))
    @patch('ndua.onset_desk.agent.complete')
    def test_model_never_writes_and_scope_is_checked(self, model, _audio):
        self.seeded()
        doc = self.current()

        def suggest(**changes):
            payload = dict(
                instruction='补一个弱起', revision=1, channel='target', to=2, **{'from': 2}
            )
            payload.update(changes)
            return self.client.post(self.url + '/suggest', json=payload, headers=HEAD)

        model.return_value = dict(rows=[[2, 16, 0, 4, 6]], summary='补齐')
        r = suggest()
        self.assertEqual(r.status_code, 200, r.get_json())
        self.assertEqual(
            [p['t'] for p in r.get_json()['work']['points']], [0, 0.5, 2, 2.5, 2.75, 4, 4.5, 6, 6.5]
        )
        self.assertEqual(self.current()['work'], doc['work'])
        self.assertEqual(model.call_args.args[1]['instruction'], '补一个弱起')
        self.assertEqual(len(model.call_args.args[1]['bars']), 1)
        self.assertTrue(model.call_args.args[3][0].startswith('data:image/png'))
        self.assertTrue(model.call_args.kwargs['audio'].startswith('data:audio/wav'))
        model.return_value = dict(rows=[[1, 16, 0]])
        self.assertEqual(suggest().status_code, 400)
        self.assertEqual(suggest(revision=0).status_code, 409)
        self.assertEqual(suggest(channel='../../track.mp3').status_code, 400)
        storage.write(
            self.d / 'studio.json', dict(memory='', events=[], disabled=['stem', 'rewrite'])
        )
        self.assertEqual(self.client.get(self.url + '/audio/target').status_code, 404)
        self.assertEqual(suggest().status_code, 403)

    @patch('ndua.studio.chat_reply', return_value=dict(tool='answer', comment='ok'))
    def test_chat_receives_only_selected_range(self, model):
        self.seeded()
        d = self.current()
        d['work']['points'][2]['t'] = 2.25
        self.save(d)
        studio.run_turn(
            self.d,
            dict(
                revision=1, action='auto', engine='llm', prompt='看看', selection=['B2:1', 'B3:1']
            ),
        )
        ctx = model.call_args.args[1]
        self.assertEqual(ctx['samplingReference']['rows'], [[2, 2, '主唱', [2.25, 2.5], '']])
        self.assertEqual(ctx['samplingReference']['revision'], 2)

    def test_tempo_change(self):
        state = storage.required(self.d / 'project.json')['state']
        state.update(simai='(120){4}1,2,3,4,(240){4}1,2,3,4,E')
        app.write(self.d, state, 2)
        bars = self.current()['bars']
        self.assertEqual([b['sec'] for b in bars[:3]], [2, 1, 1])

    def test_approval_freezes_current_revision_and_updates_real_model_input(self):
        self.seeded()
        d = self.current()
        d['work']['points'][0]['t'] = 0.25
        d['work']['marks']['1'] = dict(note='按新入口')
        self.assertEqual(self.save(d).status_code, 200)
        with patch.object(studio, 'launch') as launch:
            r = self.client.post(
                '/api/desk/demo/approve', json=dict(revision=1, engine='llm'), headers=HEAD
            )
            self.assertEqual(r.status_code, 200, r.get_json())
            j = launch.call_args.args[1]
        self.assertEqual(j['referenceRevision'], 2)
        self.assertEqual(j['stage'], 'select')
        self.assertEqual(sampling.view(j, 0)['bars'][0], [8, 1, 2])
        self.assertEqual(sampling.view(j, 0)['voiceSpans'][0]['reason'], '按新入口')
        self.assertFalse(
            sampling.check(j, [dict(t=0.25, k='tap')], j['plan']['segments'], True)['failures']
        )
        self.assertTrue(
            sampling.check(j, [dict(t=0, k='tap')], j['plan']['segments'], True)['failures']
        )

    def test_existing_reference_skips_sampling_without_a_new_model_mark(self):
        from tests.test_v7 import run_plan
        from ndua import v7

        self.seeded()
        j = conductor.new_session(
            'test', 'auto', 'test', knowledge='local', style=0, separate=False
        )
        j['useOnsets'] = True
        limits = dict(low=12, high=30, limits=dict(highMax=70, lightMin=0, continuousMax=12))
        with patch('ndua.budget.calibrate', return_value=limits), patch(
            'ndua.axes.calibrate', return_value=[]
        ), patch('ndua.songform.analyze', return_value={}):
            v7.set_plan(self.d, j, run_plan((4,)), META)
        self.assertEqual(j['stage'], 'select')
        self.assertEqual(j['sampling']['points'], 8)
        self.assertEqual(j['referenceRevision'], 1)
        self.assertEqual(self.current()['revision'], 1)

    def test_source_clock_and_spectrum(self):
        self.seeded()
        with self.client.get(self.url + '/audio/target') as res:
            self.assertEqual(res.status_code, 200)
            self.assertTrue(res.data.startswith(b'RIFF'))
        with self.client.get(self.url + '/spectrum/target/1') as res:
            self.assertEqual(res.status_code, 200)
            self.assertTrue(res.data.startswith(b'\x89PNG'))
        self.assertEqual(self.client.get(self.url + '/spectrum/target/5').status_code, 404)

    def test_rare_divisions_preserve_grid(self):
        self.assertEqual(onsets.to_grid([0.1, 0.7], 0, 4, 120), [20, 1, 7])
        self.assertEqual(onsets.to_grid([0, 0.5, 1], 0, 3, 120), [4, 0, 1, 2])

    def test_preserve_offgrid_and_long_notes(self):
        j = self.seeded()
        d = self.current()
        d['work']['points'][1].update(t=0.58731, end=5.12)
        self.assertEqual(self.save(d).status_code, 200)
        onsets.apply_to_job(self.d, j, self.current())
        self.assertEqual(j['sampling']['sections'][0]['points'][1], 0.58731)
        self.assertEqual(sampling.view(j, 0)['longSounds'], [[0.58731, 5.12]])
