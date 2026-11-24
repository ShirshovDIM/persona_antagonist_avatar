"""Responses API fixtures: no real credentials or requests."""
import http.client
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from avatar.yandex_flash import FlashConfig, FlashError, FlashProvider, FlashUsage


FOLDER = "b1gdummyfolder00000"
KEY = "example-dummy-key-abcde"
MESSAGES = [
    {"role": "system", "content": "Роль."},
    {"role": "user", "content": "Мелькнул свет."},
    {"role": "assistant", "content": "Слышу."},
    {"role": "user", "content": "Как это объяснить?"},
]


def text_output(text):
    return {"type": "message", "role": "assistant", "status": "completed",
            "content": [{"type": "output_text", "text": text}]}


class FlashTransportTests(unittest.TestCase):
    def setUp(self):
        folder = Path(self.enterContext(TemporaryDirectory()))
        self.key_file = folder / "test-ai-studio-key.txt"
        self.key_file.write_text(KEY + "\n", encoding="utf-8-sig")
        self.conn = self.enterContext(patch("avatar.yandex_flash.http.client.HTTPSConnection"))
        self.response = self.conn.return_value.getresponse.return_value.__enter__.return_value
        self.response.status = 200

    def reply(self, **body):
        self.response.read.return_value = json.dumps(body, ensure_ascii=False).encode()

    def provider(self, limit=3):
        return FlashProvider(FlashConfig(FOLDER, self.key_file, limit))

    def test_contract_pinned_stateless_text_only_with_explicit_history(self):
        result = "Это пока ни с чем не связано."
        self.reply(status="completed", output=[
            {"type": "reasoning", "summary": [{"text": "Не возвращать."}]},
            text_output("Промежуточная реплика."),
            text_output(result),
        ], output_text="Не брать агрегированное поле.", usage={"input_tokens": 80, "output_tokens": 14})
        provider = self.provider()
        self.assertEqual(result, provider.complete(MESSAGES))
        self.assertEqual(provider.last_usage, FlashUsage(80, 14))
        self.conn.assert_called_once_with("ai.api.cloud.yandex.net", 443, timeout=14)
        args, kwargs = self.conn.return_value.request.call_args
        self.assertEqual(args, ("POST", "/v1/responses"))
        self.assertEqual(kwargs["headers"], {"Authorization": "Api-Key " + KEY, "OpenAI-Project": FOLDER,
                                             "x-data-logging-enabled": "false", "Content-Type": "application/json"})
        self.assertEqual(json.loads(kwargs["body"]), {
            "model": f"gpt://{FOLDER}/aliceai-llm-flash", "instructions": MESSAGES[0]["content"],
            "input": MESSAGES[1:], "temperature": 0.3, "max_output_tokens": 300,
            "truncation": "disabled", "store": False, "stream": False,
        })
        self.assertNotIn(KEY.encode(), kwargs["body"])

    def test_redirect_never_followed_or_read_and_counts_as_an_attempt(self):
        self.response.status = 307
        provider = self.provider(limit=1)
        with self.assertRaisesRegex(FlashError, "^flash-http-307$"):
            provider.complete(MESSAGES)
        self.response.read.assert_not_called()
        with self.assertRaisesRegex(FlashError, "^flash-budget-exhausted$"):
            provider.complete(MESSAGES)
        self.conn.assert_called_once()

    def test_ambiguous_transport_error_does_not_retry_and_is_sanitized(self):
        self.conn.return_value.getresponse.side_effect = http.client.HTTPException(KEY)
        with self.assertRaises(FlashError) as failure:
            self.provider().complete(MESSAGES)
        self.assertEqual(str(failure.exception), "flash-connection-failed")
        self.assertTrue(failure.exception.__suppress_context__)
        self.conn.assert_called_once()

    def test_access_denied_stops_further_requests_in_this_session(self):
        self.response.status = 403
        provider = self.provider(limit=3)
        for _ in range(2):
            with self.assertRaisesRegex(FlashError, "^flash-http-403$"):
                provider.complete(MESSAGES)
        self.conn.assert_called_once()
        self.response.read.assert_not_called()

    def test_truncated_answer_or_tool_output_never_delivered(self):
        provider = self.provider(limit=2)
        self.reply(status="incomplete", incomplete_details={"reason": "max_output_tokens"},
                   output=[text_output("Не закончил")])
        with self.assertRaisesRegex(FlashError, "^flash-token-limit$"):
            provider.complete(MESSAGES)
        self.reply(status="completed", output=[text_output("Коротко."), {"type": "function_call"}])
        with self.assertRaisesRegex(FlashError, "^invalid-flash-response$"):
            provider.complete(MESSAGES)

    def test_user_history_cannot_add_system_input_or_an_attachment(self):
        provider = self.provider()
        for messages in (
            [MESSAGES[0], MESSAGES[0], MESSAGES[-1]],
            [MESSAGES[0], {"role": "user", "content": [{"type": "input_image"}]}],
            MESSAGES[:-1],
        ):
            with self.subTest(messages=messages), self.assertRaisesRegex(FlashError, "^invalid-flash-input$"):
                provider.complete(messages)
        self.conn.assert_not_called()
