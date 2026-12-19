"""V10 checks on constructed contacts, including intentional crossovers."""

import unittest
from unittest.mock import patch
from ndua import hand_review as hr, hand_motion as hm, conductor, v7, sampling, listening


def case():
    return dict(
        arrangementVersion=10,
        index=0,
        parts=[''],
        movements=[dict(groups=[], derived=[])],
        stage='adapt',
    )


def chords(pairs):
    return [[dict(t=0, time=i * 0.075, pad=str(p)) for p in pair] for i, pair in enumerate(pairs)]


class MotionTests(unittest.TestCase):
    def test_v10_and_legacy(self):
        for v in (8, 9, 10):
            j = conductor.new_session(
                'mock', 'auto', 'song', knowledge='local', arrangement_version=v
            )
            self.assertEqual(hr.active(j), v == 10)
            self.assertEqual(sampling.flexible(j), v in (9, 10))
            self.assertTrue(listening.active(j))
            self.assertFalse(hr.active(dict(j, handsEnabled=False)))
        self.assertFalse(hr.active(conductor.new_session('mock', 'auto', 'chat')))
        self.assertEqual(
            conductor.new_session('mock', 'auto', 'song', knowledge='local')['arrangementVersion'],
            10,
        )

    def test_dp_matches_all_32_trajectories(self):
        seq = chords(['26', '37', '48', '51', '26'])
        r = hm.pairs(seq)
        self.assertEqual(r['forced'], 2)
        self.assertAlmostEqual(r['step'], 0.765, places=3)
        self.assertAlmostEqual(r['noCross'], 1.848, places=3)
        self.assertEqual(hm.pairs(chords(['28', '37', '46', '35', '26']))['forced'], 0)

    def test_alternation_and_sweep(self):
        left = right = ([], [], [])
        for head, pads in [('R', '3728172635463726'), ('L', '81726354')]:
            v = hm.entry({}, chords(pads), dict(L=left, R=right))
            self.assertEqual(v['preferred']['hand'], head)
            self.assertEqual(v['preferred']['reversed'], 0)
            self.assertGreater(v['other']['reversed'], 4)
        self.assertIsNone(hm.entry({}, chords('1234567'), {}))

    def test_fits_source_independent_of_job(self):
        ref = hr.profile()
        self.assertEqual(ref['version'], 10)
        self.assertGreaterEqual(ref['sheets']['all-all'], 100)
        self.assertGreater(
            hr.ref(ref, '13', 175, 'sweep.speed')[2], hr.ref(ref, '13', 175, 'tap.speed')[2]
        )
        self.assertEqual(
            hr.ref(ref, '14+', 120, 'detour'), ref['quantiles']['all-all']['detour']['q']
        )

    def test_crossing_alone_does_not_force_change(self):
        seg = dict(number=2, start=4, end=12, bpm=120, barSeconds=2, fromBar=3, toBar=6)
        p = dict(
            version=hr.profile()['solver'],
            fullChart=dict(projectedCrossingCount=1, isExecutable=True),
            notes=[],
        )
        raw = dict(
            flights=[],
            cross=[dict(t=2, end=4, duration=2000, depth=1.4, load=2.8)],
            starts=[],
            chords=[],
        )
        x = hr.classify(p, raw, '13', [seg], 4)
        self.assertEqual(x['issues'][0]['bar'], 4)
        self.assertFalse(x['issues'][0]['priority'])
        hr.recheck(case(), 0, 'a', {}, dict(ergonomics=x), {})

    def test_high_risk_needs_a_real_trial(self):
        j = case()
        a = dict(ergonomics=dict(issues=[dict(priority=True, bar=2, evidence='test')]))
        with self.assertRaisesRegex(ValueError, '试排'):
            hr.recheck(j, 0, 'a', {}, a, {})
        with self.assertRaisesRegex(ValueError, '实质换位'):
            hr.recheck(j, 0, 'a', dict(keepReason='x'), a, {})
        with patch.object(hr, 'shape', side_effect=['x', 'y']):
            with self.assertRaisesRegex(ValueError, '保留'):
                hr.recheck(j, 0, 'b', {}, a, {})
        with patch.object(hr, 'shape', return_value=[1]):
            hr.recheck(j, 0, 'c', {}, a, {})
        self.assertTrue(j['movements'][0]['motionRetry']['compared'])

    def test_signoff_has_specific_ids(self):
        r = dict(
            status='measured',
            executable=True,
            issues=[dict(id='MOT1', bar=1, priority=True, kind='move')],
        )
        j = dict(musicAudit=dict(ergonomics=r))
        with self.assertRaises(ValueError):
            hr.signoff(j, {})
        hr.signoff(j, dict(handReview=dict(MOT1='左手接五，右手出二')))

    def test_inherited_stage(self):
        j = case()
        j.update(
            plan=dict(segments=[dict(barCount=8, fromBar=1, toBar=8)]),
            sampling=dict(locked=True),
            layout=dict(links=[]),
        )
        j['movements'][0].update(inheritedSelection=True, groups=[{}])
        v7.stage_section(j, 0)
        self.assertEqual(j['stage'], 'transfer')

    def test_realistic_time_mapping(self):
        s1 = dict(start=1, end=5, fromBar=1, toBar=2, barSeconds=2)
        s2 = dict(start=5, end=8, fromBar=3, toBar=4, barSeconds=1.5)
        self.assertEqual(hr.locate([s1, s2], 5)[1], 3)
        self.assertEqual(hr.locate([s1, s2], 6.6)[1], 4)
