import unittest
from pathlib import Path
import tempfile
from unittest.mock import patch

from ndua import conductor as c, composition, arranger, action_groups as ag, budget, chart, segments
from tests import test_conductor as fixture
from tests.test_music_first import plan, part, zone, form, draft


def stars(pads):
    return [
        dict(
            t=n * 0.5,
            beat=n,
            k='slide',
            p=str(k),
            tail=str((k + 3) % 8 + 1),
            path=[f'{k}-{(k+3)%8+1}'],
            move=n * 0.5 + 0.5,
            end=n * 0.5 + 0.75,
            bpm=120,
            head=True,
        )
        for n, k in enumerate(pads)
    ]


def contracts(events, mode='balanced', focus=None):
    seg = dict(barCount=2, fromBar=1, toBar=2, allocation=dict(mixed=0, focus=focus))
    j = dict(plan=dict(segments=[seg]), controls=budget.settings(60, 50, mode))
    raw = dict(events=events, bars=2)
    raw['groups'] = ag.source_detail(raw)
    return ag.group_plan(
        j, 0, [dict(pick='R', source=[1, 2], ranges=[[1, 2]], borrow='动作')], {'R': raw}
    )[0]


class V6(unittest.TestCase):
    @unittest.skipUnless(segments.available(Path('data/knowledge')), 'requires local segment index')
    def test_short_transition_retrieval(self):
        j = c.new_session('mock', 'auto', 'song', knowledge='local', arrangement_version=6)
        j.update(
            index=0,
            selectionSeed=42,
            plan=dict(
                level='13+',
                bpm=202,
                segments=[
                    dict(
                        fromBar=1,
                        toBar=2,
                        barCount=2,
                        bpm=202,
                        allocation=dict(focus=None),
                        searches=[
                            dict(bars=1, tags=['交互'], level=['13', '13+'], bpm=202, tolerance=20)
                        ],
                    )
                ],
            ),
            movements=[dict(generation=0, attempted=[])],
            recording=dict(bars=[dict(accents=0), dict(accents=5)]),
        )
        with tempfile.TemporaryDirectory(dir='data') as tmp:
            pool = composition.pool(Path(tmp), j, 0)
            self.assertTrue(j['movements'][0]['searchProblems'])
            self.assertTrue(
                any(
                    r.get('contrast')
                    and len([x for x in r['events'] if x['beat'] < 4]) <= 2
                    and len([x for x in r['events'] if x['beat'] >= 4]) >= 4
                    for r in pool.values()
                )
            )
            self.assertTrue(
                all(
                    g['source'][1] - g['source'][0] >= 1 for r in pool.values() for g in r['groups']
                )
            )

    def test_controls_are_orthogonal(self):
        j = c.new_session('mock', 'auto', 'x', knowledge='local', arrangement_version=6)
        self.assertEqual(j['arrangementVersion'], 6)
        self.assertIn('主动舍去', j['rhythmSkill'])
        self.assertEqual(
            j['controls'], dict(style=60, mixed=60, lead=20, stamina=50, autonomy='balanced')
        )
        for effort in (0, 50, 100):
            self.assertEqual(budget.settings(100, effort, 'low')['lead'], 100)
            self.assertEqual(budget.settings(0, effort, 'high')['stamina'], effort)
        self.assertNotIn('rhythmSkill', c.new_session('mock', 'auto', 'x'))
        for args in [(101, 10, 'low'), (10, -2, 'high'), (10, 80, 'foo')]:
            with self.assertRaises(ValueError):
                budget.settings(*args)

    def test_no_token_star_even_at_high_freedom(self):
        src = stars([1, 2, 3, 4, 5, 6, 7, 8])
        for mode in ('low', 'balanced', 'high'):
            g = contracts(src, mode)
            self.assertFalse(ag.verify(g, src, mode)['failures'])
            self.assertTrue(ag.verify(g, src[:1] + src[4:5], mode)['failures'])
            self.assertTrue(ag.verify(g, src[:4] + src[4:5], mode)['failures'])
            self.assertTrue(
                ag.verify(g, [dict(e, t=e['t'] / 2, beat=e['beat'] / 2) for e in src], mode)[
                    'failures'
                ]
            )
        # Rotation preserves the low-autonomy reference.
        self.assertFalse(
            ag.verify(contracts(src, 'low'), stars([3, 4, 5, 6, 7, 8, 1, 2]), 'low')['failures']
        )
        free = [dict(e, tail='1', path=['5p1'], end=e['move'] + 0.49) for e in stars([5] * 8)]
        self.assertFalse(ag.verify(contracts(src, 'high'), free, 'high')['failures'])
        self.assertTrue(ag.verify(contracts(src, 'low'), free, 'low')['failures'])

    def test_pair_train_and_density(self):
        pairs = [
            dict(t=n * 0.5, beat=n, k='tap', p=str(1 + (n + k) % 8), bpm=120)
            for n in range(8)
            for k in (0, 2)
        ]
        g = contracts(pairs, 'high')
        self.assertFalse(ag.verify(g, pairs, 'high')['failures'])
        self.assertTrue(ag.verify(g, pairs[::2], 'high')['failures'])
        self.assertTrue(ag.verify(g, pairs[:10] + pairs[11::2], 'high')['failures'])
        self.assertRaises(ValueError, contracts, stars([1, 2, 3, 4]))
        src = stars([1, 2, 3, 4, 5, 6, 7, 8])
        self.assertRaises(ValueError, contracts, src, 'high', 'instant')
        inst = [dict(e, move=e['t'] + 0.18, end=e['t'] + 0.30) for e in src]
        self.assertTrue(ag.verify(contracts(inst, 'high', 'instant'), src, 'high')['failures'])

    def test_load_and_coverage(self):
        seg = dict(fromBar=1, toBar=2, barSeconds=2, start=0)
        spec = dict(mixed=1, lead=1, windows=[[1, 2]])
        x = stars([1, 2, 3, 4, 5, 6, 7, 8])
        self.assertFalse(budget.check_style(x, seg, spec, budget.settings())['failures'])
        self.assertTrue(budget.check_style(x[:1], seg, spec, budget.settings())['failures'])
        self.assertTrue(budget.check_style(x, seg, spec, budget.settings(0))['failures'])
        taps = [dict(k='tap', t=i / 10) for i in range(241)]
        limit = dict(low=11, high=28, limits=dict(continuousMax=15, highMax=55, lightMin=10))
        q = budget.pressure(taps, limit, True)
        self.assertEqual(len(q['failures']), 3)
        self.assertEqual(q['longest'], 24)

    def test_peer_cannot_pass_unseen_groups(self):
        j = dict(musicAudit=dict(v6=dict(groups=[dict(id='S1G1')])))
        with self.assertRaises(ValueError):
            arranger.peer_checks(j, dict(summary='ok'))
        item = dict(verdict='repair', evidence='只剩一个点')
        self.assertEqual(arranger.peer_checks(j, dict(groupReview=dict(S1G1=item)))['S1G1'], item)
        j['groupRepairs'] = [dict(id='S1G1', section=1, bars=[4, 5])]
        with self.assertRaisesRegex(ValueError, 'S1G1'):
            arranger.repaired(j, 1, {3, 6})
        arranger.repaired(j, 1, {5})

    def test_motion_cannot_shrink_to_one_side_of_the_barline(self):
        src = stars([1, 2, 3, 4, 5, 6, 7, 8])
        result = contracts(src, 'high')
        moved = [dict(ev, beat=3 + i / 4) for i, ev in enumerate(src)]
        moved += [dict(t=t / 2, k='tap', p='3', beat=t, bpm=120) for t in (0, 7.75)]
        self.assertTrue(
            any('动作组被压缩' in x for x in ag.verify(result, moved, 'high')['failures'])
        )

    def test_song_plan_and_selection_cannot_waive_exposures(self):
        j = dict(
            budget=dict(
                windows=[[[1, 2]], [[3, 4]]],
                mixedMin=1,
                leadMin=1,
                controls=budget.settings(),
                exposures=['fast', 'instant'],
            ),
            plan=dict(segments=[dict(barCount=2), dict(barCount=2)]),
        )
        entry = dict(mixed=1, lead=0, effort='one hand free', focus='fast')
        response = dict(sections=[entry, dict(entry, focus='instant')])
        with self.assertRaisesRegex(ValueError, 'lead'):
            arranger.allocate(j, response)
        response['sections'][0]['lead'] = 1
        response['sections'][1]['focus'] = 'fast'
        with self.assertRaisesRegex(ValueError, 'instant'):
            arranger.allocate(j, response)
        response['sections'][1]['focus'] = 'instant'
        self.assertEqual(len(arranger.allocate(j, response)), 2)

    def test_two_bar_pair_drop_to_one_is_never_allowed(self):
        src = [
            dict(t=t * 0.5, k='tap', p=str(1 + (t + m) % 8), bpm=120, beat=t)
            for t in range(8)
            for m in (0, 3)
        ]
        thin = [ev for i, ev in enumerate(src) if i % 2 == 0 or i in (1, 9)]
        for mode in ('high', 'balanced', 'low'):
            r = ag.verify(contracts(src, mode), thin, mode)
            self.assertTrue(any('pairs' in x for x in r['failures']))

    @unittest.skipUnless(chart.muri_available(), 'MiaCode')
    def test_complete_v6_and_independent_peer_brief(self):
        q = fixture.AgentLoop()
        q.setUp()
        self.addCleanup(q.tearDown)
        self.addCleanup(q.doCleanups)
        q.job = c.new_session(
            'mock',
            'auto',
            'test',
            arrangement_version=6,
            knowledge='local',
            connection='api',
            audio=False,
            reviewer=True,
            style=0,
        )
        q.job.update(revision=1, handsEnabled=False)

        def checked(state, duration, markers=None):
            raw = chart.native_analysis(state['simai'], state['first'], markers=True)
            markers.extend(raw['markers'])
            return dict(static=0, dynamic=0, syntax=[], entries=[])

        c.chart.muri.side_effect = checked
        c.attachments.side_effect = lambda *a: (['frame'], None, dict(clipStart=0, frames=1))
        src = dict(
            id='dsht_other',
            clip=10,
            bars=2,
            bpm=120,
            title='privateSource',
            start=0,
            end=4,
            cells=[[i, str(i + 1)] for i in range(8)],
            events=[dict(t=i / 2, k='tap', beat=i, p=str(i + 1), bpm=120) for i in range(8)],
        )
        src['groups'] = ag.source_detail(src)
        guide = form(zone(1, 2))
        guide['sections'][0].update(mixed=0, lead=0, effort='短句起伏')
        choice = dict(
            action='select',
            summary='几何',
            uses=[dict(pick='R1', source=[1, 2], borrow='顺时针', ranges=[[1, 2]])],
        )
        keep = dict(action='keep', summary='无接缝')
        peer = dict(
            action='critique',
            summary='已核查',
            findings=[],
            groupReview={'S1G1': dict(verdict='pass', evidence='两小节连续绕行')},
        )
        finish = dict(
            fixture.FINISH,
            level='13',
            formReview='段落',
            samplingReview='取音',
            accentReview='标记',
            repairOptions=[dict(section=1, proposal='加重', reasonToKeep='弱起')],
        )
        q.answers = [
            fixture.READ,
            plan(part(1, 2)),
            guide,
            choice,
            draft('(120){4}1,2,3,4,5,6,7,8,E', 1),
            keep,
            fixture.ACCEPT,
            peer,
            finish,
        ]
        with patch.object(composition, 'pool', return_value={'R1': src}), patch.object(
            composition, 'catalog', return_value={}
        ), patch.object(composition.learning, 'exclusions', return_value=set()), patch.object(
            budget,
            'calibrate',
            return_value=dict(
                low=5, high=25, limits=dict(highMax=50, lightMin=10, continuousMax=17)
            ),
        ):
            j = q.drive()
        self.assertEqual(j['status'], 'complete', j.get('error'))
        self.assertIn('designGuide', q.calls[2][0])
        self.assertNotIn('designGuide', q.calls[7][0])
        self.assertIn('movementBrief', q.calls[7][0])
        self.assertNotIn('privateSource', str(q.calls[7][0]))
        self.assertEqual(j['peerReport']['groupReview']['S1G1']['verdict'], 'pass')
