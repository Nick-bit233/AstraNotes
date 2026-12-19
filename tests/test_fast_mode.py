"""Verify that Fast opt-in reaches the Codex thread and the turn."""

import unittest
from unittest.mock import patch
from ndua import codex_client as cc, agent


class TestFast(unittest.TestCase):
    def test_tier_for_thread_and_turn(self):
        server = cc.Server(2)
        server.cwd = '.'
        model = cc.DEFAULT_MODEL
        server.models = lambda: [dict(id=model, vision=True, audio=True)]
        calls = []

        def call(name, params):
            calls.append((name, params))
            if name == 'thread/start':
                return dict(
                    thread=dict(id='t'),
                    model=model,
                    modelProvider='openai',
                    sandbox=dict(type='readOnly'),
                    reasoningEffort='high',
                    serviceTier=params.get('serviceTier'),
                )
            return dict(turn=dict(id='r'))

        server.call = call
        for tier in (None, 'priority'):
            receipt = {}
            server.messages.put(
                dict(
                    method='item/completed',
                    params=dict(
                        threadId='t', turnId='r', item=dict(type='agentMessage', text='{"ok":true}')
                    ),
                )
            )
            server.messages.put(
                dict(
                    method='turn/completed',
                    params=dict(threadId='t', turn=dict(id='r', status='completed')),
                )
            )
            server.complete('role', 'test', model, [], receipt, effort='high', service_tier=tier)
            for n, p in calls[-2:]:
                self.assertEqual(p.get('serviceTier'), tier)
                self.assertEqual('serviceTier' in p, tier is not None)
            self.assertEqual(receipt.get('serviceTier'), tier)

        def wrong(name, params):
            result = call(name, params)
            result['serviceTier'] = None
            return result

        server.call = wrong
        with self.assertRaisesRegex(ValueError, '服务档不匹配'):
            server.complete('role', 'test', model, [], {}, service_tier='priority')
        self.assertEqual(calls[-1][0], 'thread/start')

    def test_adapter(self):
        with patch.object(cc, 'complete', return_value='{"action":"ok"}') as fn:
            agent.complete(
                'role', {}, cc.connection(cc.DEFAULT_MODEL), effort='high', service_tier='priority'
            )
        self.assertEqual(fn.call_args.kwargs['service_tier'], 'priority')
        self.assertEqual(fn.call_args.kwargs['effort'], 'high')
