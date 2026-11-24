"""Deterministic offline tests for private-chat media selection."""
from types import SimpleNamespace
import unittest

from avatar.media_direction import (
    AUTO_MEDIA_PER_HOUR, COOLDOWN_SECONDS, WINDOW_SECONDS, MediaDirection, wants_text,
)


LINE = "Что вы увидели возле закрытой двери?"
ANSWER = "Сначала я заметил движение за стеклом. Дверь открылась только потом."


class Timeline:
    def __init__(self, rolls):
        self.now = 0.0
        self.rolls = iter(rolls)
        self.draws = 0

    def clock(self):
        return self.now

    def rng(self):
        self.draws += 1
        return next(self.rolls)

    def advance(self, seconds):
        self.now += seconds


class MediaDirectionTests(unittest.TestCase):
    @staticmethod
    def make(*rolls):
        time = Timeline(rolls)
        return MediaDirection(clock=time.clock, rng=time.rng), time

    def test_first_ordinary_question_can_be_text_voice_or_circle(self):
        for roll, expected in ((.90, "text"), (.32, "voice"), (.04, "circle")):
            with self.subTest(roll=roll):
                router, _ = self.make(roll)
                self.assertEqual(router.choose(LINE, ANSWER), expected)

    def test_after_first_eligible_opportunity_threshold_is_lower(self):
        router, time = self.make(.40, .40, .20)
        self.assertEqual(router.choose(LINE, ANSWER), "voice")
        time.advance(COOLDOWN_SECONDS)
        self.assertEqual(router.choose(LINE, ANSWER), "text")  # no consecutive media
        self.assertEqual(router.choose(LINE, ANSWER), "text")  # .40 misses recurring threshold
        self.assertEqual(router.choose(LINE, ANSWER), "voice")
        self.assertEqual(time.draws, 3)

    def test_does_not_consume_first_chance_on_social_or_reference_turns(self):
        router, time = self.make(.38)
        for line, answer in (
            ("Привет!", ANSWER),
            ("Да.", ANSWER),
            ("Какая сегодня дата?", ANSWER),
            ("Какой сейчас год?", ANSWER),
            ("Приведи три факта об игре.", ANSWER),
            ("Какие проверенные факты у нас есть?", ANSWER),
            ("Дайте ссылку на черновик.", ANSWER),
            (LINE, "Это было 24 ноября 2026 года, около 13:14 по местному времени."),
            (LINE, "Вот адрес по вашему запросу: https://example.com/"),
            (LINE, "Первый пункт.\nВторой пункт."),
            (LINE, "Слишком кратко."),
        ):
            with self.subTest(line=line, answer=answer):
                self.assertEqual(router.choose(line, answer), "text")
        self.assertEqual(time.draws, 0)
        self.assertEqual(router.choose(LINE, ANSWER), "voice")

    def test_text_request_and_boundary_override_explicit_media(self):
        router, time = self.make()
        for line in ("Напиши мне, пожалуйста, текстом. Что увидели?",
                     "Ответьте лучше текстом, пожалуйста.",
                     "Напиши, пожалуйста, текстом.", "Только письменно.",
                     "Не отправляйте голосовые, расскажите про дверь.",
                     "Можно ответ текстом?", "/text"):
            with self.subTest(line=line):
                self.assertTrue(wants_text(line))
                self.assertEqual(router.choose(line, ANSWER, requested="circle"), "text")
        guard = SimpleNamespace(guard="private")
        artistic = SimpleNamespace(mode="proof", guard=None)
        self.assertEqual(router.choose(LINE, ANSWER, guard, requested="voice"), "text")
        self.assertEqual(router.choose(LINE, ANSWER, artistic, kind="stop"), "text")
        self.assertEqual(router.choose("Оставьте меня в покое.", ANSWER, requested="voice"), "text")
        self.assertEqual(router.choose(LINE, ANSWER, artistic, requested="text"), "text")
        self.assertEqual(router.choose(LINE, ANSWER, artistic, enabled=False), "text")
        self.assertEqual(time.draws, 0)

    def test_explicit_media_overrides_auto_disable_but_starts_cooldown(self):
        router, time = self.make(.02)
        self.assertEqual(router.choose(LINE, ANSWER, requested="say", enabled=False), "voice")
        self.assertEqual(router.choose(LINE, ANSWER), "text")  # consecutive
        time.advance(COOLDOWN_SECONDS-1)
        self.assertEqual(router.choose(LINE, ANSWER), "text")  # cooldown
        self.assertEqual(time.draws, 0)
        time.advance(1)
        self.assertEqual(router.choose(LINE, ANSWER), "circle")

    def test_manual_external_hook_does_not_spend_automatic_quota(self):
        router, time = self.make(.01)
        for _ in range(AUTO_MEDIA_PER_HOUR + 2):
            router.note_manual("circle")
        self.assertEqual(router.choose(LINE, ANSWER), "text")
        time.advance(COOLDOWN_SECONDS + 1)
        self.assertEqual(router.choose(LINE, ANSWER), "circle")

    def test_hour_budget_and_rare_circle(self):
        router, time = self.make(*([.001] * 5))
        self.assertEqual(router.choose(LINE, ANSWER), "circle")
        for _ in range(AUTO_MEDIA_PER_HOUR - 1):
            time.advance(COOLDOWN_SECONDS + 1)
            self.assertEqual(router.choose(LINE, ANSWER), "text")
            self.assertEqual(router.choose(LINE, ANSWER), "voice")  # circle quota exhausted
        time.advance(COOLDOWN_SECONDS + 1)
        self.assertEqual(router.choose(LINE, ANSWER), "text")
        self.assertEqual(router.choose(LINE, ANSWER), "text")  # total quota
        self.assertEqual(time.draws, AUTO_MEDIA_PER_HOUR)
        time.now = WINDOW_SECONDS  # first reservation expires exactly at 1 hour
        self.assertEqual(router.choose(LINE, ANSWER), "circle")

    def test_long_plain_answer_can_be_voice_but_not_circle(self):
        router, _ = self.make(.01)
        self.assertEqual(router.choose(LINE, ANSWER + " " + ANSWER + " " + ANSWER), "voice")

    def test_scope_can_reset_and_kind_info_defaults_to_text(self):
        router, time = self.make(.10, .40)
        self.assertEqual(router.choose(LINE, ANSWER, kind="info"), "text")
        self.assertEqual(router.choose(LINE, ANSWER, "circle", kind="info"), "circle")
        router.reset()
        self.assertEqual(router.choose(LINE, ANSWER), "circle")
        router.reset()
        self.assertEqual(router.choose(LINE, ANSWER), "voice")
        self.assertEqual(time.draws, 2)


if __name__ == "__main__":
    unittest.main()
