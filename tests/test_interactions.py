"""Read-only playback and turn lifecycle. All HTTP traffic stays on loopback."""

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
import threading
import time
import unittest
from unittest.mock import patch

import app
from ndua import codex_client, storage, studio, timeline, turns
from tests.test_studio_v1 import HEADER, META


class Interactive(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch.object(app, 'DATA', root))
        self.client = app.app.test_client()
        self.folder = root/'demo'
        self.folder.mkdir()
        storage.write(self.folder/'analysis.json', META)
        app.initialize(self.folder, 'temp', META)
        self.addCleanup(studio.latest_turn.pop, self.folder, None)

    def post(self, action, **kwargs):
        return self.client.post('/api/desk/demo/'+action, json={'revision': 1, **kwargs}, headers=HEADER)

    def test_blank_preview_does_not_render_or_write(self):
        with patch.object(studio.miacode, 'preview') as render:
            self.assertEqual(self.post('timeline').json, dict(notes=[], paths={}))
            self.assertEqual(self.post('timeline', revision=0).status_code, 409)
            self.assertEqual(self.post('timeline', candidate='f'*32).status_code, 409)
            render.assert_not_called()
        self.assertFalse((self.folder/'studio.json').exists())
        self.assertFalse((self.folder/'renders').exists())

    @unittest.skipUnless(timeline.EXE.is_file(), 'requires the native timeline helper')
    def test_native_markers_and_clock(self):
        data = timeline.build('(120){4}1b/2x,2h[4:1],3-7[4:1],C,4w8[4:1],E', .1)
        tap, ex, hold, slide, touch, wifi = data['notes']
        self.assertTrue(tap['brk'] and tap['each'] and ex['ex'])
        self.assertAlmostEqual(hold['end'], 1.1)
        self.assertAlmostEqual(slide['segments'][0][1], 1.6)
        self.assertEqual(touch['point'], [0, 0])
        self.assertEqual(len(data['paths'][wifi['segments'][0][0]]), 3)
        self.assertAlmostEqual(wifi['end'], 3.1)

    def test_cancel_closes_waiting_http_connection(self):
        waiting, disconnected = threading.Event(), threading.Event()

        class Pending(BaseHTTPRequestHandler):
            def do_POST(self):
                self.rfile.read(int(self.headers['Content-Length']))
                self.connection.settimeout(8)
                waiting.set()
                try:
                    if not self.connection.recv(1):
                        disconnected.set()
                except ConnectionResetError:
                    disconnected.set()

        server = self.enterContext(ThreadingHTTPServer(('127.0.0.1', 0), Pending))
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.shutdown)
        cfg = (f'http://127.0.0.1:{server.server_port}/v1', 'loopback', None, True)
        with patch.object(studio.agent, 'settings', return_value=cfg):
            result = self.post('turn', background=True, engine='llm', prompt='test').json
            self.assertTrue(waiting.wait(5))
            key = result['id']
            self.assertEqual(self.post('turn', background=True).status_code, 409)
            self.assertEqual(self.post('turn-stop', turn='wrong').status_code, 404)
            status = self.client.get('/api/desk/demo').json['activeTurn']
            self.assertEqual(status['id'], key)
            self.assertIn('等待模型回复', status['steps'][-1]['label'])
            self.assertEqual(self.post('turn-stop', turn=key).json['status'], 'cancelled')
            self.assertTrue(disconnected.wait(3))
            self.assertEqual(studio.workspace(self.folder)['events'], [])
            self.assertFalse((self.folder/'proposals').exists())
            self.assertEqual(self.post('turn', prompt='retry').status_code, 200)

    def test_stop_after_commit_keeps_result(self):
        result = self.post('turn', background=True, prompt='test').json
        deadline = time.monotonic()+3
        while result['status'] == 'running' and time.monotonic() < deadline:
            time.sleep(.01)
            result = self.post('turn-status', turn=result['id']).json
        self.assertEqual(result['status'], 'done')
        stopped = self.post('turn-stop', turn=result['id']).json
        self.assertEqual(stopped['status'], 'done')
        self.assertEqual(stopped['event']['id'], studio.workspace(self.folder)['events'][0]['id'])

    def test_codex_notifications_expose_only_progress(self):
        job = turns.Turn(threading.RLock(), threading.Lock(), '', 0)
        token = turns.current.set(job)
        self.addCleanup(turns.current.reset, token)
        client = codex_client.Server(2)
        client.messages.put(dict(method='item/started', params=dict(item=dict(type='reasoning', text='private'))))
        client.messages.put(dict(method='item/agentMessage/delta', params=dict(delta='raw')))
        client.receive()
        client.receive()
        self.assertEqual(job.chars, 3)
        self.assertNotIn('private', str(job.snapshot()))
        self.assertNotIn('raw', str(job.snapshot()))
        client.messages.put(dict(method='item/started', params=dict(item=dict(type='mcpToolCall'))))
        with self.assertRaisesRegex(ValueError, 'mcpToolCall'):
            client.receive()
