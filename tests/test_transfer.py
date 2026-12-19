"""Reference gates, long drift, and the same conductor entry points used by the studio."""

from copy import deepcopy
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from ndua import chart, conductor as c, fidelity as f, transfer as tr
from tests import test_conductor as fixture


def taps(pads):
    return [dict(k='tap', t=i / 2, beat=i, p=str(p), bpm=120) for i, p in enumerate(pads)]


def chords(pads):
    return [
        dict(k='tap', t=i / 2, beat=i, p=str(p), bpm=120)
        for i, pair in enumerate(pads)
        for p in pair
    ]


def source(bars=12):
    events = taps(list(range(1, 9)) * (bars // 2))
    return dict(
        clip=11,
        id='dsht_demo',
        title='other',
        bpm=120,
        level='12+',
        bars=bars,
        events=events,
        start=3,
        end=3 + 2 * bars,
        cells=[[e['beat'], e['p']] for e in events],
    )


class Gates(unittest.TestCase):
    def test_previously_dropped_run_requires_attention_on_return(self):
        old = '(120){16}1,,,,2,,,,3,4,5,6,7,8,1,2,E'
        current = '(120){16}1,,,,2,,,,3h[4:1],,,,7,,,,E'
        proposal = old.replace('1,,,,2,','1,,2,,3,')
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            job = dict(id='case',transfers=[dict(generation=0)],parts=[current],
                       revisionRequest='修订前半小节')
            path = tr.record_path(folder,job,0)
            path.mkdir(parents=True)
            for i,text in enumerate((old,current)):
                c.write(path/f'adapt-{i+1:03}.json',dict(passed=True,generation=0,proposal=fixture.edit(text)))
            self.assertEqual(tr.restored_runs(folder,job,0,proposal),[1])
            self.assertEqual(tr.restored_runs(folder,job,0,current),[])
            job['transfers'][0]['generation']=1
            self.assertEqual(tr.restored_runs(folder,job,0,proposal),[])

    def test_revision_history_keeps_the_intended_section(self):
        trail = tr.revision_trail(dict(history=[
            dict(tool='revisit',section=2,summary='复听间奏'),
            dict(tool='protocol',section=2,summary='退回'),
            dict(tool='adapt',section=1,summary='无关稿'),
            dict(tool='adapt',section=2,summary='留出空拍'),
            dict(tool='revisit',section=2,summary='重新核对换手'),
            dict(tool='adapt',section=2,summary='提前释放'),
        ]))
        self.assertEqual([r['response'] for r in trail],['留出空拍','提前释放'])

    def test_first_seam_uses_decimal_ffmpeg_seek(self):
        # Two bars of context at 175 BPM leave a 43-microsecond offset.
        start = 2.7429 - 480 / 175
        with patch.object(c.perception.media, 'ff', return_value=b'') as ff, patch.object(
            Path, 'is_file', return_value=True
        ):
            c.perception.bga(Path('.'), start, 12)
            c.perception.wav_file(Path('track.mp3'), start, 12)
        self.assertEqual([call.args[1] for call in ff.call_args_list], ['0.000043'] * 2)

    def test_long_drift_does_not_average_out(self):
        src = source(24)['events']
        self.assertTrue(f.compare(src, src, 24)['passed'])
        bad = deepcopy(src)
        for i in range(64, 80):
            bad[i]['p'] = '18'[i % 2]
        r = f.compare(src, bad, 24)
        self.assertGreaterEqual(r['alignment'], 75)
        self.assertFalse(r['passed'])
        self.assertTrue(
            any(w['bars'] == [17, 20] and '单点机械交替' in w['failures'] for w in r['windows'])
        )
        self.assertFalse(f.compare(src, src[:80], 24)['passed'])

    def test_mirror_partition_and_short_intent(self):
        mirror = chords([(1, 8), (2, 7), (3, 6), (4, 5)] * 8)
        self.assertIn('中线镜像双押', f.habits(f.profile(mirror)))
        self.assertFalse(f.compare(mirror, mirror, 8)['passed'])
        self.assertFalse(tr.eligible(dict(events=mirror, bars=8)))
        self.assertTrue(f.compare(mirror[:16], mirror[:16], 2)['passed'])
        split = chords([(1, 6), (2, 5), (3, 8), (4, 7)] * 4)
        natural = chords([(1, 3), (2, 4), (5, 7), (6, 8)] * 4)
        r = f.compare(natural, split, 4)
        self.assertIn('双押长期左右分区', r['failures'])
        self.assertFalse(r['passed'])
        self.assertTrue(f.compare(natural, natural, 4)['passed'])

    def test_chain_cannot_be_hidden_by_global_match(self):
        src = taps([1, 2, 3, 4, 5, 6, 7, 8] * 4)
        for i in (0, 12, 16, 24):
            src[i].update(
                k='slide',
                move=src[i]['t'] + 0.5,
                end=src[i]['t'] + 1,
                tail='6',
                path=['1-4', '4-6'],
            )
        thin = deepcopy(src)
        for e in thin:
            if 'path' in e:
                e['path'] = ['1-6']
        r = f.compare(src, thin, 8)
        self.assertGreater(r['alignment'], 90)
        self.assertIn('连接轨迹 0/4', r['failures'])
        self.assertFalse(r['passed'])
        self.assertFalse(f.compare(src, thin, 8, f.ADAPT)['passed'])

    def test_rotation_reflection_and_local_adjustment(self):
        src = chords([(1, 3), (2, 4), (5, 7), (6, 8), (2, 3), (3, 4), (6, 7), (7, 8)] * 2)
        for orientation in (1, 2, 8, 9, 15):
            transformed = f.oriented(src, orientation)
            result = f.compare(src, transformed, 4)
            self.assertTrue(result['passed'], tr.problems(result))
            self.assertAlmostEqual(result['alignment'], 100, 1)
            transformed[1]['p'] = str(int(transformed[1]['p']) % 8 + 1)
            self.assertTrue(f.compare(src, transformed, 4)['passed'])

    def test_note_population_bound_in_both_directions(self):
        src = source(12)['events']
        dense = [dict(e, t=i / 4, beat=i / 2) for i, e in enumerate(src + src)]
        for a, b in ((src, dense), (dense, src)):
            r = f.compare(a, b, 12)
            self.assertFalse(r['passed'])
            self.assertTrue(any('物件数' in x for x in r['failures']))
        changed = [
            dict(e, k='hold', end=e['t'] + 0.24) if i % 3 == 0 else e for i, e in enumerate(src)
        ]
        self.assertFalse(f.compare(src, changed, 12)['passed'])

    def test_mirrored_response_and_seam(self):
        answered = taps([1, 2, 8, 7, 3, 4, 6, 5] * 2)
        self.assertIn('中线镜像轮答', f.habits(f.profile(answered)))
        job = dict(
            plan=dict(bpm=120, segments=[dict(toBar=4), dict(toBar=8)]),
            handsEnabled=False,
            parts=['abc', 'abc'],
            transfers=[
                dict(
                    approved='abc',
                    reports={phase: dict(passed=True) for phase in ('transfer', 'adapt', 'join')},
                )
            ]
            * 2,
        )
        events = taps([1, 2, 3, 4, 5, 6, 7, 8] + [1, 8] * 8 + [1, 2, 3, 4, 5, 6, 7, 8])
        with patch.object(tr.configuration, 'events_from', return_value=events):
            problems = tr.audit(job, dict(simai='score', first=1), [{}])
        self.assertTrue(any('第 3–6 小节' in s and '单点机械交替' in s for s in problems))

    def test_limit_and_second_decision(self):
        self.assertEqual(tr.section_limit(180), 6)
        self.assertEqual(tr.section_limit(186), 6)
        plan = dict(
            first=1, bpm=120, segments=[dict(start=1 + i * 20, end=21 + i * 20) for i in range(7)]
        )
        with self.assertRaisesRegex(ValueError, '最多 6'):
            tr.validate_plan(plan, 180)
        job = c.new_session('mock', 'auto', 'x', knowledge='local')
        job['arrangementVersion']=4  # archived reference experiments
        self.assertTrue(tr.active(job))
        self.assertFalse(tr.active(c.new_session('mock', 'auto', 'x')))
        self.assertFalse(tr.active(c.new_session('mock', 'auto', 'x')))
        job.update(parts=[''])
        tr.init(job)
        with tempfile.TemporaryDirectory() as tmp, patch.object(
            tr.learning, 'exclusions', return_value=set()
        ):
            root = Path(tmp)
            choice = dict(
                action='select', summary='理由', pick='R1', preserve=['动机'], reviewAgain=True
            )
            tr.select(root, job, choice, {'R1': source()})
            self.assertEqual(job['stage'], 'select')
            tr.select(root, job, choice, {'R1': source()})
            self.assertEqual(job['stage'], 'transfer')
            self.assertEqual(tr.locked(root, job, 0)['events'], source()['events'])
            with self.assertRaisesRegex(ValueError, '两轮'):
                tr.reset_choice(job, {})

    def test_unrelated_source_only(self):
        job = dict(id='t', parts=[''], index=0)
        tr.init(job)
        with patch.object(tr.learning, 'exclusions', return_value={'other'}):
            with self.assertRaisesRegex(ValueError, '同曲'):
                tr.select(
                    Path('.'),
                    job,
                    dict(action='select', pick='R1', summary='ok', preserve=['a']),
                    {'R1': source()},
                )
        self.assertFalse(job['transfers'][0].get('locked'))

    def test_non_boundary_edits(self):
        job = dict(parts=['a', 'b', 'c'], plan=dict(segments=[dict(barCount=12)] * 3))
        self.assertEqual(tr.edges(job, 1), [1, 2, 11, 12])
        s = '(120){4}' + '1,2,3,4,' * 12
        a = tr.protected(s, [1, 2])
        self.assertEqual(a, tr.protected(s.replace('1,', '8,', 1), [1, 2]))
        self.assertNotEqual(a, tr.protected(s.replace('1,', '8,', 3), [1, 2]))


@unittest.skipUnless(chart.muri_available(), 'MiaCode required')
class TransferFlow(unittest.TestCase):
    def setUp(self):
        q = fixture.AgentLoop()
        q.setUp()
        self.addCleanup(q.tearDown)
        self.addCleanup(q.doCleanups)
        self.q = q
        q.job = c.new_session('mock', 'auto', 'x', connection='api', knowledge='local', separate=False)
        q.job.update(handsEnabled=False, revision=1, arrangementVersion=4)
        c.write(q.folder / 'analysis.json', dict(duration=49.2, bpm=120))
        c.perception.listen.return_value = ({'duration': 49.2}, ['bga'], 'music')

        def checked(state, duration, markers=None):
            raw = chart.native_analysis(state['simai'], state['first'], markers=True)
            markers.extend(raw['markers'])
            return dict(static=0, dynamic=0, syntax=[], log='ok')

        c.chart.muri.side_effect = checked
        for m in (
            patch.object(tr, 'candidates', return_value={'R1': source()}),
            patch.object(tr.learning, 'exclusions', return_value=set()),
        ):
            m.start()
            self.addCleanup(m.stop)
        arc = [dict(start=0, end=49, cue='a', feeling='b', body='c', omit='d')]
        plan = dict(
            fixture.PLAN,
            segments=[
                dict(name='a', fromBar=1, toBar=12, intent='a'),
                dict(name='b', fromBar=13, toBar=24, intent='b'),
            ],
        )
        self.pick = dict(action='select', pick='R1', preserve=['顺行'], summary='对齐主唱')
        self.text = '(120){4}' + '1,2,3,4,5,6,7,8,' * 6
        self.adapt = self.text.replace('3,', '3b,', 1)
        self.variation = dict(
            fixture.edit(self.adapt), musicEvidence=[dict(bar=1, cue='鼓点', change='加重音')]
        )
        q.answers = [dict(fixture.READ, arc=arc), plan, self.pick]

    def test_publication_and_review_guards(self):
        q = self.q
        bad = dict(
            fixture.edit('(120){4}' + '1,8,' * 24), riskAssessment='可打', exceptions=['完全保留']
        )
        keep = dict(action='keep', summary='右手接续')
        q.answers.extend(
            [
                bad,
                fixture.edit(self.text),
                dict(self.variation, text=self.text),
                self.variation,
                self.pick,
                fixture.edit(self.text + 'E'),
                dict(self.variation, text=self.adapt + 'E'),
                keep,
                dict(action='patch', summary='越界', changes=[dict(old='3b,', new='7b,')]),
                fixture.edit(self.adapt),
                fixture.ACCEPT,
                keep,
                fixture.ACCEPT,
                fixture.FINISH,
            ]
        )
        result = q.drive()
        self.assertEqual(result['status'], 'complete', result.get('error'))
        self.assertEqual(result['parts'], [self.adapt, self.adapt + 'E'])
        self.assertEqual(len(result['versions']), 1)
        self.assertEqual(result['transferAudit']['failures'], [])
        self.assertEqual(result['transfers'][0]['attempts'], dict(transfer=2, adapt=2, join=3))
        self.assertFalse(
            c.read(tr.record_path(q.folder, result, 0) / 'transfer-001.json')['passed']
        )
        self.assertNotIn('candidates', q.calls[1][0])
        self.assertIn('candidates', q.calls[2][0])
        self.assertIn('单点机械交替', q.calls[4][0]['diagnostic'])
        self.assertIn('非边界', q.calls[12][0]['diagnostic'])
        self.assertIn(self.adapt + 'E', q.calls[10][0]['scoreSoFar'])
        c.checkpoint(result, False, '重新考虑', 1)
        self.assertEqual(result['stage'], 'adapt')
        self.assertEqual(result['accepted'], [])
        self.assertFalse(result.get('final'))
        self.assertEqual(result['transfers'][0]['strict'], self.text)
        self.assertFalse(result['transfers'][0].get('adapted'))

    def test_no_automatic_escape(self):
        q = self.q
        q.answers.extend([fixture.edit('(120){4}1,2,3,4,')] * 3)
        job = q.drive()
        self.assertEqual(job['status'], 'paused')
        self.assertEqual(job['stage'], 'transfer')
        self.assertFalse(any(job['parts']))
        self.assertEqual(c.read(q.folder / 'project.json')['revision'], 1)
        self.assertEqual(job['transfers'][0]['attempts']['transfer'], 3)
