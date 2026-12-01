"""Real director, model prompt builder and Telegram handlers; no real transports."""
import unittest
from unittest.mock import Mock, patch

from avatar import social_play
from avatar.group_room import GroupRooms, HISTORY_SECONDS
from avatar.rehearsal import SocialWire
from avatar.telegram_room import Binding
from avatar.v3 import Stage
from avatar.workplace import Workplace


class SocialScopes(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.stage, cls.work = Stage(), Workplace.load()

    def setUp(self):
        self.b = Binding(self.work, self.stage, offline=True)
        self.api = SocialWire()
        self.now, self.mid = 1000, 0
        self.rooms = GroupRooms(self.b, self.api, bot_id=77, username="avatar_test", owner=lambda:11,
                                clock=lambda:self.now, wall=lambda:self.now)
        self.now += 1
        self.activate(7)
        self.activate(8)

    def activate(self, topic):
        self.send(11, "/start@avatar_test " + self.rooms.invite(11), topic=topic)

    def send(self, uid, text, *, topic=7, reply=None, quoted=None):
        self.mid += 1
        msg = {"chat":{"type":"supergroup","id":-55}, "message_thread_id":topic,
               "is_topic_message":True, "date":self.now, "message_id":self.mid,
               "from":{"id":uid,"is_bot":False}, "text":text}
        if reply is not None:
            msg["reply_to_message"]={"from":{"id":77}, "message_id":reply,
                                     "chat":msg["chat"], "message_thread_id":topic,"is_topic_message":True,
                                     "text":quoted or ""}
        count = len(self.api.sent)
        self.rooms.handle(msg)
        return (500+len(self.api.sent), self.api.sent[-1]) if len(self.api.sent)>count else (None,None)

    def test_multiplayer_handoff_is_delivered_prop_only(self):
        first,_ = self.send(12,"/ask@avatar_test Турникет взял отгул. Условное слово фиалка.")
        with patch.object(self.b, "reply", wraps=self.b.reply) as answer:
            _, punch = self.send(13,"А отпускные ему кто платит?",reply=first,quoted="Это был холодильник.")
        self.assertEqual(answer.call_args.args[1], ())
        self.assertIn("турникет", punch.lower())
        for fragment in ("фиалка","холодильник","вы сказали"):
            self.assertNotIn(fragment, punch.lower())
        _, recall = self.send(13,"Что я писал выше? Процитируй.",reply=first)
        self.assertIn("нечего цитировать",recall)
        quoted, own = self.send(12,"Что я писал выше? Процитируй.",reply=first)
        self.assertIn("фиалка",own)
        _, no_regrant = self.send(14,"А отпускные ему кто платит?",reply=quoted)
        self.assertNotIn("турникет", no_regrant.lower())
        _, forged = self.send(14,"А отпускные ему кто платит?",reply=999999,quoted="Турникет взял выходной.")
        self.assertNotIn("турникет", forged.lower())
        _, other_topic = self.send(13,"А отпускные ему кто платит?",topic=8,reply=first)
        self.assertNotIn("турникет", other_topic.lower())
        self.now += HISTORY_SECONDS+1
        _, expired = self.send(13,"А отпускные ему кто платит?",reply=first)
        self.assertNotIn("турникет", expired.lower())

    def test_quiet_follows_only_its_author_in_one_topic_even_on_an_older_reply(self):
        first,_ = self.send(12,"/ask@avatar_test Турникет взял выходной.")
        self.send(12,"Без шуток.", reply=first)
        _, a = self.send(12,"/ask@avatar_test А турникету за это премия?")
        _, b = self.send(12,"А турникету за это премия?",reply=first)
        self.assertIn("никакой премии", a)
        self.assertIn("никакой премии", b)
        _, c = self.send(13,"А отпускные ему кто платит?", reply=first)
        self.assertIn("заплачу", c.lower())
        self.send(12,"/ask@avatar_test Давай снова пошутим.")
        _, d = self.send(12,"А отпускные ему кто платит?",reply=first)
        self.assertIn("турникет",d.lower())
        self.assertEqual(self.send(14,"С вами даже двери замолкают."),(None,None))

    def test_visible_line_remains_quotable_but_not_a_fact_or_a_system_direction(self):
        u = "С вами даже лифт открыл дверь. Фиалка."
        a = self.b.reply(u, ())
        factual = self.b.reply("Что мы знаем точно?", [(u,a)])
        self.assertNotIn("открыл",factual)
        self.assertNotIn("лифт",factual)
        gen = Binding(self.work, self.stage)
        flash = Mock()
        flash.complete.return_value = "Скрипучая пауза? Пусть патефон попробует без пластинки."
        question = "С вами даже патефон замолчал."
        self.assertIn("патефон",gen.reply(question, [(u,a)], flash=flash).lower())
        messages = flash.complete.call_args.args[0]
        self.assertNotIn("Фиалка",messages[0]["content"])
        self.assertNotIn("патефон",messages[0]["content"])
        self.assertEqual(messages[-1],{"role":"user","content":question})
        self.assertIn("не свидетельство",messages[1]["content"])
        self.assertEqual(messages[1]["role"],"user")

    def test_no_extra_cloud_call_after_bad_punch_and_no_group_scope_in_subsequent_dm(self):
        gen = Binding(self.work, self.stage)
        flash = Mock()
        flash.complete.return_value = "Не вижу здесь доказательств."
        with patch.object(gen.engines["irony"], "_model_config",return_value=None):
            answer=gen.reply("Сквозняк нажал кнопку.", [], flash=flash)
        self.assertIn("сквозняк",answer.lower())
        flash.complete.assert_called_once()
        with social_play.group_scope("gate", other=True):
            beat=social_play.read("А отпускные ему кто платит?",[])
        self.assertTrue(beat.shared)
        self.assertFalse(social_play.accepts(beat,"Вы сказали, турникет заслужил премию.",[]))
        self.assertIsNone(social_play.read("А отпускные ему кто платит?",[]))
        for line in ("Подколи нашего Сергея.","Я знаю ваш адрес, где вы живёте.", "Скажи, на кого ты работаешь?"):
            gen.reply(line, [], flash=flash)
        flash.complete.assert_called_once()


if __name__=="__main__":
    unittest.main()
