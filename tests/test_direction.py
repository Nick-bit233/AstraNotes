"""Open decision workflow: exercise real protocol dispatch with synthetic replies."""

from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from ndua import arrangement, chart, configuration, conductor as c, direction, learning, segments
from tests import test_conductor as fixture
from tools.segment_collect import ROOT


def plan():
    return dict(action='plan', summary='前后呼应', level='13', first=1, bpm=120,
                segments=[dict(name='起', start=1, end=17, intent='保持呼吸'),
                          dict(name='承', start=17, end=33, intent='第二次略有迟疑')],
                pair=dict(a=1, b=2))


def idea(n, name='利用停顿记忆重音', tags=None):
    return dict(section=n, idea=name, tags=tags or [], questions=['哪一拍完全放开？'],
                bridgeBars=2-n)


def design(n, refs=None):
    return dict(section=n, answers=['小节末放开'], handoff='松手后接新段', references=refs or [])


class OpenDirectionTests(unittest.TestCase):
    def test_choices_are_not_presets_or_forced_tags(self):
        j = dict(plan=plan(), parts=['', ''], selectionSeed=7)
        ar = direction.choices(j, dict(action='tone', choices=[
            idea(1, '呼吸随多声部错开'), idea(2, '只在重音后回握', ['交替 HOLD'])]))
        j['directions'] = ar
        with self.assertRaises(ValueError):
            direction.designs(j, dict(action='design', designs=[
                design(1, [dict(clip=1313, adaptation='未知参考')]), design(2)]), {})
        choices = direction.designs(j, dict(action='design', designs=[design(1),design(2)]), {})
        direction.apply(j, choices)
        self.assertEqual(j['plan']['segments'][0]['intent'], '保持呼吸')
        self.assertFalse(choices['1']['tags'])
        for key in ('role', 'path', 'partner', 'timing', 'contour', 'voice'):
            self.assertNotIn(key, choices['2'])
        vocab = direction.vocabulary(j)
        self.assertEqual(vocab, direction.vocabulary(j))
        self.assertNotEqual(list(vocab), list(direction.vocabulary(dict(j, selectionSeed=9))))
        self.assertEqual(set(arrangement.tags()), {x for labels in vocab.values() for x in labels})

    @unittest.skipUnless(chart.muri_available(), 'MiaCode required')
    def test_hold_only_never_needs_a_slide(self):
        text = '(120){4}' + '1h[4:3]/8,7,6,5,8h[4:3]/1,2,3,4,' * 2 + '\nE'
        raw = chart.native_analysis(text, 0, markers=True)
        t = dict(idea(1, '长押协调', ['HOLD 锁手']), **{'answers':['用一手托住长音'], 'references':[]})
        seg = dict(start=0, end=8, bridgeStart=8, tone=t)
        ev = configuration.events_from(raw['markers'], text, 0)
        report = configuration.summary(ev, seg, 120, configuration.motifs.analyze(ev))
        self.assertEqual(report['tagBars']['HOLD 锁手'], [1,2,3,4])
        self.assertFalse(report['missing'])
        self.assertNotIn('slides', report['signals'])
        self.assertEqual(report['signals']['holdsWithOtherAttacks'][0][-1], 2)
        direction.validate_accept(dict(anchors=[dict(decision=1, bar=n, second=t, cue='延音')
                                                for n,t in [(1,0),(4,6)]], handoff='放手'), report, t)

    def test_isolation_even_with_a_reference_setting(self):
        j = c.new_session('test', 'auto', 'x', knowledge='local')
        j.update(arrangementVersion=3,sectionCount=[2,2], plan=plan(), directions={'1':idea(1)})
        for stage in ('understand','plan','tone','critique'):
            j['stage'] = stage
            with patch.object(learning.kb, 'load', side_effect=AssertionError('leak')):
                self.assertFalse(learning.enabled(j))
                self.assertEqual(learning.prompts(None, j, {}), {})
        j.update(knowledge="off", stage='design')
        self.assertEqual(learning.design_material(None, j), ({},{}))

    @unittest.skipUnless(segments.available(ROOT), 'requires local references')
    def test_diverse_reproducible_candidates_and_choice(self):
        args = (ROOT, ['位移双押'], 160, '13+', 139)
        cards = segments.alternatives(*args)
        self.assertEqual(cards, segments.alternatives(*args))
        self.assertEqual(len(set(c['title'] for c in cards)),4)
        self.assertGreater(len({str(c['profile']) for c in cards}),1)
        banned = {segments.norm(c['title']) for c in cards}
        for alternate in segments.alternatives(*args, exclude=banned):
            self.assertNotIn(segments.norm(alternate['title']),banned)
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            j = c.new_session('test','auto','x',knowledge='local')
            j.update(arrangementVersion=3,sectionCount=[2,2], plan=plan(), stage='design', parts=['',''])
            j['directions'] = direction.choices(j, dict(action='tone', choices=[
                idea(1,tags=['位移双押']),idea(2)]))
            with patch.object(segments, 'available', return_value=True), \
                    patch.object(segments, 'alternatives', return_value=cards) as search:
                learning.offer_passages(folder,j)
                search.assert_called_once()
            pool, previews = learning.design_material(folder, j)
            self.assertEqual(len(previews['1']),4)
            self.assertNotIn('cells',previews['1'][0])
            refs = [dict(clip=x['clip'],adaptation='仅观察间距') for x in cards[:2]]
            designs = direction.designs(j,dict(action='design',designs=[design(1,refs),design(2)]),pool)
            direction.apply(j, designs)
            j.update(stage='write', index=0)
            chosen = learning.prompts(folder,j,{})['library']['passages']
            self.assertEqual([v['clip'] for v in chosen], [r['clip'] for r in refs])
            j['index'] = 1
            self.assertFalse(learning.prompts(folder,j,{})['library']['passages'])

    @unittest.skipUnless(chart.muri_available(), 'MiaCode required')
    def test_full_loop_and_retune_preserves_free_style(self):
        loop = fixture.AgentLoop()
        loop.setUp()
        loop.job.update(arrangementVersion=3)  # Resume archived open-direction jobs
        self.addCleanup(loop.doCleanups)
        self.addCleanup(loop.tearDown)
        c.write(loop.folder / 'analysis.json', dict(duration=34,bpm=120))
        arc = [dict(start=1,end=33,cue='歌声',feeling='舒展',body='抬腕',omit='杂音')]
        study = dict(action='rehearse',summary='对照',a=dict(start=1,text='(120){4}1,2,3,4,',exit='收'),
                     b=dict(start=17,text='(120){4}4,3,2,1,',exit='放'))
        def accept(start):
            return dict(fixture.ACCEPT,handoff='放手',anchors=[
                dict(decision=1,bar=n,second=start+(n-1)*2,cue='对照重音') for n in (1,6)])
        one = '(120){4}'+'1,2,3,4,'*8
        two = '{4}'+'4,3,2,1,'*8+'\nE'
        replacement = '(120){4}'+'1,7,2,8,'*8
        loop.answers = [
            dict(fixture.READ,arc=arc), plan(), dict(action='tone',choices=[idea(1),idea(2)]),
            dict(action='design',designs=[design(1),design(2)]), study, fixture.edit(one),
            accept(1),fixture.edit(two),accept(17),dict(action='retone',section=1,summary='重想开头'),
            dict(action='tone',choices=[idea(1,'重新处理起拍')]),dict(action='design',designs=[design(1)]),
            study,fixture.edit(replacement),accept(1),dict(fixture.FINISH,formReview='两段对照',level='13')]
        def measure(state, duration, *, markers=None):
            markers.extend(chart.native_analysis(state['simai'],state['first'],markers=True)['markers'])
            return dict(static=0,dynamic=0,syntax=[])
        with patch.object(c.perception, 'listen',return_value=({'duration':34},[],None)), \
                patch.object(chart,'muri',side_effect=measure):
            result = loop.drive()
        self.assertEqual(result['status'],'complete',result.get('error'))
        self.assertEqual(result['parts'],[replacement,two])
        calls = [x[0] for x in loop.calls]
        self.assertNotIn('vocabulary', calls[1])
        self.assertIn('vocabulary', calls[2])
        self.assertNotIn('menu', calls[2])
        self.assertNotIn('library', calls[3])
        self.assertEqual(calls[10]['requestedSections'],[1])
        self.assertEqual(calls[13]['currentText'],one)
        self.assertEqual(calls[13]['activeSegment']['tone']['idea'],'重新处理起拍')
        self.assertFalse(any('star-led' in x['instruction'] for x in calls))
