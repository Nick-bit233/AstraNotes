"""Offline acceptance of instrument planning, choice, input isolation and lock."""

import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path
import numpy as np
from ndua import conductor as c, listening as ls, sampling, timbre, v7, voice
from ndua.storage import write, required


def segment(a=1, b=4, start=0, bpm=120, beats=4):
    duration = beats * 60 / bpm
    return dict(
        fromBar=a,
        toBar=b,
        start=start,
        barSeconds=duration,
        bpm=bpm,
        beats=beats,
        end=start + (b - a + 1) * duration,
        barCount=b - a + 1,
        audioEnd=30,
        allocation=dict(mixed=0, lead=0, windows=[]),
        effort='缓',
    )


def plan(g):
    return ls.targets(
        g,
        dict(
            action='targets',
            targets=[
                dict(bar=1, name='钢琴', source='piano'),
                dict(
                    bar=3,
                    name='弦乐',
                    source='other',
                    focus=dict(low=120, high=5200, example=4, character='tonal'),
                ),
            ],
        ),
    )


def job(g, stems=False):
    j = c.new_session(
        'mock', 'auto', '尝试采音', connection='api', knowledge='local', separate=stems, style=0
    )
    j.update(
        plan=dict(segments=g),
        parts=[''] * len(g),
        timingOnly=True,
        budget=dict(
            pressure=dict(low=3, high=20, limits=dict(continuousMax=20, lightMin=0, highMax=80))
        ),
    )
    sampling.init(j)
    return j


class TestListening(unittest.TestCase):
    def test_role_and_isolation(self):
        j = job([segment()], True)
        self.assertEqual(j['stage'], 'sound_plan')
        role, msg, payload = v7.frame(
            j, '简短指令[[end]]other', dict(stemProfile=1, lyricCandidates=2)
        )
        self.assertEqual(role, ls.ROLE)
        self.assertEqual(payload, {})
        self.assertEqual(msg, '简短指令')
        self.assertFalse(ls.active(c.new_session('mock', 'auto', 'x', knowledge='off')))
        self.assertFalse(
            ls.active(c.new_session('mock', 'auto', 'x', audio=False, knowledge='local'))
        )
        old = job([segment()])
        old.pop('listeningVersion')
        sampling.init(old)
        self.assertEqual(old['stage'], 'voice_plan')

    def test_packet_clocks(self):
        g = [segment(), segment(5, 12, 8, bpm=180, beats=3)]
        parts = ls.packets(plan(g), g)
        self.assertEqual([(p['first'], p['last']) for p in parts], [(1, 4), (5, 12)])
        p = parts[-1]
        self.assertEqual(ls.positions(p, [[6, 12, 3]]), [1 + 1 / 3])
        rows = [[n, 16, 0, 8] for n in range(5, 13)]
        ls.parse(p, dict(action='mark', rows=rows))
        for bad in [[[5, 16, 12]], [[6, 8, 0, 0]], [[7, 8, 1], [7, 8]], [[4, 16, 0]]]:
            with self.assertRaises(ValueError):
                ls.parse(p, dict(action='finish', rows=bad), rows)
        with self.assertRaises(ValueError):
            ls.parse(p, dict(action='mark', rows=rows[:-1]))

    def test_filter_keeps_time_and_is_finite(self):
        t = np.arange(2 * ls.SR, dtype='f4') / ls.SR
        lo = np.sin(t * 2 * np.pi * 250)
        hi = np.sin(t * 2 * np.pi * 3400)
        y = timbre.spectral_focus(
            lo + hi, lo[: ls.SR], hi[: ls.SR], dict(low=120, high=550, character='tonal')
        )
        self.assertEqual(y.shape, t.shape)
        self.assertTrue(np.isfinite(y).all())
        self.assertGreater(np.dot(y, lo), np.dot(y, hi) * 3)
        self.assertLess(abs(np.argmax(np.correlate(y[5000:6000], lo[5010:5990], 'valid')) - 10), 2)

    def test_no_image_prediction_and_review(self):
        g = [segment()]
        p = ls.packets(plan(g), g)[0]
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'track.wav'
            timbre.write_audio(path, np.zeros(ls.SR * 8, 'f4'))
            q, w, images = ls.packet_media(path, p, plan(g), 'spec')
            self.assertTrue(images[0].startswith('data:image/png'))
            self.assertNotIn('current', q)
            self.assertTrue(w.startswith('data:audio/wav'))
            old = [[n, 16, 0] for n in range(1, 5)]
            q2, w2, pics = ls.packet_media(path, p, plan(g), 'spec', old)
            self.assertNotEqual(w2, w)
            self.assertNotEqual(pics, images)
            self.assertEqual(q2['current'], old)
            self.assertEqual(ls.packet_media(path, p, plan(g), 'audio')[2], [])

    def test_full_selected_path(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write(root / 'analysis.json', dict(duration=16))
            g = [segment(), segment(5, 8, 8)]
            j = job(g, True)
            j['listenReview'] = True
            j['listenTrack'] = 'target'
            ls.decide(
                root, j, dict(action='targets', targets=[dict(bar=1, source='guitar', name='吉他')])
            )
            self.assertEqual(j['stage'], 'sound_pick')
            d = ls.session_dir(root, j)
            d.mkdir(parents=True)
            for n, v in enumerate([0.1, 0.3]):
                timbre.write_audio(d / f'{n}.wav', np.full(ls.SR * 16, v))
            write(
                d / 'separation.json',
                dict(
                    samples=ls.SR * 16,
                    tracks=[
                        dict(
                            startSample=0,
                            endSample=ls.SR * 16,
                            choices=[
                                dict(path='0.wav', method='wide'),
                                dict(path='1.wav', method='guitar'),
                            ],
                        )
                    ],
                ),
            )
            j['candidateOrder'] = [[1, 0]]
            ls.decide(root, j, dict(action='pick', picks=[1]))
            self.assertEqual(j['voicePlan'][0]['method'], 'guitar')
            self.assertAlmostEqual(timbre.read_audio(d / 'target.wav')[100], 0.3, 3)
            self.assertEqual(j['stage'], 'sound_mark')
            ls.decide(root, j, dict(action='mark', rows=[[n, 16, 0] for n in range(1, 9)]))
            self.assertFalse(j['sampling']['locked'])
            ls.decide(root, j, dict(action='finish', rows=[[3, 8, 0, 2, 3]]))
            self.assertEqual(j['stage'], 'sample_done')
            self.assertEqual(j['sampling']['points'], 10)
            self.assertEqual(j['sampling']['sections'][1]['points'], [8, 10, 12, 14])
            self.assertTrue(required(d.parent / 'sampling.json')['locked'])

    def test_budget_does_not_create_hits(self):
        j = dict(budget=dict(mixedMin=2, leadMin=1))
        cap = [dict(assigned=[2, 1], maximum=[0, 0]), dict(assigned=[0, 0], maximum=[2, 2])]
        self.assertEqual(ls.allocation(j, cap), [[0, 0], [2, 1]])

    def test_full_workflow_continues(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            g = [segment()]
            write(root / 'analysis.json', dict(duration=8))
            j = job(g)
            j['budget'].update(mixedMin=0, leadMin=0, controls=dict(style=0), windows=[[]])
            j.update(timingOnly=False, listenReview=False)
            with patch.object(ls, 'render_mix', return_value=np.zeros(8 * ls.SR)):
                ls.decide(
                    root,
                    j,
                    dict(action='targets', targets=[dict(bar=1, source='drums', name='鼓')]),
                )
            self.assertEqual(j['listenTrack'], 'mix')
            with patch.object(v7, 'stage_section') as advance:
                ls.decide(root, j, dict(action='mark', rows=[[n, 8, 0] for n in range(1, 5)]))
                advance.assert_called_once_with(j, 0)
            self.assertTrue(j['sampling']['locked'])

    def test_selected_default_and_switch(self):
        ARMS = {
            'four': ('four', 'spec'),
            'plain': ('target', 'audio'),
            'wave': ('target', 'wave'),
            'spec': ('target', 'spec'),
            'fourwave': ('four', 'wave'),
        }
        j=job([segment()],True)
        self.assertEqual((j['listenTrack'],j['listenView']),ARMS['spec'])
        for mode,setting in ARMS.items():
            j['listeningInput']=mode
            sampling.init(j)
            self.assertEqual((j['listenTrack'],j['listenView']),setting)
