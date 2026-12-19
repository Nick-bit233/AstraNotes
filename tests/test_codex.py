"""Codex integration and cross-model transport invariants. No network or credentials."""

import json
import os
from unittest import TestCase
from unittest.mock import patch

from ndua import agent, codex_client as cc


class CodexTests(TestCase):
    def test_isolation_and_server_guards(self):
        with patch.dict(
            os.environ,
            {
                'OPENAI_API_KEY': 'provider',
                'NDUA_API_KEY': 'another',
                'CODEX_API_KEY': 'secret',
                'OPENAI_BASE_URL': 'https://example.com',
            },
        ):
            env = cc.environment()
            for key in ('OPENAI_API_KEY', 'NDUA_API_KEY', 'CODEX_API_KEY', 'OPENAI_BASE_URL'):
                self.assertNotIn(key, env)
        with self.assertRaises(ValueError):
            cc.connection('--dangerous')
        for message in [
            {'method': 'item/started', 'params': {'item': {'type': 'commandExecution'}}},
            {'method': 'model/rerouted', 'params': {'toModel': 'other'}},
            {'method': 'item/tool/requestApproval', 'id': 7},
            {'method': 'item/completed', 'params': {'item': {'type': 'webSearch'}}},
        ]:
            client = cc.Server(2)
            client.messages.put(message)
            with self.assertRaises(ValueError):
                client.receive()

    def test_does_not_fallback_to_api(self):
        cfg = cc.connection(cc.DEFAULT_MODEL)
        with patch.object(
            agent.requests, 'post', side_effect=AssertionError('unexpected API call')
        ), patch.object(cc, 'complete', side_effect=ValueError('expired')):
            with self.assertRaisesRegex(ValueError, 'expired'):
                agent.complete('brief', {'x': 1}, cfg)

    def test_codex_adapter(self):
        cfg = cc.connection(cc.DEFAULT_MODEL)
        with patch.object(cc, 'complete', return_value='{"comment":"done"}') as invoke:
            actual = agent.complete(
                'role', {'test': '测试'}, cfg, images=['data:image/png;base64,AA==']
            )
            self.assertEqual(actual['comment'], 'done')
            self.assertEqual(invoke.call_args.args[:3], ('role', '{"test":"测试"}', cc.DEFAULT_MODEL))
            self.assertEqual(invoke.call_args.args[3], ['data:image/png;base64,AA=='])
