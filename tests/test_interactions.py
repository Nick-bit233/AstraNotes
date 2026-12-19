"""Read-only playback and turn lifecycle. All HTTP traffic stays on loopback."""

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
import threading
import time
import unittest
from unittest.mock import patch

import app
from ndua import codex_client, conductor, storage, studio, timeline, turns
from tests.test_conductor import READ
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

    def draft(self, status='paused'):
        job = conductor.new_session('draft-test', 'auto', '全曲', connection='codex')
        job.update(status=status, revision=1, parts=['已保存', ''])
        storage.write(self.folder/'goal.json', job)
        self.enterContext(patch.object(conductor, 'require_tools'))
        self.enterContext(patch.object(conductor.perception, 'listen', return_value=({}, [], None)))
        self.addCleanup(studio.workers.pop, str(self.folder), None)
        return dict(session=job['id'], step=0, engine='llm', connection='codex', codexModel='draft-test')

    def join_draft(self):
        worker = studio.workers[str(self.folder)][0]
        worker.join(5)
        self.assertFalse(worker.is_alive())
        return storage.required(self.folder/'goal.json')

    def test_resume_orphan_and_pause_safely(self):
        args = self.draft('running')
        self.assertEqual(self.client.get('/api/setup').json['projects'][0]['draft'], 'interrupted')
        (self.folder/'pause.request').touch()
        started, finish = threading.Event(), threading.Event()

        def model(*args, **kwargs):
            turns.report('等待测试模型')
            started.set()
            finish.wait(5)
            return READ

        with patch.object(studio.agent, 'complete', side_effect=model) as llm:
            try:
                self.assertEqual(self.post('resume', **args).status_code, 200)
                self.assertTrue(started.wait(3))
                self.assertEqual(self.post('resume', **dict(args,step=1)).status_code,409)
                self.assertEqual(self.post('pause', session='stale').status_code,409)
                self.assertTrue(self.post('pause', **args).json['ok'])
                status = self.client.get('/api/desk/demo/goal').json
                self.assertTrue(status['active'] and status['pausing'] and status['interruptible'])
                self.assertEqual(status['modelProgress'],'等待测试模型')
            finally:
                finish.set()
            job = self.join_draft()
            llm.assert_called_once()
        self.assertEqual((job['stage'], job['status']), ('plan', 'paused'))
        self.assertEqual(job['parts'][0], '已保存')
        self.assertFalse((self.folder/'pause.request').exists())
        self.assertEqual(self.post('resume', **args).status_code,409)
        self.assertEqual(self.client.get('/api/setup').json['projects'][0]['draft'], 'paused')

    def test_interrupt_discards_late_reply_and_resumes_exact_step(self):
        args = self.draft()
        started, finish = threading.Event(), threading.Event()

        def model(*args, **kwargs):
            started.set()
            finish.wait(5)
            return READ

        with patch.object(studio.agent, 'complete', side_effect=model):
            try:
                self.assertEqual(self.post('resume', **args).status_code,200)
                self.assertTrue(started.wait(3))
                self.assertEqual(self.post('pause', interrupt=True, **args).status_code,409)
                args['step'] = 1
                self.assertTrue(self.post('pause', interrupt=True, **args).json['ok'])
            finally:
                finish.set()
            job = self.join_draft()
        self.assertEqual((job['stage'], job['status']), ('understand','paused'))
        self.assertEqual(job['actions'][0]['failure'], 'interrupted')
        self.assertFalse(list((self.folder/'sessions').rglob('*-output.json')))
        with patch.object(studio.agent, 'complete', return_value=READ):
            self.assertEqual(self.post('resume', mode='review', feedback='保留第一段', **args).status_code,200)
            job = self.join_draft()
        self.assertEqual((job['stage'],job['status']), ('plan','review'))
        self.assertEqual(job['feedback'][-1]['note'], '保留第一段')
        self.assertEqual(job['id'], args['session'])
        self.assertEqual(job['parts'], ['已保存', ''])
        self.assertEqual(len(job['actions']), 2)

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

            # A draft request has a separate cancellation scope. Interrupting
            # its HTTP transport must release the lease without applying a reply.
            waiting.clear()
            disconnected.clear()
            args = self.draft()
            job = storage.required(self.folder/'goal.json')
            job.update(connection='api', model='loopback')
            storage.write(self.folder/'goal.json',job)
            args.update(connection='api')
            self.assertEqual(self.post('resume', **args).status_code,200)
            self.assertTrue(waiting.wait(5))
            args['step']=1
            self.assertTrue(self.post('pause', interrupt=True, **args).json['ok'])
            self.assertTrue(disconnected.wait(3))
            job = self.join_draft()
            self.assertEqual(job['status'],'paused')
            self.assertEqual(job['actions'][0]['failure'],'interrupted')
            self.assertFalse(conductor.occupied(self.folder))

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
