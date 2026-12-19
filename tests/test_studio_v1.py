"""Local project creation, musical coordinates and protection of an existing work."""
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import app
from ndua import chart, conductor, positions, studio, storage

SCORE = '(120){4},1/2,34,5h[4:1],\n(60){8}6-2[4:1]*-4[4:2],,C,,7,,8,,E'
META = dict(duration=12, first=1, bpm=100, cuts=[], waveform=[0])
HEADER = {'X-NDUA': '1'}


class Coordinates(unittest.TestCase):
    def setUp(self):
        self.grid = positions.Index(dict(simai=SCORE, first=1, bpm=100), 12)

    def test_judgements_and_tempo(self):
        grid = self.grid
        self.assertEqual(grid.times, [1.5, 1.5, 2, 2, 2.5, 3, 4, 5, 5, 6, 6])
        self.assertEqual(grid.label(3.5), 'B2:1.5')
        self.assertEqual(grid.resolve('2:1.5'), 3.5)
        self.assertEqual(grid.resolve('C1'), 1.5)
        refs = grid.mentions('第 4 combo 与 C7、B2:1.5，比较 Combo 99')
        self.assertEqual(refs['C4']['token'], '4')
        self.assertEqual(refs['C7']['token'], 'C')
        self.assertIn('error', refs['C99'])
        self.assertEqual(grid.window('C1', 'C2'), (1.5, 2))
        self.assertEqual(grid.selection(['C2', 'C2'])['notes'], [[2, 'B1:2', 1, '2']])
        for a, b in [('C0','C1'), ('C2','C1'), ('B1:0','C1'), ('C1','C12'),
                     ('B1:5','B2:2'), ('B1:1','B1:1'), ('B120:1','END')]:
            with self.assertRaises(ValueError):
                grid.window(a, b)

    def test_tempo_directive_after_comma_and_no_head(self):
        text = '(120){4}1,2,(60)\n3,4,5!-1[4:1],,E'
        index = positions.Index(dict(simai=text, first=.25), 10)
        self.assertEqual(index.times, [.25, .75, 1.25, 2.25, 5.25])
        self.assertEqual(index.label(3.25),'B2:1')

    def test_plan_meter_and_partial_score(self):
        plan = dict(segments=[dict(fromBar=1, beats=3, bpm=120, start=1),
                              dict(fromBar=2, beats=4, bpm=60, start=2.5)])
        index = positions.Index(dict(simai='(120){4}1,2,3,',first=1,bpm=120),12,plan)
        self.assertEqual(index.label(2.5),'B2:1')
        self.assertEqual(index.resolve('B2:3'),4.5)
        self.assertEqual(index.label(6.5),'B3:1')
        self.assertEqual(positions.model_action(index, dict(action='listen',start='C1',end='B2:2')),
                         dict(action='listen',start=1,end=3.5))

    def test_reports_use_score_clock_and_retain_raw_measurements(self):
        data = dict(fields='start,end,hand', page=[[1.5, 3.5, 'R']], firstAlerts=[])
        self.assertEqual(self.grid.hand_report(data)['page'][0], ['B1:2', 'B2:1.5', 1.5, 3.5, 'R'])
        report = dict(entries=[dict(occurrence_second=3.5)], log='L2:3 3.5000s test')
        self.grid.diagnostics(report)
        self.assertEqual(report['entries'][0]['position'], 'B2:1.5')
        self.assertEqual(report['log'], 'L2:3 B2:1.5 (3.5000s) test')

    def test_blank_and_unfinished(self):
        for body in ['', '(120){4}bad,,E', '(120){4}1,2,3,4,5[4:1],E']:
            grid = positions.Index(dict(simai=body,first=1,bpm=120),12)
            self.assertEqual(grid.times, [])
            self.assertEqual(grid.resolve('B1:3'),2)


class Workflow(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.enterContext(patch.object(app, 'DATA', self.root))
        self.client = app.app.test_client()
        self.folder = self.root/'demo'
        self.folder.mkdir()
        storage.write(self.folder/'analysis.json', META)
        app.initialize(self.folder, 'song', META)
        self.state = storage.required(self.folder/'project.json')['state']

    def post(self, route, **kw):
        return self.client.post('/api/desk/demo/'+route, json=dict(revision=1, **kw), headers=HEADER)

    def test_import(self):
        raw = ('\ufeff&title=title\n&artist=artist\n&des=alice\n&first=.1\n&first_4=.75\n'
               '&lv_4=10+\n&des_4=bob\n&inote_5=(140){4}1,E\n&inote_4='+SCORE)
        self.assertEqual(chart.import_score(raw, '', '', 'fallback')['difficulty'], 'Master')
        self.assertEqual(chart.import_score(SCORE, '', '1', 'song')['simai'], SCORE)
        with patch.object(app.media, 'convert'), patch.object(app.media,'analyze',return_value=META):
            def upload(slot):
                return self.client.post('/api/import', data={
                    'music':(BytesIO(b'dummy'),'music.wav'),
                    'chart':(BytesIO(raw.encode()),'maidata.txt'), 'slot':slot,
                }, headers=HEADER)
            r = upload('4')
            self.assertEqual(r.status_code,200,r.json)
            doc = storage.required(self.root/r.json['id']/'project.json')['state']
            self.assertEqual(doc, dict(title='title', artist='artist', designer='bob',
                                       difficulty='Expert', level='10+', first=.75, bpm=120, simai=SCORE))
            self.assertEqual(upload('3').status_code,400)
            self.assertEqual(len(list(self.root.iterdir())), 2)

    def test_copy_required_both_modes_and_no_legacy_endpoint(self):
        app.write(self.folder, dict(self.state, simai=SCORE),1)
        self.post('preferences', memory='留白', disabled=['hands'])
        (self.folder/'track.mp3').write_bytes(b'audio')
        before = storage.required(self.folder/'project.json')
        self.assertEqual(self.post('blind',engine='llm').status_code,404)
        self.assertTrue(self.client.get('/api/desk/demo').json['requiresCopy'])
        with patch.object(studio,'launch') as launch, patch.object(conductor,'require_tools'):
            for mode in ('review','auto'):
                self.assertEqual(self.post('start',engine='llm',mode=mode).status_code,409)
                r = self.post('fork',engine='llm',mode=mode,images=True)
                self.assertEqual(r.status_code,200,r.json)
                dest, job, _ = launch.call_args.args
                self.assertEqual(dest.name,r.json['id'])
                self.assertNotEqual(dest,self.folder)
                self.assertEqual(job['mode'],mode)
                self.assertFalse(job['handsEnabled'])
                self.assertEqual(job['feedback'][0]['note'],'留白')
                self.assertEqual((dest/'track.mp3').read_bytes(),b'audio')
                self.assertFalse(storage.required(dest/'project.json')['state']['simai'])
                self.assertEqual(storage.required(self.folder/'project.json'),before)
                self.assertFalse((self.folder/'goal.json').exists())

    def test_start_blank_only(self):
        with patch.object(studio,'launch'), patch.object(conductor,'require_tools'):
            self.assertEqual(self.post('start',engine='llm').json['id'],'demo')
            self.post('turn',prompt='test')
            self.assertEqual(self.post('start',engine='llm').status_code,409)

    def test_chat_citations_are_optional_per_turn(self):
        app.write(self.folder,dict(self.state,simai=SCORE),1)
        with patch.object(studio.agent,'complete',return_value=dict(tool='answer',comment='好')) as model:
            def send(**kwargs):
                r = self.post('turn',engine='llm',prompt='整体看看',**kwargs)
                self.assertEqual(r.status_code,200,r.json)
                return r.json, model.call_args.args[1]

            event, ctx = send()
            self.assertFalse({'at','cursor','selectedBars','selection'} & ctx.keys())
            self.assertFalse({'at','cursor','position','start','end','selection'} & event.keys())
            self.assertEqual(ctx['score'], SCORE)
            event, ctx = send(at=0)
            self.assertEqual(ctx['at'], 0)
            self.assertEqual(event['cursor'],ctx['cursor'])
            self.assertNotIn('selection',ctx)
            self.assertNotIn('selectedBars',ctx)
            self.assertNotIn('position',ctx['history'][0])
            event, ctx = send(selection=['C1','C4'])
            self.assertEqual(ctx['selection']['end'],'C4')
            self.assertNotIn('position',event)
            self.assertNotIn('cursor',ctx)
            self.assertNotIn('at',ctx)
            event, ctx = send()
            self.assertFalse({'at','cursor','selectedBars','selection'} & ctx.keys())
            self.assertEqual(ctx['history'][-1]['selection']['end'],'C4')

    def test_chat_history_and_model_tool(self):
        app.write(self.folder,dict(self.state,simai=SCORE),1)
        with patch.object(studio.agent,'complete',side_effect=[
            dict(tool='answer',comment='已理解'),dict(tool='clip',at='C1',beats=4)
        ]) as model, patch.object(studio.miacode,'preview',return_value=dict(start=1.5,frames=30)) as render:
            self.post('turn',engine='llm',prompt='看这一段',at='B2:1',selection=['C1','C4'])
            r = self.post('turn',engine='llm',prompt='渲染一下')
            self.assertEqual(r.json['position'],'B1:2',r.json)
            ctx = model.call_args.args[1]
            self.assertEqual(ctx['history'][0]['position'],'B2:1')
            self.assertEqual(ctx['history'][0]['selection']['end'],'C4')
            self.assertEqual(render.call_args.args[4:6],(1.5,2.5))
            self.assertEqual(ctx['positions']['combo'],11)
            self.assertNotIn('cursor',r.json)
            self.assertNotIn('position',studio.chat_history(r.json))
            e = self.post('turn',prompt='/clip B2:1.5 2').json
            self.assertFalse(e.get('error'),e)
            self.assertEqual(render.call_args.args[4:6],(3.5,2))
            e = self.post('turn',action='frame',prompt='取当前帧',toolAt=4.25).json
            self.assertEqual(render.call_args.args[4],4.25)
            self.assertNotIn('cursor',e)
            self.assertTrue(self.post('turn',prompt='/frame C100').json['error'])

    def test_draft_prompt(self):
        job = conductor.new_session('mock','auto','goal',connection='api')
        job.update(parts=[SCORE],stage='review')
        with patch.object(studio.agent,'complete',return_value=dict(action='hands',start='C2',end='B2:1')) as llm:
            r = conductor.call_model(self.folder,job,('api','mock',None,True),'review',{})
            self.assertEqual(r['start'],1.5)
            self.assertEqual(r['end'],3)
            self.assertEqual(llm.call_args.args[1]['positions']['combo'],11)
