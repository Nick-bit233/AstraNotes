import unittest
from ndua import chart, configuration, conductor, slide_start, v7


def analyze(t, allow=False):
    raw = chart.native_analysis(t, 0, markers=True)
    assert raw['ok'] and raw['markers']
    events = configuration.events_from(raw['markers'], t, 0)
    return slide_start.inspect(events, [dict(start=0,bar=1),dict(start=2,bar=2)],
                               {'allowCustomSlideStart':allow})


class OneBeat(unittest.TestCase):
    def test_default_and_user_permission(self):
        for grant in [False,True]:
            j=conductor.new_session('test','auto','用户',knowledge='local',allow_custom_slide_start=grant)
            for stage in ['understand','select','compose','critique','final']:
                j['stage']=stage
                role, prompt, ctx=v7.frame(j,'decision[[end]]',{})
                self.assertIn(slide_start.EXCEPTION if grant else slide_start.RULE,prompt)
                if not grant and stage=='critique':
                    self.assertIn('逐轨',prompt)
        self.assertNotIn('waitSeconds##',v7.WRITE)

    @unittest.skipUnless(chart.muri_available(),'MiaCode')
    def test_actual_fast_and_chains(self):
        r=analyze('(120){4}1-4[16:1],,8w4[4:1],,(180){4}2^4-7[8:3],,,,E')
        self.assertEqual(r['tracks'],3)
        self.assertFalse(r['exceptions'])

    @unittest.skipUnless(chart.muri_available(),'MiaCode')
    def test_shared_head_and_implicit_bpm(self):
        r=analyze('(120){4}8^5[4:1]*-3[0.75##0.25],,,,1-5[240#8:1],,,,E')
        self.assertEqual(r['tracks'],3)
        self.assertEqual([e['beats'] for e in r['exceptions']],[1.5,.5])
        self.assertEqual([e['bar'] for e in r['exceptions']],[1,2])
        self.assertEqual(len(slide_start.failures(r)),2)

    @unittest.skipUnless(chart.muri_available(),'MiaCode')
    def test_permission_is_explicit(self):
        t='(202){4}7-4[0.1485##0.1485],,,,E'
        self.assertTrue(slide_start.failures(analyze(t)))
        a=analyze(t,True)
        self.assertFalse(slide_start.failures(a))
        self.assertEqual(len(a['exceptions']),1)

    def test_target_speed(self):
        row={'events':[dict(t=0,move=.2,end=.3,bpm=300)]}
        self.assertFalse(slide_start.compatible(row,{},160))
        self.assertTrue(slide_start.compatible(row,{},300))
        self.assertTrue(slide_start.compatible(row,{'allowCustomSlideStart':True},160))
