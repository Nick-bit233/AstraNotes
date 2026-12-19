"""Offline tests for form, choices, exemplars, retuning and vocal timing."""

from copy import deepcopy
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from ndua import arrangement as ar, chart, configuration as cfg, conductor as c
from ndua import extras, learning, lyrics, segments
from tests import test_conductor as fixture


def choice(n=1, **kw):
    final = n == 2
    return dict(dict(section=n, role='稳定', tags=['交互'], voice='鼓组', contour='平稳',
                     path='自由', timing='随乐句', partner='自由', bridgeBars=0 if final else 1,
                     bridge='终止' if final else '减密换位', returnOf=0, vary='新段'), **kw)


def form():
    return dict(action='plan', summary='两段', level='13', first=1, bpm=120,
                segments=[dict(name='起', start=1, end=17), dict(name='承', start=17, end=33)],
                pair=dict(a=1, b=2))


class SelectionTests(unittest.TestCase):
    def test_real_tags_and_segment_budget(self):
        self.assertEqual(ar.section_count(120.85), [4, 5])
        self.assertEqual(ar.section_count(152.57), [4, 6])
        self.assertIn('错位', ar.menu()['tagsByGroup']['星星'])
        self.assertIn('文字押/图形押', ar.tags())
        with self.assertRaises(ValueError):
            ar.validate_form(form(), [4, 6])
        job = dict(plan=form(), parts=['', ''])
        for bad in [choice(tags=['看起来很华丽']), choice(bridgeBars=0), choice(role='星星协调'),
                    choice(role='星星表演', tags=['同头多轨星']), choice(returnOf=1)]:
            with self.assertRaises(ValueError):
                ar.validate_choices(job, dict(action='tone', choices=[bad, choice(2)]))
        rows = ar.validate_choices(job, dict(action='tone', choices=[
            choice(role='星星协调', tags=['错位', 'SLIDE 夹键'], partner='滑行中伴奏'),
            choice(2, role='星星表演', tags=['FES 星星'], path='连接长轨', returnOf=1, vary='改变路径')]))
        ar.apply_choices(job, rows)
        self.assertEqual(job['plan']['segments'][0]['bridgeStart'], 15)
        self.assertEqual(job['plan']['segments'][1]['bridgeStart'], 33)

    def test_slide_lengths_and_partner(self):
        def slide(t, path, end, move):
            return dict(t=t, k='slide', bpm=120, head=True, move=move, end=end, path=path, p='1', tail='5')
        events = [slide(0, ['1-3', '3-5'], 1.5, .5),
                  dict(t=.25, k='tap', p='8'), dict(t=.5, k='tap', p='7'), dict(t=1, k='tap', p='6'),
                  slide(2, ['1-5'], 2.75, 2.5)]
        with patch.object(cfg.motifs, 'length', return_value=1.2):
            observed = cfg.slide_features(events, 0, 3)
        self.assertEqual(observed['travelBeats'], {2: 1, .5: 1})
        self.assertEqual(observed['rows'][0][2:5], [1, 2, 2.4])
        for key in ('等待期插键', '启动拍应答', '滑行中伴奏', '连接长轨', '快慢交替'):
            self.assertEqual(observed['features'][key], 1)

    def test_core_cannot_borrow_bridge_or_fabricate_attacks(self):
        tone = choice(role='星星协调', tags=['错位'], partner='等待期插键')
        seg = dict(start=1, bridgeStart=15, end=17, tone=tone)
        events = [dict(t=t, k='tap', p='8') for t in (1, 9)] + [
            dict(t=15, k='slide', head=True, move=15.5, end=16, path=['1-5'], p='1', tail='5', bpm=120)]
        with patch.object(cfg.motifs, 'length', return_value=1):
            audit = cfg.summary(events, seg, 120, [])
        self.assertEqual(audit['signals']['paths'], 0)
        self.assertEqual(audit['transition']['starts'], 1)
        anchors = [dict(bar=1, tag='错位', second=1, cue='首拍'), dict(bar=5, tag='错位', second=9, cue='回拍')]
        answer = dict(anchors=anchors, handoff='收束', exceptions='本段为短句')
        with self.assertRaises(ValueError):
            cfg.check_accept(answer, audit, tone)
        audit['missing'] = []
        cfg.check_accept(answer, audit, tone)
        with self.assertRaises(ValueError):
            cfg.check_accept(answer, audit, tone, dict(clip=15))
        with self.assertRaises(ValueError):
            cfg.check_accept(dict(answer, anchors=anchors[:1]), audit, tone)
        anchors[1]['second'] = 1.0
        with self.assertRaises(ValueError):
            cfg.check_accept(answer, audit, tone)

    def test_reference_scope_and_recall(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            j = c.new_session('mock', 'auto', 'x')
            j.update(stage='tone', plan=form())
            with patch.object(learning, 'exclusions', return_value={'target'}), \
                    patch.object(segments, 'passage') as search:
                learning.bind_passages(root, j, {1: choice()})
                search.assert_not_called()
                j.update(knowledge='local')
                search.return_value = dict(id='s', title='Other', level='13', clip=1,
                                           matched='交互', sourceSeconds=[1, 9], cells=[[0, '1/2']])
                learning.bind_passages(root, j, {1: choice()})
                self.assertEqual(search.call_args.args[-1], {'target'})
                j.update(stage='review')
                self.assertEqual(learning.bound_passages(root, j, set())[0]['cells'], [[0, '1/2']])
                self.assertIn('error', learning.bound_passages(root, j, {'other'})[0])
                j.update(stage='critique')
                self.assertEqual(learning.bound_passages(root, j, set()), [])

    def test_missing_star_shape_and_midsection_cannot_be_excused_by_prose(self):
        tone = choice(role='星星表演', tags=['FES 星星'], path='连接长轨')
        seg = dict(start=1, bridgeStart=49, end=51, tone=tone)
        events = [dict(t=1, k='slide', head=True, move=1.5, end=2, path=['1-5'], p='1', tail='5', bpm=120)]
        with patch.object(cfg.motifs, 'length', return_value=2):
            report = cfg.summary(events, seg, 120, [])
        self.assertIn('未体现连接长轨', report['missing'])
        self.assertTrue(any('一个小节' in err for err in report['missing']))
        answer = dict(anchors=[dict(bar=1, tag='FES 星星', cue='拍点', second=1),
                               dict(bar=20, tag='FES 星星', cue='落地')],
                      exceptions='文字解释', handoff='衔接')
        with self.assertRaises(ValueError):
            cfg.check_accept(answer, report, tone)
        with self.assertRaisesRegex(ValueError, '第 9 小节'):
            cfg.check_accept(answer, dict(report, missing=[]), tone)

    def test_reselection_invalidates_only_target(self):
        j = c.new_session('mock', 'auto', 'x')
        j.update(arrangementVersion=2, stage='final', sectionCount=[2, 2], plan=form(), parts=['old', 'safe'], index=1,
                 whole=True, accepted=[1, 2], peerReport={'revision': 1}, sectionReviews={'1': {}, '2': {}})
        ar.apply_choices(j, {1: choice(), 2: choice(2)})
        old = deepcopy(j['parts'])
        self.assertTrue(c.retone(j, dict(action='retone', section=1, summary='换一种动作')))
        self.assertEqual((j['index'], j['stage'], j['accepted']), (0, 'tone', [2]))
        self.assertEqual(j['parts'], old)
        self.assertNotIn('peerReport', j)
        self.assertEqual(j['sectionReviews'], {'2': {}})
        with self.assertRaises(ValueError):
            ar.validate_choices(j, dict(action='tone', choices=[choice()]))

    @unittest.skipUnless(chart.muri_available(), 'MiaCode required')
    def test_automatic_loop_reselects_rehearses_and_rewrites(self):
        loop = fixture.AgentLoop()
        loop.setUp()
        # Persisted v2 plans must still accept the previous wire format.
        loop.job['arrangementVersion'] = 2
        self.addCleanup(loop.doCleanups)
        self.addCleanup(loop.tearDown)
        c.write(loop.folder / 'analysis.json', dict(duration=34, bpm=120))
        arc = [dict(start=1, end=33, cue='强拍', feeling='推进', body='换手', omit='弱拍')]
        study = dict(action='rehearse', summary='两句', a=dict(start=1, text='(120){4}1,2,3,4,', exit='收'),
                     b=dict(start=17, text='(120){4}4,3,2,1,', exit='放'))
        def accept(tag):
            return dict(fixture.ACCEPT, anchors=[
                dict(bar=n, second=t, tag=tag, cue='重音') for n, t in
                ((1, 17), (6, 27)) if tag == '扫键'
            ] or [dict(bar=1, second=1, tag=tag, cue='鼓'), dict(bar=6, second=11, tag=tag, cue='鼓')],
                        exceptions='第1及6小节以四分演示节奏，判型未经人工确认', handoff='最后一拍收束')
        one = '(120){4}' + '1,2,1,2,' * 8
        two = '{4}' + '1,2,3,4,' * 8 + '\nE'
        replacement = '(120){4}' + '1,7,2,8,' * 8
        loop.answers = [
            dict(fixture.READ, arc=arc), form(),
            dict(action='tone', choices=[choice(), choice(2, tags=['扫键'])]), study,
            fixture.edit(one), accept('交互'), fixture.edit(two), accept('扫键'),
            dict(action='retone', section=1, summary='重选'), dict(action='tone', choices=[
                choice(role='大位移', tags=['位移交互'])]), study, fixture.edit(replacement),
            accept('位移交互'), dict(fixture.FINISH, formReview='比较前后', level='13'),
        ]
        def measure(state, duration, *, markers=None):
            markers.extend(chart.native_analysis(state['simai'], state['first'], markers=True)['markers'])
            return dict(static=0, dynamic=0, syntax=[])
        with patch.object(c.perception, 'listen', return_value=({'duration':34}, [], None)), \
                patch.object(chart, 'muri', side_effect=measure):
            j = loop.drive()
        self.assertEqual(j['status'], 'complete', j['error'])
        self.assertEqual(j['parts'], [replacement, two])
        self.assertEqual(len(j['versions']), 3)
        self.assertEqual(loop.calls[9][0]['requestedSections'], [1])
        self.assertEqual(loop.calls[11][0]['currentText'], one)
        self.assertEqual(loop.calls[11][0]['arrangement']['selection']['role'], '大位移')
        self.assertEqual(loop.calls[5][0]['configurationAudit']['coreBars'], 7)
        self.assertIn('sourceMeasurements', loop.calls[5][0])


class LyricsTests(unittest.TestCase):
    def test_timestamps_cache_and_isolation(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td)
            c.write(p / 'analysis.json', dict(duration=50))
            (p / 'track.mp3').write_bytes(b'fixture')
            (p / 'model.bin').write_bytes(b'model')
            job = c.new_session('mock', 'auto', 'x', transcribe=True)
            raw = dict(language='ja', lines=[dict(start=.5, end=2, text='音', words=[[.5, 1.5, '音', .8]])])
            with patch.object(lyrics, 'MODEL', p), patch.object(lyrics, 'available', return_value=True), \
                    patch.object(lyrics, 'infer', return_value=raw) as infer:
                request = dict(action='lyrics', start=5, end=15)
                self.assertTrue(extras.serve(p, job, request, ''))
                lyrics.transcribe(p, 5, 15)
                self.assertEqual(infer.call_count, 1)
                self.assertEqual(job['lyricLines'][0]['words'][0][:2], [5.5, 6.5])
                self.assertIn('lyricCandidates', extras.prepare(p, job, '', {}, [], None)[2])
                job['stage'] = 'critique'
                self.assertFalse(extras.serve(p, job, request, ''))
                self.assertNotIn('lyricCandidates', extras.prepare(p, job, '', {}, [], None)[2])
                with self.assertRaises(ValueError):
                    lyrics.transcribe(p, 3, 50)
