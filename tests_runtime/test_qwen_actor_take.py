from pathlib import Path
from runpy import run_path
import unittest

_script = run_path(str(Path(__file__).resolve().parents[1]/"tools/qwen_actor_take.py"))
prepare, render = _script["prepare"], _script["render"]


class QwenTakeTests(unittest.TestCase):
    def test_screen_spelling_and_word_boundaries(self):
        text = "Спасибо! Это нарочно. Он точно нарочный. Спасибочки."
        take = prepare(text)
        self.assertEqual(take.display, text)
        self.assertEqual(take.spoken, "Спасиба! Это нарошно. Он точно нарочный. Спасибочки.")
        self.assertEqual(prepare(take.spoken).spoken, take.spoken)

    def test_no_damage_to_handles_urls_or_identifiers(self):
        text = "@спасибо #нарочно https://example.com/спасибо id_нарочно спасибо@test.org"
        self.assertEqual(prepare(text).spoken, text)

    def test_base_only_gets_speakable_text(self):
        from unittest.mock import Mock
        model = Mock()
        prompt = object()
        take = prepare("Спасибо, это нарочно.")
        render(model, prompt, take)
        got = model.generate_voice_clone.call_args.kwargs
        self.assertEqual(got["text"], "Спасиба, это нарошно.")
        self.assertEqual(got["language"], "Russian")
        self.assertIs(got["voice_clone_prompt"], prompt)
        self.assertNotIn("instruct", got)
        render(model, prompt, take, control=True)
        self.assertEqual(model.generate_voice_clone.call_args.kwargs["text"], take.display)

    def test_directions_cannot_be_read_out(self):
        for value in ("[саркастично] Спасибо.", "<whisper>Спасибо</whisper>", "", "а"*251):
            with self.assertRaises(ValueError):
                prepare(value)
