"""No network or SpeechKit secrets: verify the generated request and safe fallback."""
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

from avatar.voice_delivery import VoiceDeliveryError, plan, synthesize


class FakeSpeechKitError(RuntimeError):
    pass


def fake_transport():
    t = Mock()
    t.SpeechKitError = FakeSpeechKitError
    t._request_audio.return_value = b"ID3-demo"
    return t


class VoicePlanningTests(unittest.TestCase):
    def test_brief_acknowledgement_becomes_one_spoken_phrase_only(self):
        raw = "Понял. Теперь проверим вывод."
        prepared = plan(raw)
        self.assertEqual(prepared.text, "Понял, теперь проверим вывод.")
        self.assertEqual(raw, "Понял. Теперь проверим вывод.")
        self.assertEqual(plan("Я понял. Дальше говоришь ты.").text, "Я понял, дальше говоришь ты.")
        self.assertEqual(plan("Понял.").text, "Понял.")
        self.assertEqual(plan("Понял... Теперь проверим.").text, "Понял... Теперь проверим.")
        self.assertEqual(plan("Понял. Ирина уже здесь.").text, "Понял. Ирина уже здесь.")
        self.assertEqual(plan("Понял. ЭТО не сдвигать.").text, "Понял. ЭТО не сдвигать.")
        self.assertEqual(plan("Понял. Это2 — маркировка.").text, "Понял. Это2 — маркировка.")
        self.assertEqual(plan("Понял. «Теперь», как он сказал.").text, "Понял. «Теперь», как он сказал.")
        self.assertEqual(plan("Нет. Это не совпадает.").text, "Нет. Это не совпадает.")

    def test_slightly_different_paces_keep_kirill_strict(self):
        hints = {}
        for mode, speed in {"cold": .98, "irony": 1.02, "proof": .99}.items():
            utterance = plan("Осталось два шага.", mode=mode)
            self.assertEqual(utterance.speed, speed)
            hints[mode] = utterance.payload()["hints"]
            self.assertEqual(hints[mode], [{"voice": "kirill"}, {"role": "strict"}, {"speed": speed}])
        self.assertEqual(plan("Число 24, ответ: «Да».\nПроверим.").text,
                         "Число 24, ответ: «Да». Проверим.")

    def test_utterance_limits_and_no_markup_or_unpaired_unicode(self):
        for s in ("", "\n \t", "…", "я" * 251, "я" * 10000, "\ud800я", "Я\u200b здесь."):
            with self.subTest(s=s[:12]), self.assertRaises(VoiceDeliveryError):
                plan(s)
        self.assertEqual(plan("Я").text, "Я")
        self.assertEqual(len(plan("я" * 250).text), 250)
        for s in (
            "А sil<[7000]> Б", "А <[small]> Б", "<speak>Текст</speak>",
            "Проверим **слово**", "з+амок", "А [[v a sʲ ʌ]]",
            "А ＜［accented］＞ Б", "з＋амок", "А &#x3c; Б",
        ):
            with self.subTest(s=s), self.assertRaises(VoiceDeliveryError):
                plan(s)

    def test_invalid_mode_fails_for_non_string_too(self):
        for mode in ("unknown", None, []):
            with self.subTest(mode=mode), self.assertRaises(VoiceDeliveryError):
                plan("Проверим.", mode=mode)


class VoiceSynthesisTests(unittest.TestCase):
    def test_single_request_uses_selected_mode_and_never_mutates_environment(self):
        transport = fake_transport()
        key = "fake-key-only-for-test"
        with TemporaryDirectory() as tmp, patch.dict(
            os.environ, SPEECHKIT_API_KEY="unrelated-test-value", SPEECHKIT_VOICE="another-voice"
        ):
            path = Path(tmp) / "take.mp3"
            env = dict(os.environ)
            synthesize(transport, key, "Да. Тогда проверим.", path, mode="proof")
            self.assertEqual(dict(os.environ), env)
        self.assertEqual(transport._request_audio.call_count, 1)
        body, sent_key = transport._request_audio.call_args.args
        self.assertEqual(sent_key, key)
        self.assertNotIn(key.encode(), body)
        self.assertEqual(json.loads(body), {
            "text": "Да, тогда проверим.",
            "hints": [{"voice": "kirill"}, {"role": "strict"}, {"speed": .99}],
            "outputAudioSpec": {"containerAudio": {"containerAudioType": "MP3"}},
        })
        transport._write_mp3.assert_called_once_with(path, b"ID3-demo")

    def test_rejects_markup_invalid_key_and_invalid_destination_before_transport(self):
        for key, line, path in (
            ("dummy", "А sil<[7000]> Б", Path("test.mp3")),
            ("bad-key\r\nheader", "Остался шаг.", Path("test.mp3")),
            ("dummy", "Остался шаг.", None),
            ("dummy", "Остался шаг.", "test\0.mp3"),
        ):
            t = fake_transport()
            with self.assertRaises(FakeSpeechKitError):
                synthesize(t, key, line, path)
            t._request_audio.assert_not_called()
            t._write_mp3.assert_not_called()

    def test_provider_and_writer_exceptions_are_replaced_without_chaining(self):
        for phase in ("_request_audio", "_write_mp3"):
            t = fake_transport()
            getattr(t, phase).side_effect = RuntimeError("fake-private-header and private speech")
            with self.assertRaises(FakeSpeechKitError) as caught:
                synthesize(t, "fake-header", "Так и оставим.", Path("test.mp3"))
            self.assertNotIn("private", str(caught.exception))
            self.assertIsNone(caught.exception.__context__)
            self.assertEqual(t._request_audio.call_count, 1)
            self.assertEqual(t._write_mp3.call_count, int(phase == "_write_mp3"))

    def test_provider_can_omit_error_class(self):
        class Transport:
            def _request_audio(self, *_):
                return b""

            def _write_mp3(self, *_):
                raise AssertionError("empty output must not be written")

        with self.assertRaises(VoiceDeliveryError):
            synthesize(Transport(), "dummy", "Согласен.", Path("test.mp3"))


if __name__ == "__main__":
    unittest.main()
