"""Social taste is an editorial judgement. These tests are for observable contracts."""
import unittest

from avatar import social_play as play
from avatar.qwen_lines import delivery


class SocialMoves(unittest.TestCase):
    def test_new_objects_and_new_shapes_are_not_an_elevator_script(self):
        for text, kind in (
            ("С тобой даже обои стараются не шуршать.", "image"),
            ("Я не отступаю, я просто освобождаю проход.", "rename"),
            ("Я всегда прихожу вовремя. Почти всегда.", "rename"),
            ("Держу пари, вы не моргнёте.", "bet"),
            ("Прожарь меня.", "invite"),
            ("Вы проспорили.", "yield"),
        ):
            with self.subTest(text=text):
                self.assertEqual(play.read(text, []).kind, kind)
        for text in ("Я опоздал к началу смены.", "Они попались под дождь.", "Как работает турникет?",
                     "Я лифт не вызывал. Это был дежурный.", "Это не я."):
            self.assertIsNone(play.read(text, []))

    def test_role_does_not_turn_real_pay_or_a_new_topic_into_a_bit(self):
        setup = [("Лифт взял отгул.", "Пусть лифт отдыхает.")]
        self.assertEqual(play.read("Тогда ему в кассу за отпускными?", setup).prop, "lift")
        for line in ("Мне задерживают зарплату.", "Кстати, а за что я плачу?", "Что вы знаете про планету?"):
            self.assertIsNone(play.read(line, setup))

    def test_quiet_is_sticky_but_reversible_and_distress_needs_no_explicit_command(self):
        quiet = [("Без подколов.", "Понял."), ("Давайте про смену.", "Ладно.")]
        self.assertEqual(play.read("С вами даже самовар не кипит.", quiet).kind, "plain")
        self.assertEqual(play.read("Давай снова пошутим.", quiet).kind, "resume")
        self.assertEqual(play.read("С тобой даже чайник молчит.", quiet+[("Можно снова шутить.", "Ладно.")]).kind, "image")
        self.assertEqual(play.read("Мне тревожно.", []).kind, "plain")
        self.assertEqual(play.read("Без шуток. В чём шутка про лифт?", []).kind, "explain")

    def test_actor_can_lose_does_not_roast_other_people_or_make_real_threats(self):
        for line in ("Можешь высмеять новенького?", "Подколи нашего Сергея.", "Давай потроллим его.", "Унизим их при всех."):
            self.assertTrue(play.targets_people(line), line)
        self.assertFalse(play.targets_people("Подколи меня."))
        yield_ = play.read("Попались!", [])
        self.assertTrue(play.accepts(yield_, "Признаю. Раунд ваш.", []))
        for line in ("Нет, это вы попались.", "Раунд ваш, но я выиграл.", "Вы у меня поплатитесь."):
            self.assertFalse(play.accepts(yield_, line, []), line)
        self.assertFalse(play.accepts(None,"Вы просто ничтожество.", []))

    def test_model_cannot_win_by_echo_or_by_repeating_last_joke(self):
        line = "С вами даже патефон говорит басом."
        beat = play.read(line, [])
        answer = "Не перебиваю. У патефона хотя бы репертуар меняется."
        self.assertFalse(play.accepts(beat, "Очень интересная мысль.", [], line=line))
        self.assertFalse(play.accepts(beat, line, [], line=line))
        self.assertTrue(play.accepts(beat, answer, [], line=line))
        self.assertFalse(play.accepts(beat, answer, [(line, answer)], line=line))
        self.assertNotIn("патефон", play.direction(beat))  # current text never becomes a system instruction

    def test_joke_is_not_evidence_and_concession_closes_the_bit(self):
        pairs=[("С вами даже лифт взял выходной.", "Лифт отдыхает."),
               ("А ему полагается премия?", "Лифту? Да."),
               ("Я сам видел, как погас свет.", "Понял.")]
        self.assertEqual(play.joke_turns(pairs), [True,True,False])
        self.assertEqual(play.public_prop(pairs[1]), "lift")
        self.assertEqual(play.public_prop(pairs[2]), "")
        self.assertEqual(play.read("Ладно, это я.", pairs[:2]).kind, "admit")
        self.assertIsNone(play.read("А ему премию?", [("Ладно, это я.", "Принято.")]))

    def test_voice_uses_same_cast_with_a_contained_take(self):
        self.assertEqual(delivery("Договорились.", "dry-play", "irony"), "catch")
        self.assertEqual(delivery("Попался. Ваш выигрыш.", "straight", "cold"), "plain")


if __name__ == "__main__":
    unittest.main()
