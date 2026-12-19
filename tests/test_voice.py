import math
import tempfile
import unittest
import wave
from pathlib import Path
from unittest.mock import patch

import numpy as np
from ndua import conductor, sampling, voice
from ndua.storage import required


def segs():
    return [dict(fromBar=1,toBar=16,start=0,end=32,bpm=120,barCount=16,
                 beats=4,barSeconds=2,audioEnd=32,meter='4/4',
                 allocation=dict(windows=[],mixed=0,lead=0))]


def cue(bar=1,name='女声主唱',stem='vocals',beat=1,exception=''):
    return dict(bar=bar,name=name,stem=stem,beat=beat,reason='前句已完结，新主奏进入并持续承担旋律',exception=exception)


class SingleSource(unittest.TestCase):
    def test_timeline_checks(self):
        first=cue()
        second=cue(9,'电吉他','other')
        valid=voice.validate(segs(),[first,second])
        self.assertEqual(voice.at(valid,15.999)['stem'],'vocals')
        self.assertEqual(voice.at(valid,16)['name'],'电吉他')
        self.assertEqual(voice.validate(segs(),[cue(1,'钢琴和弦','other')])[0]['name'],'钢琴和弦')
        for bad in [[cue(2)], [first,cue(9,'女声','vocals')], [first,cue(9,'鼓+吉他','drums')],
                    [cue(1,'鼓和吉他','other')],
                    [first,cue(9,'伴奏','other')],[first,cue(2,'钢琴','other')],
                    [first,dict(second,reason='更好')],[first,dict(second,beat=2)],
                    [first,dict(second,beat=5)],[first,dict(second,bar=16)]]:
            with self.assertRaises(ValueError):
                voice.validate(segs(),bad)

    def test_midbar_requires_reason_and_spacing(self):
        why='声部在这个切口戛然而止，没有延续到下一拍'
        changes=[cue(),cue(5,'钢琴','other',2.5,why)]
        v=voice.validate(segs(),changes)
        self.assertEqual(v[1]['start'],8.75)
        self.assertEqual(voice.at(v,8.749)['name'],'女声主唱')
        self.assertEqual(voice.at(v,8.75)['name'],'钢琴')
        with self.assertRaises(ValueError):
            voice.validate(segs(),changes+[cue(9,'鼓','drums',3,why)])

    def test_one_source_at_each_sample_and_silence(self):
        with tempfile.TemporaryDirectory() as d:
            d=Path(d)
            for name,loud in [('vocals',.2),('other',-.4)]:
                x=np.ones(32*16000)*loud
                x[16000:32000]=0
                with wave.open(str(d/(name+'.wav')),'wb') as f:
                    f.setparams((1,2,16000,0,'NONE',''))
                    f.writeframes((x*32767).astype('<i2').tobytes())
            v=voice.validate(segs(),[cue(),cue(9,'钢琴','other')])
            with patch('ndua.voice.stems.track',side_effect=lambda folder,stem:d/(stem+'.wav')):
                y=voice.render(d,v,15,17)
                self.assertAlmostEqual(float(y[1000]),.2,3)
                self.assertAlmostEqual(float(y[-1000]),-.4,3)
                self.assertEqual(voice.silence(d,dict(stems=True,voicePlan=v),segs()[0],
                                 dict(bars=[[4,0,1,2,3]])),[[1,2],[1,3]])

    def test_review_respects_silence_and_sampling_stop(self):
        with tempfile.TemporaryDirectory() as dst:
            d=Path(dst)
            j=conductor.new_session('mock','auto','只采音',knowledge='local',arrangement_version=8)
            j.update(parts=[''],plan=dict(segments=segs()),timingOnly=True,
                     budget=dict(pressure=dict(low=3,high=20,
                         limits=dict(continuousMax=20,lightMin=0,highMax=80))))
            j.pop('listeningVersion',None)  # archived single-voice protocol
            sampling.init(j)
            self.assertEqual(j['stage'],'voice_plan')
            voice.decide(d,j,dict(action='voice_plan',changes=[cue()]))
            proposal=dict(action='sample',bars=[[4,0,2] for _ in range(16)],summary='起音',rhythm='两拍',peaks=[])
            voice.decide(d,j,proposal)
            self.assertEqual(j['stage'],'voice_check')
            with self.assertRaises(ValueError):
                voice.decide(d,j,dict(action='voice_check',summary='删除',remove=[[1,1]]))
            j['silentPoints']=[[1,0]]
            with self.assertRaises(ValueError):
                voice.decide(d,j,dict(action='voice_check',summary='通过',remove=[]))
            voice.decide(d,j,dict(action='voice_check',summary='删除',remove=[[1,0]]))
            self.assertEqual(j['stage'],'sample_review')
            voice.decide(d,j,dict(action='lock',summary='通过'))
            self.assertEqual(j['stage'],'sample_done')
            self.assertFalse(any(j['parts']))
            locked=required(d/'sessions'/j['id']/'sampling.json')
            self.assertEqual(locked['points'],31)
            self.assertEqual(len(locked['voices']),1)
            self.assertFalse((d/'sessions'/j['id']/'composition').exists())


    def test_drum_observation_before_plan(self):
        j=conductor.new_session('mock','auto','只采音',knowledge='local',arrangement_version=8,separate=True)
        j.update(plan=dict(segments=segs()),parts=[''],timingOnly=True)
        j.pop('listeningVersion',None)  # archived single-voice protocol
        sampling.init(j)
        self.assertEqual(j['stage'],'drum_listen')
        with self.assertRaises(ValueError):
            voice.decide(None,j,dict(action='drum_listen',drums=[]))
        voice.decide(None,j,dict(action='drum_listen',drums=['底鼓起句，军鼓接管']))
        self.assertEqual(j['stage'],'voice_plan')
        with self.assertRaises(ValueError):
            voice.decide(None,j,dict(action='voice_plan',changes=[cue(1,'鼓组','drums')],phrasing=['起伏']))
        picks=[cue(1,'底鼓','drums'),cue(9,'军鼓','drums')]
        with self.assertRaises(ValueError):
            voice.decide(None,j,dict(action='voice_plan',changes=picks))
        voice.decide(None,j,dict(action='voice_plan',changes=picks,phrasing=['主奏退出，鼓音推进']))
        self.assertEqual(j['stage'],'sample')
        self.assertEqual([r['name'] for r in j['voicePlan']],['底鼓','军鼓'])

    def test_routing_is_whole_phrase_only(self):
        j=dict(plan=dict(segments=segs()),stage='voice_plan',sampling={},drumNotes=['鼓渐弱'])
        voice.decide(None,j,dict(action='voice_plan',changes=[cue(1,'主奏合成器','other'),cue(9,'底鼓','drums')],
                                 phrasing=['主奏后半退场，底鼓接管']))
        self.assertEqual(j['stage'],'voice_route')
        swap=dict(id=1,stem='vocals',reason='合成主音保留更完整')
        with self.assertRaises(ValueError):
            voice.decide(None,j,dict(action='route',changes=[swap,dict(swap,id=2)]))
        self.assertEqual(j['voicePlan'][0]['stem'],'other')
        voice.decide(None,j,dict(action='route',changes=[swap]))
        self.assertEqual(j['stage'],'sample')
        self.assertEqual(j['voicePlan'][0]['stem'],'vocals')
        self.assertEqual(j['voicePlan'][0]['name'],'主奏合成器')
        self.assertEqual(j['voicePlan'][0]['end'],16)
        self.assertEqual(j['sampling']['voices'],j['voicePlan'])

    def test_recover_syncopation_and_reject_unheard_additions(self):
        j=conductor.new_session('mock','auto','只采音',knowledge='local',arrangement_version=8)
        j.update(parts=['',''],plan=dict(segments=segs()*2))
        j.pop('listeningVersion',None)  # archived single-voice protocol
        sampling.init(j)
        voice.decide(None,j,dict(action='voice_plan',changes=[cue()]))
        voice.decide(None,j,dict(action='sample',bars=[[8,0,2,4,6] for _ in range(16)],summary='主唱',rhythm='先听',peaks=[]))
        def check(add):
            voice.decide(None,j,dict(action='voice_check',summary='改为提前起唱',remove=[[2,0]],add=add))
        for bad in ([[1,6]],[[2,0]],[[1,7],[1,7]],[[1,8]],[[0,3]],[[1,1.5]],[[17,1]]):
            with self.assertRaises(ValueError):
                check(bad)
        with patch('ndua.voice.silence',return_value=[[1,7]]),self.assertRaises(ValueError):
            check([[1,7]])
        check([[1,7]])
        row=j['sampling']['sections'][0]
        self.assertEqual(row['bars'][:2],[[8,0,2,4,6,7],[8,2,4,6]])
        self.assertEqual(row['added'],[[1,7]])
        self.assertEqual(row['removed'],[[2,0]])
        self.assertEqual(j['index'],1)
        self.assertEqual(j['stage'],'sample')
