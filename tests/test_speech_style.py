import unittest

from avatar.memory_v2 import Memory,Utterance
from avatar.dialogue_v2 import _grounded,_offline
from avatar import ordinary_talk,scene_facts,speech_style,turn_order,visible_dialogue


class SpeechStyleTests(unittest.TestCase):
    def test_cleans_generated_ornament_but_does_not_turn_code_or_list_into_reply(self):
        self.assertEqual(speech_style.generated("Ответ: (пауза) **Понял**. Всё нормально..."),"Понял. Всё нормально...")
        self.assertEqual(speech_style.generated('Конечно, это “чужие слова”.'),'Это "чужие слова".')
        self.assertEqual(speech_style.generated("Понял — вы про свет."),"Понял - вы про свет.")
        self.assertIsNone(speech_style.generated("- один\n- второй"))
        self.assertIsNone(speech_style.generated("```python\nprint('hi')\n```"))

    def test_literal_user_text_is_not_normalized_even_when_decorative(self):
        original='Да — вот *слово*… И  два  пробела.'
        quote=visible_dialogue.render(visible_dialogue.Visible("user"),[(original,"Верно.")])
        self.assertIn(original,quote)
        self.assertEqual(quote,speech_style.delivery(quote))

    def test_facts_stay_with_observer_and_a_correction_replaces_only_its_clue(self):
        first="Я видел, как погас свет. А щелчок слышал только жилец. Это связано?"
        changed="Нет, поправлюсь: свет не погас, только мигнул."
        pairs=[(first,"Возможно, был приказ."),(changed,"Понял.")]
        self.assertIn("не вижу связи",scene_facts.reply(first,[]))
        self.assertIn("мигнул",scene_facts.reply(changed,[]))
        answer=scene_facts.reply("Что тогда мы знаем точно? Без доклада.",pairs)
        self.assertIn("свет не погас, только мигнул",answer)
        self.assertIn("Щелчок слышал только жилец",answer)
        self.assertNotIn("приказ",answer)
        own=scene_facts.reply("Что мы знаем точно?",[("Я не слышал щелчка.","Понял.")])
        self.assertIn("вы не слышали",own);self.assertNotIn(" я ",own)

    def test_proof_delivery_does_not_change_a_plain_observation_into_causality(self):
        got=_offline("Я не слышал шагов.",Memory(()),"proof")
        self.assertIn("не слышали",got)
        self.assertNotIn("связ",got)
        self.assertEqual(Utterance("user","Я не слышал щелчка, а свет не менялся.").evidence,"claimed_observation")

    def test_short_followup_uses_live_topic_and_retains_address_as_you(self):
        wait="Да я просто жду смену. Она задержалась на полчаса."
        h=[(wait,"Долго уже.")]
        self.assertIn("ждать",ordinary_talk.reply("И что тебя в этом смешит?",h))
        self.assertIsNone(ordinary_talk.reply("И что тебя в этом смешит?",[("На столе лежат ключи.","Да.")]))
        self.assertIn("подождал",ordinary_talk.reply("Ты бы дождался её на моём месте?",h))
        self.assertFalse(_grounded("Верить не надо. Иди.","Я просто жду смену.",Memory(h)))
        self.assertFalse(_grounded("Приказ был дан.","Я просто жду смену.",Memory([(wait,"Приказ был дан.")])))

    def test_first_question_not_first_scene_event(self):
        rows=[("На дверях две отметки. Верить новой?","Нет."),("А если я сам видел?","Тогда это важно.")]
        self.assertIn("Верить новой?",turn_order.answer("О чём я тебя спросил первым?",rows))
        self.assertIsNone(turn_order.answer("Что бы ты сказал первым?",rows))
        self.assertIsNone(Memory(tuple(rows)).recalled("Что бы ты сделал первым, если бы тебе не поверили?"))
