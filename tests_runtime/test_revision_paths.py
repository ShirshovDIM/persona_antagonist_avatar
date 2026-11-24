"""Exercise the authenticated DM including format selection, memory, and fallback.
All messages are synthetic. Only the final cloud/Telegram/encode boundaries are replaced.
"""
import os
from pathlib import Path
import unittest
from unittest.mock import Mock, patch

from avatar.media_direction import MediaDirection
from avatar.private_dialog import PrivateDialog, digest, HISTORY_SECONDS, HISTORY_TURNS
from avatar.telegram_room import Binding
from avatar.v3 import DEFAULT_V3, Stage
from avatar.workplace import Workplace


class RevisionPaths(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.stage = Stage(Path(os.getenv("ANTAGONIST_TEST_V3", DEFAULT_V3)))
        cls.wp = Workplace.load()

    def start(self, roll):
        self.now, self.mid = 100., 0
        self.binding = Binding(self.wp, self.stage, offline=True)
        self.api = Mock()
        code = "TEST_LOCAL_PAIRING_ONLY_00000000"
        clock = lambda: self.now
        self.dm = PrivateDialog(self.binding, self.api, "test_bot", digest(code), clock=clock,
                                delivery=MediaDirection(clock=clock, rng=lambda: roll))
        self.send("/start " + code); self.api.reset_mock()

    def send(self, line):
        self.mid += 1
        self.dm.handle({"from": {"id": 75, "is_bot": False}, "chat": {"id": 75, "type":"private"},
                        "message_id": self.mid, "text": line})

    def texts(self):
        return [c.args[1]["text"] for c in self.api.call.call_args_list if c.args[0] == "sendMessage"]

    def test_ordinary_dms_deliver_actual_answer_and_keep_it_for_the_next_turn(self):
        cue = "Ну конечно, сквозняк нажал кнопку."
        for roll, endpoint in [(0., "sendVideoNote"), (.21, "sendVoice"), (.94, "sendMessage")]:
            with self.subTest(endpoint=endpoint):
                self.start(roll)
                with patch.object(self.binding.app.tts, "synthesize") as speech, \
                     patch.object(self.binding.app, "voice_message") as opus, \
                     patch.object(self.stage.picture, "video_note") as render:
                    self.send(cue)
                    _, said, answer = self.dm.history[-1]
                    self.assertEqual(said, cue); self.assertNotEqual(cue, answer)
                    self.assertNotIn(answer, [v["text"] for v in self.stage.lines.values()])
                    if endpoint == "sendMessage":
                        self.assertEqual(self.texts(), [answer]); speech.assert_not_called()
                        self.api.upload.assert_not_called()
                    else:
                        self.assertEqual(self.texts(), []); speech.assert_called_once()
                        self.assertEqual(speech.call_args.args[0], answer)
                        self.assertEqual(self.api.upload.call_args.args[0], endpoint)
                        self.assertEqual(self.api.upload.call_count, 1)
                    self.assertEqual(render.call_count, int(endpoint == "sendVideoNote"))
                    self.assertEqual(opus.call_count, int(endpoint == "sendVoice"))
                    self.api.reset_mock()
                    self.send("Докажите.")
                    self.assertIn("кнопк", self.texts()[-1]); self.api.upload.assert_not_called()

    def test_speech_or_render_failure_sends_one_text_not_a_different_take(self):
        for kind in ["speech", "render"]:
            with self.subTest(kind=kind):
                self.start(0.)
                with patch.object(self.binding.app.tts, "synthesize") as speech, \
                     patch.object(self.stage.picture, "video_note") as render:
                    if kind == "speech": speech.side_effect = self.binding.app.tts.SpeechKitError("dummy")
                    else: render.side_effect = self.stage.picture.PerformanceError("dummy")
                    self.send("Ну конечно, сквозняк нажал кнопку.")
                    self.assertEqual(self.texts(), [speech.call_args.args[0]])
                    self.assertEqual(self.dm.history[-1][2], self.texts()[0])
                    self.api.upload.assert_not_called()

    def test_text_preference_factual_and_guard_overrides(self):
        self.start(0.)
        with patch.object(self.binding.app.tts, "synthesize") as speech, patch.object(self.stage.picture, "video_note"):
            self.send("/text"); self.send("Ну конечно, сквозняк нажал кнопку.")
            self.send("/auto"); self.send("В каком году мы застряли в лифте?")
            self.send("/circle Как тебя зовут?")
            self.api.upload.assert_not_called(); speech.assert_not_called()
            self.send("Ну конечно, сквозняк нажал кнопку.")
            self.assertEqual(self.api.upload.call_args.args[0], "sendVideoNote")
            self.send("/stop")
            self.assertTrue(self.dm.done); self.assertFalse(self.dm.history); self.assertIsNone(self.dm.owner)

    def test_distant_correction_and_order_are_not_lost_and_expire(self):
        self.start(.99); self.send("/text")
        self.send("Это произошло в 1978 году.")
        self.send("Поправка: это было не в 1978, а в 1981 году.")
        self.send("Сначала отключили свет, через минуту приехал лифт.")
        for line in ("Я был один.", "На лестнице было тихо.", "Стены были белые.", "Окно закрыто.",
                     "На столе лежал лист.", "В холле стоял стул."):
            self.send(line)
        question = "Какой год я в итоге назвал и что произошло первым?"
        self.send(question); answer = self.texts()[-1]
        self.assertIn("1981", answer); self.assertNotIn("1978", answer)
        self.assertLess(answer.casefold().index("свет"), answer.casefold().index("лифт"))
        self.assertNotIn("?", answer); self.assertEqual(self.dm.history.maxlen, HISTORY_TURNS)
        self.now += HISTORY_SECONDS + 1; self.dm.tick()
        self.assertFalse(self.dm.history); self.send(question)
        self.assertNotIn("1981", self.texts()[-1])

    def test_history_of_conversation_is_not_the_order_events_happened(self):
        self.start(.99); self.send("/text")
        self.send("Первым я упомяну билет. На самом деле первым погас свет, затем завелись часы.")
        self.send("Я положил часы на стол.")
        self.send("Когда будет обход?"); self.send("Касса закрыта.")
        self.send("Блокнот без обложки."); self.send("В холле было тихо.")
        self.send("В каком порядке я упомянул часы, свет и билет?")
        a=self.texts()[-1]; self.assertLess(a.index("билет"),a.index("свет")); self.assertLess(a.index("свет"),a.index("часы"))
        self.send("Какой вопрос я задал первым?"); self.assertIn("Когда будет обход",self.texts()[-1])
        self.send("А что случилось первым: свет погас или часы завелись?")
        a=self.texts()[-1]; self.assertIn("погас свет",a); self.assertLess(a.index("погас свет"),a.index("завелись часы"))

    def test_world_conversation_does_not_borrow_a_year_from_the_corridor(self):
        self.start(.99); self.send("/text")
        self.send("Лифт открыли в 1981 году.")
        self.send("Зачем люди прилетели на планету?"); self.assertIn("ресурс",self.texts()[-1])
        self.send("А что было потом?"); self.assertIn("раскол",self.texts()[-1])
        self.send("А в каком это было году?"); self.assertNotIn("1981",self.texts()[-1]); self.assertIn("не знаю",self.texts()[-1])

    def test_independent_halves_of_utterance_recall_and_event_order(self):
        self.start(.99); self.send("/text")
        self.send("В холле я нашёл билет."); self.send("Кто закрывает кассу?")
        self.send("Я назвал 1978 год."); self.send("Поправка: не 1978, а 1981 год.")
        self.send("Сначала отключили свет, через минуту приехал лифт.")
        self.send("Какой год я в итоге назвал и что произошло раньше: отключился свет или приехал лифт?")
        a=self.texts()[-1]; self.assertIn("1981",a); self.assertLess(a.index("свет"),a.index("лифт"))
