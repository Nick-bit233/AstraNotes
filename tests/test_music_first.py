"""Song-led protocol. No model endpoints or online catalogues are used."""

from pathlib import Path
import unittest
from unittest.mock import patch

from ndua import chart, composition as comp, conductor as c, music_review as audit
from ndua import repertoire, segments, songform
from tests import test_conductor as fixture

ROOT = Path(__file__).resolve().parents[1] / 'data' / 'knowledge'


def part(a, b, **args):
    return dict(name='唱段', intent='乐句回归', fromBar=a, toBar=b, **args)


def plan(*parts):
    return dict(
        action='plan', summary='按音乐起止', first=1, bpm=120, level='13', segments=list(parts)
    )


def zone(a, b):
    return dict(
        fromBar=a, toBar=b, cue='人声重入', character='短问接长答', approach='保留动机并交换手路'
    )


def form(*zones):
    return dict(action='layout', summary='先确定整曲', sections=[dict(phrases=[z]) for z in zones])


def source(k=1):
    return dict(
        id='dsht_' + str(k),
        clip=k,
        level='13',
        title='untitled' + str(k),
        designer='甲',
        genre='maimai',
        bpm=144,
        bars=1,
        start=0,
        end=1.67,
        version='PiNK',
        cells=[[0, '1-5[4:1]']],
    )


def pick(a=1, b=1, ids=('R1',)):
    return dict(
        action='select',
        summary='结合前后段',
        uses=[dict(pick=k, borrow='沿用旋律轨迹', ranges=[[a, b]]) for k in ids],
    )


def draft(t, bar):
    return dict(fixture.edit(t), musicEvidence=[dict(bar=bar, cue='人声重读', decision='移动标记')])


class MusicFirst(unittest.TestCase):
    def test_real_meter_boundaries_with_no_duration_cap(self):
        doc = plan(
            *[part(k, k, bpm=180, meter='3/4') for k in range(1, 8)],
            part(8, 9, bpm=150, meter='7/8'),
            part(10, 25)
        )
        p = songform.validate(doc, 44)
        self.assertEqual(len(p['segments']), 9)
        self.assertEqual(p['segments'][7]['start'], 8)
        self.assertEqual(p['segments'][7]['end'], 10.8)
        self.assertEqual(p['segments'][-1]['end'], 42.8)
        self.assertEqual(len(songform.grid(p)), 25)
        with self.assertRaises(ValueError):
            songform.validate(plan(part(1, 1), part(3, 5)), 20)

    def test_layout_before_any_candidates(self):
        p = songform.validate(plan(part(1, 16), part(17, 32)), 66)
        job = dict(
            plan=p,
            parts=['', ''],
            recording=dict(
                bars=[], changes=[], returns=[dict(firstBar=1, againBar=17, bars=8, cue='复现')]
            ),
        )
        comp.init(Path('.'), job)
        self.assertEqual(job['stage'], 'layout')
        with self.assertRaises(ValueError):
            comp.set_layout(job, form(zone(1, 16), zone(17, 32)))
        with self.assertRaises(ValueError):
            comp.set_layout(
                job, dict(form(zone(1, 10), zone(17, 32)), relationships={'L1': '相同'})
            )
        spec = dict(
            form(zone(1, 16), zone(17, 32)), relationships={'L1': '同节奏，第二次反向接副手'}
        )
        spec['sections'][0]['phrases'] = [zone(1, 8), zone(9, 16)]
        comp.set_layout(job, spec)
        self.assertEqual(job['stage'], 'select')
        self.assertEqual(job['plan']['segments'][0]['phrases'][1]['character'], '短问接长答')
        self.assertEqual(job['layout']['links'][0]['decision'], spec['relationships']['L1'])

    def test_safety_labels_apply_to_static_and_dynamic(self):
        for kind in ('MultiTouch', 'TapOnSlide'):
            for static in (False, True):
                rows = audit.panel(
                    [dict(kind=kind, is_static=static, occurrence_second=1, detail='test')]
                )
                with self.assertRaisesRegex(ValueError, '必须修改'):
                    audit.check_risks(
                        rows, dict(riskReview={'M1': '模型说可打'}, riskAssessment='说明')
                    )
        rows = audit.panel(
            [
                dict(kind=k, is_static=True, occurrence_second=n, detail='test')
                for n, k in enumerate(('SlideTooFast', 'SlideHeadTap', 'Overlap'))
            ]
        )
        self.assertEqual([w['label'] for w in rows], ['内无', '外无', '叠键'])
        with self.assertRaises(ValueError):
            audit.check_risks(rows, dict(riskReview={'M1': '前音已松开'}))
        audit.check_risks(rows, dict(riskReview={w['id']: '该处已复核换手' for w in rows}))

    def test_mirror_and_musical_space(self):
        rows = [dict(bar=k + 1, start=k * 2, seconds=2) for k in range(12)]
        events = [
            dict(p=str(lane), k='tap', beat=k, t=k / 2)
            for k in range(48)
            for lane in (k % 4 + 1, 8 - k % 4)
        ]
        self.assertTrue(audit.windows(events, rows, [])[1])
        self.assertFalse(audit.windows(events[:6], rows, [])[1])
        flags, fail = audit.windows(
            [dict(p=str(k % 2 + 1), k='tap', beat=k, t=k / 2) for k in range(48)], rows, []
        )
        self.assertTrue(any('散点填充' in x for x in fail))

    def test_marks_include_body_and_fireworks(self):
        rows = [dict(bar=4, start=5, seconds=2, onsets=[0] * 16)]
        marks = audit.markings('(120){4}1bx,Cf,3x-6b[4:1],,E', 5, rows)
        self.assertEqual(
            [r['marks'] for r in marks], [{'EX': 1, 'BREAK': 1}, {'烟花': 1}, {'EX': 1, 'BREAK': 1}]
        )
        self.assertEqual(marks[2]['bar'], 4)

    @unittest.skipUnless(segments.available(ROOT), 'needs the local reference index')
    def test_filters_and_excluding_attempted_time(self):
        p = songform.validate(plan(part(1, 16, bpm=175)), 28)
        j = dict(plan=p, selectionSeed=4)
        folder = ROOT.parent / 'dummy'
        with patch.object(repertoire.learning, 'exclusions', return_value=set()):
            pool = repertoire.search(folder, j, 0, dict(designer='Jack', sort='hardest', limit=5))
            self.assertGreater(len(pool), 1)
            # The official index also contains credits such as “jacK on Phoenix”.
            self.assertTrue(all('jack' in row['designer'].casefold() and not row['early'] for row in pool))
            values = [float(x['constant']) for x in pool]
            self.assertEqual(values, sorted(values, reverse=True))
            other = repertoire.search(
                folder, j, 0, dict(designer='Jack', sort='hardest', limit=5), pool
            )
            self.assertFalse(
                any(
                    x['id'] == y['id']
                    and x['start'] < y['end'] - 0.001
                    and x['end'] > y['start'] + 0.001
                    for x in other
                    for y in pool
                )
            )
            self.assertFalse(repertoire.search(folder, j, 0, dict(version='真')))
            early = repertoire.search(folder, j, 0, dict(version='真', eraReason='用户指定真系'))
            self.assertTrue(early and all(r['early'] and r['era'] == '真' for r in early))
            rows = repertoire.search(
                folder, j, 0, dict(genre='maimai', bpm=170, tolerance=12, sort='newest')
            )
            self.assertTrue(
                rows and all(abs(x['bpm'] - 170) <= 12 and x['genre'] == 'maimai' for x in rows)
            )
            self.assertEqual(
                [r['release'] for r in rows], sorted((r['release'] for r in rows), reverse=True)
            )


@unittest.skipUnless(chart.muri_available(), 'MiaCode required')
class ActualFlow(unittest.TestCase):
    def setUp(self):
        q = fixture.AgentLoop()
        q.setUp()
        self.addCleanup(q.tearDown)
        self.addCleanup(q.doCleanups)
        self.q = q
        q.job = c.new_session(
            'mock', 'auto', '乐句', connection='api', knowledge='local', separate=False
        )
        q.job.update(handsEnabled=False, revision=1,arrangementVersion=5)

        def checked(state, duration, markers=None):
            raw = chart.native_analysis(state['simai'], state['first'], markers=True)
            markers.extend(raw['markers'])
            entries = raw['visible_panel_entries']
            return dict(
                static=sum(int(x['is_static']) for x in entries),
                dynamic=sum(int(not x['is_static']) for x in entries),
                entries=entries,
                syntax=[],
            )

        c.chart.muri.side_effect = checked
        for m in (
            patch.object(comp, 'catalog', return_value={}),
            patch.object(comp, 'pool', return_value={'R1': source(), 'R2': source(2)}),
            patch.object(comp.learning, 'exclusions', return_value=set()),
        ):
            m.start()
            self.addCleanup(m.stop)
        self.orig = '(120){4}1,2,3,4,5,6,7,8,E'
        self.fixed = self.orig.replace('1,', '1bx,')

    def test_repair_and_independent_review(self):
        q = self.q
        q.job['reviewer'] = True
        q.job['audio'] = False
        c.attachments.side_effect = lambda folder, j: (['frame'], None, dict(clipStart=0, frames=1))
        keep = dict(action='keep', summary='保留')
        peer = dict(
            action='critique', summary='重音可加强', findings=[dict(second=1, observation='落点')]
        )
        finish = dict(
            fixture.FINISH,
            level='13',
            formReview='第1小节回应第二句',
            samplingReview='人声落点',
            accentReview='首音加重',
        )
        q.answers = [
            fixture.READ,
            plan(part(1, 2)),
            form(zone(1, 2)),
            pick(1, 2, ('R1', 'R2')),
            draft(self.orig, 1),
            keep,
            fixture.ACCEPT,
            peer,
            fixture.FINISH,
            dict(action='revisit', section=1, summary='重音需调整'),
            draft(self.fixed, 1),
            keep,
            fixture.ACCEPT,
            peer,
            finish,
        ]
        job = q.drive()
        self.assertEqual(job['status'], 'complete', job.get('error'))
        self.assertEqual(job['parts'], [self.fixed])
        self.assertEqual(len(job['movements'][0]['uses']), 2)
        self.assertEqual(len(job['repairs']), 1)
        self.assertTrue(job['repairs'][0]['whole'])
        self.assertIn('revisit', q.calls[9][0]['diagnostic'])
        self.assertIn('links', q.calls[2][0])
        self.assertNotIn('candidates', q.calls[2][0])
        self.assertIn('candidates', q.calls[3][0])
        self.assertNotIn('strictStudy', q.calls[4][0])
        for k in (7, 13):
            for name in (
                'sourceMaterial',
                'selectedMaterial',
                'plan',
                'musicAudit',
                'revisionTrail',
            ):
                self.assertNotIn(name, q.calls[k][0])
        self.assertEqual(job['peerReport']['revision'], job['revision'])
        self.assertEqual(job['musicAudit']['markings'][0]['marks'], {'EX': 1, 'BREAK': 1})
        self.assertFalse(q.answers)

    def test_reselection_after_accepted_draft(self):
        j = self.q.job
        j.update(
            plan=songform.validate(plan(part(1, 2)), 5.1),
            parts=[''],
            recording=dict(bars=[], changes=[], returns=[]),
        )
        comp.init(self.q.folder, j)
        comp.set_layout(j, form(zone(1, 2)))
        comp.select(self.q.folder, j, pick(1, 2), {'R1': source()})
        comp.gate(self.q.folder, j, draft(self.orig, 1), 'compose')
        comp.revisit(j, 0, '换材料', dict(reselect=True, searches=[dict(genre='maimai')]))
        self.assertEqual(j['stage'], 'select')
        self.assertEqual(j['movements'][0]['attempted'][0]['clip'], 1)
        self.assertNotIn('uses', j['movements'][0])
        self.assertEqual(j['parts'][0], self.orig)
        with self.assertRaisesRegex(ValueError, '已尝试'):
            comp.select(self.q.folder, j, pick(1, 2), {'R1': dict(source(), clip=3)})

    def test_variable_clock_and_no_cosmetic_edit(self):
        q = self.q
        keep = dict(action='keep', summary='保留')
        finish = dict(
            fixture.FINISH,
            level='13',
            formReview='乐句完整',
            samplingReview='转拍贴合',
            accentReview='第二段起音强调',
            repairOptions=[dict(section=1, proposal='首拍换成双押', reasonToKeep='弱起不宜加重')],
        )
        q.answers = [
            fixture.READ,
            plan(part(1, 1, meter='3/4'), part(2, 3, bpm=180, meter='6/8')),
            form(zone(1, 1), zone(2, 3)),
            pick(),
            draft('(120){4}1,2,3,', 1),
            pick(2, 3),
            draft('(180){8}4b,,5,,6,,7,,8,,1,,E', 2),
            keep,
            fixture.ACCEPT,
            keep,
            fixture.ACCEPT,
            finish,
        ]
        result = q.drive()
        self.assertEqual(result['status'], 'complete', result.get('error'))
        self.assertEqual(result['check']['sectionEnds'], [[1, 2.5, 2.5], [2, 4.5, 4.5]])
        self.assertEqual(result['musicAudit']['markings'][0]['bar'], 2)
        self.assertEqual(result['musicAudit']['markings'][0]['second'], 2.5)
        self.assertEqual(q.calls[5][0]['scoreSoFar'], '(120){4}1,2,3,')
        self.assertNotIn('alignment', str(q.calls[6][0]))
        self.assertFalse(result['repairs'])

    def test_muri_blocks_early(self):
        job = dict(
            parts=[''],
            plan=songform.validate(plan(part(1, 2)), 5.1),
            handsEnabled=False,
            recording=dict(bars=[], returns=[]),
        )
        for text, label in [('1/2/3', '多押'), ('1-5[4:1],,5', '撞尾')]:
            r = audit.excerpt(job, 0, '(120){4}' + text + ',' * (8 - text.count(',')) + 'E')
            self.assertFalse(r['passed'])
            self.assertIn(label, str(r['failures']))
