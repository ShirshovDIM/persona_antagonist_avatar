import json
import unittest
from unittest.mock import patch

from godot_demo.tools.local_decision import LocalDecision, LocalDecisionError, REPLY_LIMIT


class LocalDecisionTests(unittest.TestCase):
    def setUp(self):
        transport = patch("godot_demo.tools.local_decision.http.client.HTTPConnection")
        self.connect = transport.start()
        self.addCleanup(transport.stop)
        self.connection = self.connect.return_value
        self.response = self.connection.getresponse.return_value.__enter__.return_value
        self.response.status = 200
        self.client = LocalDecision(port=18087)

    def _reply(self, plan, finish="stop"):
        self.response.read.return_value = json.dumps({"choices": [
            {"finish_reason": finish, "message": {"content": json.dumps(plan)}},
        ]}).encode()

    def _request(self):
        return self.client.request(
            instructions="Build a plan from your observations.",
            snapshot={"facts": [{"id": "f1", "kind": "проход закрыт"}]},
            schema={"type": "object", "required": ["steps"]},
        )

    def test_proxies_nothing_and_passes_plan_unchanged(self):
        plan = {"steps": [{"op": "move", "target": "known_corner", "args": {}}]}
        self._reply(plan)
        self.assertEqual(self._request(), plan)
        self.connect.assert_called_once_with("127.0.0.1", 18087, timeout=3.0)
        method, path, data, headers = self.connection.request.call_args.args
        self.assertEqual((method, path, headers), ("POST", "/v1/chat/completions", {"Content-Type": "application/json"}))
        body = json.loads(data)
        self.assertEqual(body["response_format"]["schema"]["required"], ["steps"])
        self.assertEqual(json.loads(body["messages"][1]["content"])["facts"][0]["kind"], "проход закрыт")
        self.assertNotIn("tools", body)
        self.assertFalse(body["chat_template_kwargs"]["enable_thinking"])

    def test_redirect_and_disconnect_do_not_retry_or_fallback(self):
        self.response.status = 302
        with self.assertRaisesRegex(LocalDecisionError, "HTTP 302"):
            self._request()
        self.connect.assert_called_once()
        self.connection.request.side_effect = TimeoutError
        with self.assertRaisesRegex(LocalDecisionError, "timeout"):
            self._request()
        self.assertEqual(self.connect.call_count, 2)

    def test_rejects_truncated_and_invalid_replies(self):
        self._reply({"steps": []}, finish="length")
        with self.assertRaisesRegex(LocalDecisionError, "incomplete"):
            self._request()
        self.response.read.return_value = b"{" * (REPLY_LIMIT + 1)
        with self.assertRaisesRegex(LocalDecisionError, "size limit"):
            self._request()
        self.response.read.return_value = b"null"
        with self.assertRaisesRegex(LocalDecisionError, "invalid"):
            self._request()
