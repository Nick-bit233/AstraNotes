"""Sketch scope, image ordering and multi-tool interactive turns."""
import base64
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from PIL import Image

import app
from ndua import agent, chart, positions, sketches, storage, studio
from tests.test_studio_v1 import HEADER, META


def png(color):
    data = BytesIO()
    Image.new('RGB', (32, 32), color).save(data, 'PNG')
    return sketches.PREFIX + base64.b64encode(data.getvalue()).decode()


class Sketches(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch.object(app, 'DATA', root))
        self.folder = root/'demo'
        self.folder.mkdir()
        self.client = app.app.test_client()
        self.meta = dict(META, bpm=120, duration=24)
        storage.write(self.folder/'analysis.json', self.meta)
        app.initialize(self.folder, 'test', self.meta)
        self.state = storage.required(self.folder/'project.json')['state']
        self.row = dict(bar=1, image=png('cyan'))
        self.enterContext(patch.object(agent, 'settings', return_value=('mock', 'test', None, True)))
        self.llm = self.enterContext(patch.object(agent, 'complete'))
        self.enterContext(patch.object(chart, 'muri', return_value=dict(syntax=[], log='OK')))

    def turn(self, **kwargs):
        data = dict(revision=1, engine='llm', sketches=[self.row])
        data.update(kwargs)
        res = self.client.post('/api/desk/demo/turn', json=data, headers=HEADER)
        self.assertEqual(res.status_code, 200, res.json)
        return res.json

    def test_meter_changes_and_partial_last_bar(self):
        # 3/4, then 5/4 with a tempo change halfway through B2.
        state = dict(self.state, simai='(120){8}1,'+','*10+'(60)2,E')
        plan = dict(segments=[dict(fromBar=1, beats=3, start=1, bpm=120),
                              dict(fromBar=2, beats=5, start=2.5, bpm=120)])
        grid = positions.Index(state, 7, plan)
        rows = [dict(self.row, span=.5, half=1), dict(self.row, bar=2, span=.5),
                dict(self.row, span=2), dict(self.row, bar=3)]
        captions, images = sketches.prepare(rows, grid)
        self.assertEqual([r['start'] for r in captions], ['B1:2.5','B2:1','B1:1','B3:1'])
        self.assertEqual([r['end'] for r in captions], ['B2:1','B2:3.5','B3:1','曲末'])
        self.assertEqual(len(images), 4)
        with self.assertRaisesRegex(ValueError, '曲末'):
            sketches.prepare([dict(self.row, bar=3, span=.5, half=1)], grid)

    def test_reject_invalid_batches_before_calling_model(self):
        for bad in ([], [self.row]*11, {}, [None], [dict(self.row, bar=True)],
                    [dict(self.row, start='B4:1')], [dict(self.row, bar=0)],
                    [dict(self.row, span=2, bar=12)], [dict(self.row, half=1)],
                    [dict(self.row, span=1.5)], [dict(self.row, description='x'*501)],
                    [dict(self.row, image='https://example.invalid/p.png')],
                    [dict(self.row, image=sketches.PREFIX+'YXNk')]):
            with self.subTest(bad=str(bad)[:60]):
                self.assertTrue(self.turn(sketches=bad)['error'])
        for values in (dict(engine='local'), dict(action='frame'), dict(simai='(120){4}1,E')):
            self.assertTrue(self.turn(**values)['error'])
        self.llm.assert_not_called()
        self.assertNotIn('base64', str(studio.workspace(self.folder)))

    def test_ten_images_keep_order_across_tools_and_do_not_enter_history(self):
        rows = [dict(bar=i, description=f'轨迹 {i}', image=png((i, 1, 2))) for i in range(1, 11)]
        self.llm.side_effect = [dict(tool='search', query='test'), dict(tool='review'),
                                dict(tool='rewrite', text='(120){4}7,8,E', comment='完成')]
        event = self.turn(sketches=rows)
        self.assertIn('proposal', event, event)
        for i, call in enumerate(self.llm.call_args_list):
            role, ctx, _, images = call.args
            self.assertIn('动作轨迹', role)
            self.assertEqual([r['image'] for r in rows], images)
            self.assertEqual([r['image'] for r in ctx['sketches']], list(range(1,11)))
            self.assertEqual(ctx['sketches'][-1]['description'], '轨迹 10')
            self.assertEqual(ctx['sketches'][-1]['start'], 'B10:1')
            self.assertEqual([x['tool'] for x in ctx['toolResults']], ['search','review'][:i])
            self.assertIn('hands', ctx['allowed'])
        self.assertNotIn('base64', str(studio.workspace(self.folder)))
        self.assertNotIn('base64', str(event))
        self.assertEqual(studio.chat_history(event)['sketchRanges'][-1], ['B10:1','B11:1'])
        self.assertEqual(self.state, storage.required(self.folder/'project.json')['state'])

    def test_non_contiguous_edit_preserves_gap_and_end(self):
        source = '(120){4}1,2,3,4,5,6,7,8,1,2,3,4,E'
        app.write(self.folder, dict(self.state, simai=source), 1)
        rows = [dict(self.row, span=.5, half=1), dict(self.row, bar=3, span=.5)]
        good = '(120){4}1,2,8,7,5,6,7,8,4,3,3,4,E'
        for text in (good.replace('5,6','1,6'), good.replace('3,4,E','6,4,E'),
                     good.replace('120','150'), '(120){4}8,7,E'):
            self.llm.return_value = dict(tool='rewrite', text=text)
            event = self.turn(sketches=rows)
            self.assertTrue(event['error'], event)
            self.assertNotIn('proposal', event)
        self.assertFalse((self.folder/'proposals').exists())
        self.llm.return_value = dict(tool='rewrite', text=good)
        event = self.turn(sketches=rows)
        self.assertIn('proposal', event, event)
        self.assertEqual(event['position'], 'B1:3')
        self.assertEqual(storage.required(self.folder/'project.json')['state']['simai'], source)

    def test_render_consent_separate_from_user_drawings(self):
        path = self.folder/'renders'/'take'
        path.mkdir(parents=True)
        (path/'frame.png').write_bytes(b'frame-content')
        result = dict(start=1, frames=1, fps=60, take='take', file='frame.png')
        for vision in (False, True):
            self.llm.side_effect = [dict(tool='frame', at='B1:1'),
                                    dict(tool='rewrite', text='(120){4}1,E')]
            with patch.object(studio.miacode, 'preview', return_value=result):
                self.assertIn('proposal', self.turn(vision=vision))
            images = self.llm.call_args.args[3]
            self.assertEqual(len(images), 1 + int(vision))
            self.assertEqual(images[0], self.row['image'])
        self.assertNotIn('base64', str(studio.workspace(self.folder)))

    def test_disabled_tool_and_step_limit(self):
        storage.write(self.folder/'studio.json', dict(memory='', events=[], disabled=['hands']))
        self.llm.return_value = dict(tool='hands')
        with patch.object(studio.hands, 'simulate') as simulate:
            self.assertTrue(self.turn()['error'])
            simulate.assert_not_called()
        self.assertNotIn('hands', self.llm.call_args.args[1]['allowed'])
        self.llm.reset_mock()
        self.llm.return_value = dict(tool='search')
        self.assertIn('上限', self.turn()['reply'])
        self.assertEqual(self.llm.call_count, studio.MAX_CHAT_TOOLS + 1)
        storage.write(self.folder/'studio.json', dict(memory='', events=[], disabled=['rewrite']))
        self.llm.reset_mock()
        self.assertTrue(self.turn()['error'])
        self.llm.assert_not_called()

    def test_ordinary_edit_also_supports_tools_and_recovery(self):
        for action in ('auto', 'rewrite'):
            self.llm.side_effect = [dict(tool='hands', start='B99:1', end='B100:1'),
                                    dict(tool='search', query='test'),
                                    dict(tool='rewrite', text='(120){4}7,8,E', comment='已修改')]
            res = self.client.post('/api/desk/demo/turn', headers=HEADER, json=dict(
                revision=1, engine='llm', prompt='改编开头', action=action))
            self.assertIn('proposal', res.json)
            ctx = self.llm.call_args.args[1]
            self.assertIn('error', ctx['toolResults'][0])
            self.assertEqual(ctx['toolResults'][1]['results'], [])
            self.assertNotIn('sketches', ctx)
