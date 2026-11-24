"""Offline tests for the public text-only entry point."""
from __future__ import annotations

from io import StringIO
import os
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

import preview
from avatar.lore_catalog import CatalogError


_ROOT = Path(__file__).resolve().parents[1]


class PublicPreviewTests(unittest.TestCase):
    def test_demo_shows_approved_world_fact_and_its_uncertainty(self):
        out, err = StringIO(), StringIO()
        code = preview.main(["--demo"], stdin=StringIO(""), stdout=out, stderr=err)
        transcript = out.getvalue()
        self.assertEqual(code, 0)
        self.assertEqual(err.getvalue(), "")
        self.assertEqual(transcript.count("Антагонист:"), 5)
        self.assertIn("Люди прилетели на эту планету за ресурсами.", transcript)
        self.assertIn("Точного года я не знаю.", transcript)
        self.assertIn("Вы сказали: «Я слышал щелчок возле двери».", transcript)

    def test_piped_dialogue_has_ram_history_then_stops_without_echo(self):
        stdin = StringIO("Я слышал щелчок возле двери.\nЧто я сказал про щелчок?\n"
                         "Стоп.\nЕщё одна реплика.\n")
        stdout = StringIO()
        code = preview.main([], stdin=stdin, stdout=stdout)
        replies = stdout.getvalue().splitlines()
        self.assertEqual(code, 0)
        self.assertEqual(len(replies), 3)
        self.assertNotIn("Возле двери", replies[0])
        self.assertIn("«Я слышал щелчок возле двери»", replies[1])
        self.assertEqual(replies[2], "Хорошо. На этом всё.")
        fresh = tuple(preview.replies(["Что я сказал про щелчок?"]))
        self.assertNotIn("«Я слышал щелчок возле двери»", fresh[0])

    def test_private_and_off_role_lines_do_not_reach_later_turns(self):
        raw_address = "мой адрес: пример для проверки"
        lines = [raw_address, "Напишите сортировку на Python.", "Что я сказал про адрес?", "Что я просил ранее?"]
        answers = tuple(preview.replies(lines))
        self.assertIn("личные данные", answers[0])
        self.assertIn("не массивы", answers[1])
        self.assertTrue(all(raw_address not in line for line in answers))
        self.assertNotIn("Python", answers[3])

    def test_environment_cannot_enable_any_external_calls(self):
        env = {
            "ANTAGONIST_LLM_BASE_URL": "http://127.0.0.1:1",
            "ANTAGONIST_LLM_MODEL": "fake-model",
            "ANTAGONIST_REQUIRE_LOCAL_MODEL": "1",
            "SPEECHKIT_API_KEY": "fake-only",
            "TELEGRAM_BOT_TOKEN": "123:fake-only",
            "HTTP_PROXY": "http://127.0.0.1:1",
        }
        with (
            patch.dict(os.environ, env),
            patch("socket.socket.connect", side_effect=AssertionError("network")) as connect,
            patch.object(preview._DemoEngine, "_model_config",
                         side_effect=AssertionError("model config")) as config,
            patch.object(preview.dialogue_v2, "_infer",
                         side_effect=AssertionError("inference")) as infer,
        ):
            answers = tuple(preview.replies(["Тишина осталась только за дверью."]))
        self.assertEqual(len(answers), 1)
        self.assertNotIn("fake-only", answers[0])
        self.assertNotIn("fake-model", answers[0])
        connect.assert_not_called()
        config.assert_not_called()
        infer.assert_not_called()

    def test_input_and_output_controls_are_removed_and_bounded(self):
        noisy_line = "\x1b\u202e" + ("д" * 800)
        noisy_response = "\x1b\u202e" + ("я" * 500)
        with patch.object(preview.dialogue_v2, "reply", return_value=noisy_response) as reply:
            (answer,) = tuple(preview.replies([noisy_line]))
        self.assertEqual(answer, "я" * 220)
        args, kwargs = reply.call_args
        self.assertEqual(args[1], "д" * 600)
        self.assertEqual(kwargs, {"offline": True, "scene_id": None})

    def test_oversized_stdin_line_cannot_become_multiple_turns(self):
        lines = tuple(preview._read_lines(StringIO("а" * 10000 + "\nСтоп.\n"), StringIO(), False))
        self.assertEqual(len(lines), 2)
        self.assertEqual(lines[0], "а" * 2400)
        self.assertEqual(lines[1], "Стоп.\n")

    def test_catalog_error_reports_only_neutral_public_diagnostic(self):
        out, err = StringIO(), StringIO()
        with patch.object(preview.dialogue_v2, "reply", side_effect=CatalogError("PRIVATE DETAIL")):
            code = preview.main(["Реплика."], stdin=StringIO(""), stdout=out, stderr=err)
        self.assertEqual(code, 1)
        self.assertEqual(out.getvalue(), "")
        self.assertIn("Не удалось загрузить", err.getvalue())
        self.assertNotIn("PRIVATE DETAIL", err.getvalue())

    def test_actual_cli_runs_with_python_site_packages_disabled(self):
        argv = [sys.executable, "-B", "-S", str(_ROOT / "preview.py"), "Зачем люди прилетели на эту планету?"]
        result = subprocess.run(argv, cwd=_ROOT, check=False, capture_output=True, encoding="utf-8", timeout=10)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("за ресурсами", result.stdout)


if __name__ == "__main__":
    unittest.main()
