"""Regression tests for paid API transport. All replies and audio are synthetic."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from ndua import agent, conductor


class ContextTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.cfg = ('https://api.tensoris.ai/v1', 'claude-fable-5-2-official', 'dummy', True)
        self.job = conductor.new_session(self.cfg[1], 'auto', 'isolated test', connection='api')
        self.payload = {'media': {'window': [12, 18]}, 'opaque': 'unchanged'}

    def fake(self, finish='stop', content='{"action":"listen","summary":"ok"}', http=200):
        response = Mock(status_code=http)
        response.json.return_value = dict(
            model=self.cfg[1],
            usage={'total_tokens': 5},
            choices=[dict(finish_reason=finish, message={'content': content})],
        )
        return response

    def run_turn(self):
        return conductor.call_model(self.root, self.job, self.cfg, 'perception', self.payload)

    def test_limit_then_success(self):
        self.cfg = ('https://test.invalid/v1', 'mock', 'dummy', True)
        self.job['model'] = 'mock'
        with patch.object(
            agent.requests,
            'post',
            side_effect=[self.fake('length', '{"action":"incomplete"}'), self.fake()],
        ) as post:
            ans = self.run_turn()
        self.assertEqual(ans['action'], 'listen')
        self.assertEqual(
            [x.kwargs['json']['max_tokens'] for x in post.call_args_list], [8192, 24576]
        )
        path = self.root / 'sessions' / self.job['id'] / 'turns'
        self.assertFalse((path / '001-output.json').exists())
        self.assertTrue((path / '002-output.json').is_file())
        self.assertEqual(self.job['actions'][0]['receipt']['finish'], 'length')
        self.assertEqual(self.job['versions'], [])
        self.assertEqual(self.job['parts'], [])
        self.assertNotIn('dummy', str(self.job))
        with patch.object(agent.requests, 'post', return_value=self.fake()) as req:
            self.run_turn()
        self.assertEqual(req.call_args.kwargs['json']['max_tokens'], 24576)

    def test_invalid_response_is_bounded(self):
        self.cfg = ('https://test.invalid/v1', 'mock', 'dummy', True)
        self.job['model'] = 'mock'
        for finish in ('length', 'stop'):
            with self.subTest(finish=finish):
                with patch.object(
                    agent.requests, 'post', return_value=self.fake(finish, '{broken')
                ) as post:
                    with self.assertRaises(ValueError):
                        self.run_turn()
                    self.assertLessEqual(post.call_count, 2)
        self.assertEqual(self.job['parts'], [])

    def test_never_repeat_http_failure(self):
        for status in [400, 401, 402, 429, 500]:
            with patch.object(agent.requests, 'post', return_value=self.fake(http=status)) as post:
                with self.assertRaises(ValueError):
                    self.run_turn()
                self.assertEqual(post.call_count, 1)

    def test_spectrum_has_provenance(self):
        with patch.object(agent.requests, 'post', return_value=self.fake()) as req, patch.object(
            conductor.perception, 'spectrum', return_value='data:image/png;base64,ZmFrZQ=='
        ) as vis:
            conductor.call_model(
                self.root,
                self.job,
                self.cfg,
                'study',
                self.payload,
                ['data:image/png;base64,YWJj'],
                audio='data:audio/wav;base64,AAAA',
            )
        content = req.call_args.kwargs['json']['messages'][1]['content']
        self.assertEqual([x['type'] for x in content], ['text', 'image_url', 'image_url'])
        self.assertEqual(json.loads(content[0]['text'])['audioObservation']['start'], 12)
        self.assertEqual(vis.call_args.args[1], 12)
        self.assertFalse(self.job['actions'][0]['receipt']['audio'])
        self.assertNotIn('audioObservation', self.payload)

    def test_wrong_preroll_is_not_reused(self):
        from ndua import miacode as mc

        (self.root / 'pv.mp4').touch()
        old = self.root / 'renders' / 'old'
        old.mkdir(parents=True)
        (old / 'source.mp4').write_bytes(b'temp')
        idx = dict(
            media=mc.media_key(self.root),
            slot=5,
            text='test',
            start=60,
            count=400,
            lead=45,
            bytes=4,
        )
        conductor.write(old / 'index.json', idx)

        def render(folder, work, raw, slot, start, count):
            self.assertEqual(start, 0)
            (work / 'source.mp4').write_bytes(b'new')
            return dict(start=start, count=count, lead=60, notes=1)

        with patch.object(mc, 'available', return_value=True), patch.object(
            mc, 'render_source', side_effect=render
        ) as native, patch.object(mc.chart, 'maidata', return_value='test'), patch.object(
            mc.chart, 'safe'
        ), patch.object(
            mc, 'extract', return_value=(Path('temp.png'), False)
        ):
            result = mc.preview(
                self.root, {'duration': 50}, {'difficulty': 'Master', 'simai': 'input'}, 'frame', 8
            )
            self.assertNotEqual(result['take'], 'old')
            self.assertEqual(native.call_count, 1)
            repeat = mc.preview(
                self.root, {'duration': 50}, {'difficulty': 'Master', 'simai': 'input'}, 'frame', 8
            )
            self.assertEqual(repeat['take'], result['take'])
            self.assertEqual(native.call_count, 1)

    def test_timelines_report_motion_verbatim(self):
        from ndua.chart import movement_times

        self.assertEqual(
            movement_times('7-3[3:2]', 175, 7.5429), [[7.5429, '7-3[3:2]', 7.885757, 8.800043]]
        )
        self.assertEqual(movement_times('3h[8:3]', 120, 2), [[2, '3h[8:3]', 2, 2.75]])
        self.assertEqual(
            movement_times('1-4[0.25##0.75]', 120, 2), [[2, '1-4[0.25##0.75]', 2.25, 3]]
        )
        self.assertIsNone(movement_times('1-4[0:3]', 120, 2))

    def test_original_and_mix_visual_context(self):
        data = {'renderEvidence': {'clipStart': 10.5, 'duration': 8.0, 'audioIsRenderedMix': True}}
        with patch.object(agent.requests, 'post', return_value=self.fake()) as req, patch.object(
            conductor.perception, 'wav', return_value='original'
        ) as source, patch.object(
            conductor.perception, 'spectrum', side_effect=['origin.png', 'mix.png']
        ) as images:
            conductor.call_model(
                self.root, self.job, self.cfg, 'check', data, ['frames.png'], audio='mix'
            )
        source.assert_called_once_with(self.root, 10.5, 8)
        self.assertEqual(
            [args.args[:2] for args in images.call_args_list], [('original', 10.5), ('mix', 10.5)]
        )
        content = req.call_args.kwargs['json']['messages'][1]['content']
        self.assertEqual(
            [part['image_url']['url'] for part in content[1:]],
            ['frames.png', 'origin.png', 'mix.png'],
        )

    def test_missing_hold_marker_cannot_pass_auto_review(self):
        from ndua import chart

        body = '(120){4}1,4[1:1],4h[1:1],2-4[8:1],C,\nE'
        state = dict(simai=body, first=0)
        with patch.object(chart, 'muri', return_value={}) as checker:
            report = chart.check(state, 6)
            checker.assert_not_called()
            self.assertIn('4[1:1]', report['errors'][0])
            self.assertEqual(len(report['movements']), 2)

    def test_ui_and_worker_share_retryable_snapshots(self):
        from ndua import storage, studio

        path = self.root / 'goal.json'
        self.assertIsNone(studio.read(path))
        conductor.write(path, {'stage': 'review'})
        with patch.object(Path, 'read_text', side_effect=[PermissionError(), '{"stage":"done"}']):
            self.assertEqual(studio.read(path)['stage'], 'done')
        with patch.object(Path, 'read_text', side_effect=PermissionError()) as fetch, patch.object(
            storage.time, 'sleep'
        ):
            with self.assertRaises(PermissionError):
                conductor.read(path, {})
            self.assertEqual(fetch.call_count, 6)
        with patch.object(Path, 'read_text', return_value='{broken'):
            with self.assertRaises(json.JSONDecodeError):
                studio.read(path)
        self.assertEqual(studio.read(path)['stage'], 'review')

    def test_context_focus_keeps_score_and_supports_expansion(self):
        self.cfg = ('https://test.invalid/v1', 'mock', 'dummy', True)
        self.job['model'] = 'mock'
        self.job['stage'] = 'review'
        self.job['actions'].append(dict(receipt={'finish': 'length'}))
        material = {
            'scoreSoFar': 'exact original text',
            'checks': {'errors': ['test']},
            'understanding': {'observations': 'large', 'summary': 'short'},
            'plan': {'segments': [{'intent': str(i), 'start': i} for i in range(5)]},
            'segmentIndex': 3,
            'currentText': 'keep',
            'earlierPublicDecisions': ['a', 'b', 'c'],
        }
        with patch.object(agent.requests, 'post', return_value=self.fake()) as post:
            for full in [False, True]:
                self.job['fullContext'] = full
                conductor.call_model(self.root, self.job, self.cfg, 'review', material)
                sent = post.call_args.kwargs['json']
                req = json.loads(sent['messages'][1]['content'])
                self.assertEqual(req['scoreSoFar'], material['scoreSoFar'])
                self.assertEqual(req['currentText'], material['currentText'])
                self.assertEqual(req['checks'], material['checks'])
                self.assertIn('intent', req['plan']['segments'][1])
                self.assertEqual('intent' in req['plan']['segments'][0], full)
                self.assertNotIn('reasoning_effort', sent)
                self.assertEqual('observations' in req['understanding'], full)
        self.assertIn('observations', material['understanding'])

    def test_messages_recovery_after_repeated_truncation(self):
        self.job['stage'] = 'write'
        self.job['actions'] = [dict(receipt={'finish': 'length'}) for _ in range(2)]
        native = Mock(status_code=200)
        native.json.return_value = {
            'model': self.cfg[1],
            'stop_reason': 'end_turn',
            'usage': {'input_tokens': 200, 'output_tokens': 100},
            'content': [
                {'type': 'thinking', 'thinking': 'private-only'},
                {'type': 'text', 'text': '{"action":"listen","summary":"ok"}'},
            ],
        }
        with patch.object(agent.requests, 'post', return_value=native) as post:
            response = conductor.call_model(
                self.root, self.job, self.cfg, 'study', self.payload, ['data:image/png;base64,QQ==']
            )
            self.assertEqual(response['action'], 'listen')
            self.assertEqual(post.call_count, 1)
            self.assertEqual(post.call_args.args[0], self.cfg[0] + '/messages')
            req = post.call_args.kwargs['json']
            self.assertEqual(req['model'], self.cfg[1])
            self.assertEqual(req['output_config']['effort'], 'low')
            self.assertEqual(req['messages'][0]['content'][1]['source']['data'], 'QQ==')
            self.assertEqual(self.job['actions'][-1]['receipt']['usage']['total_tokens'], 300)
            self.assertNotIn('private-only', str(response))
            self.assertNotIn('private-only', str(self.job))

    def test_messages_does_not_switch_models(self):
        native = Mock(status_code=200)
        native.json.return_value = {'model': 'other', 'stop_reason': 'end_turn', 'content': []}
        with patch.object(agent.requests, 'post', return_value=native) as post:
            with self.assertRaisesRegex(ValueError, '标识'):
                agent.complete('role', {}, config=self.cfg, native=True)
            self.assertEqual(post.call_count, 1)

    def test_chat_rejects_mismatched_model_before_using_text(self):
        wrong = self.fake()
        wrong.json.return_value['model'] = 'different'
        with patch.object(agent.requests, 'post', return_value=wrong) as post:
            with self.assertRaisesRegex(ValueError, '标识'):
                self.run_turn()
            self.assertEqual(post.call_count, 1)
            self.assertEqual(self.job['parts'], [])

    def test_first_truncation_switches_same_model_and_host(self):
        native = Mock(status_code=200)
        native.json.return_value = dict(
            model=self.cfg[1],
            stop_reason='end_turn',
            usage={'input_tokens': 44, 'output_tokens': 4},
            content=[dict(type='text', text='{"action":"listen"}')],
        )
        with patch.object(
            agent.requests, 'post', side_effect=[self.fake('length'), native]
        ) as post:
            self.assertEqual(self.run_turn()['action'], 'listen')
            self.assertEqual(
                [call.args[0] for call in post.call_args_list],
                [self.cfg[0] + '/chat/completions', self.cfg[0] + '/messages'],
            )
            self.assertEqual(post.call_count, 2)

    def test_revision_context_only_current_section_and_session(self):
        self.job.update(index=1, parts=['first', 'current'], actions=[])
        d = self.root / 'sessions' / self.job['id'] / 'turns'
        d.mkdir(parents=True)
        for i, section, text, error in [
            (1, 1, 'do not show', 0),
            (2, 2, 'clean', 0),
            (3, 2, 'invalid', 1),
            (4, 2, 'current', 0),
        ]:
            self.job['actions'].append({'id': i, 'stage': 'review', 'action': 'write'})
            conductor.write(
                d / f'{i:03}-input.json',
                dict(
                    payload=dict(
                        currentText=text,
                        segmentIndex=section,
                        checks=dict(errors=[], muri=dict(static=error, dynamic=0)),
                        renderEvidence={'count': 2},
                    )
                ),
            )
            conductor.write(d / f'{i:03}-output.json', dict(summary='test'))
        old = conductor.revision_context(self.root, self.job)
        self.assertEqual(old['lastDifferentCleanText'], {'reviewTurn': 2, 'text': 'clean'})
        self.assertEqual([t['turn'] for t in old['previousChecks']], [2, 3, 4])
        self.assertEqual(self.job['parts'][1], 'current')
