import unittest
from avatar.egg_notes import EggBook, TTL


class EggBookTests(unittest.TestCase):
    def setUp(self): self.book=EggBook()
    def pick(self,s,u=1,t=10,reply=None,group=True):
        return self.book.choose(s,u,t,reply,group=group)
    def mark(self,beat,uid,mid,t=10):
        self.book.delivered(beat,uid,{"message_id":mid},t)

    def test_explicit_tea_or_senior_only(self):
        for s in ("А чай ты в ней как пьёшь?", "Ты как в балаклаве чай пьёшь?", "Как ты пьёшь чай в маске?"):
            self.assertEqual(self.pick(s).key,"tea",s)
        self.assertEqual(self.pick("Позовите вашего старшего.").key,"senior")
        for s in ("Чай?", "Я пью чай в маске", "Он говорит: «Позови старшего»", "Позови старшего админа",
                  "Пять минут до конца", "Я через пять минут покажу график", "Без шуток, позови старшего",
                  "Как она пьёт чай?", "Не позови старшего", "Не надо звать старшего", "Ещё пять минут?"):
            self.assertIsNone(self.pick(s),s)

    def test_wait_requires_delivery_same_speaker_branch_ttl(self):
        a=self.pick("Я через пять минут"); self.assertEqual(a.key,"promise")
        self.book.delivered(a,1,False,10)
        self.assertIsNone(self.pick("Ещё пять минут"))
        self.mark(a,1,22)
        self.assertIsNone(self.pick("Ещё пять минут",u=2,reply=22))
        self.assertIsNone(self.pick("Ещё пять минут",reply=23))
        self.assertEqual(self.pick("Ещё пять!",reply=22).key,"wait")
        self.assertEqual(self.pick("Я через 5 минут.").key,"wait")
        self.assertIsNone(self.pick("Ещё пять",t=10+TTL))

    def test_senior_does_not_allow_unprompted_director(self):
        self.assertIsNone(self.pick("А директор есть?"))
        self.mark(self.pick("Позови старшего"),1,42)
        self.assertEqual(self.pick("А директор есть?",u=2,reply=42).key,"director")
        self.assertIsNone(self.pick("А директор есть?",u=2))
        self.assertIsNone(self.pick("Директор есть?",u=2,reply=404))
        self.assertIsNone(self.pick("Директор есть?",u=2,reply=42,t=TTL+10))

    def test_single_use_and_quiet_reset(self):
        self.mark(self.pick("Я буду через 5 минут"),1,22)
        wait=self.pick("Ещё пять минут",reply=22)
        self.mark(wait,1,23)
        self.assertIsNone(self.pick("Ещё пять минут",reply=22))
        self.mark(self.pick("Позови старшего"),2,24)
        self.book.forget(2)
        self.assertIsNone(self.pick("А директор есть?",u=1,reply=24))
