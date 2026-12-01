"""Production Telegram dispatch and guard order, using tiny fake media and invented participants."""
from pathlib import Path
from importlib.util import spec_from_file_location, module_from_spec
import os
import tempfile
import unittest
from unittest.mock import patch

from avatar.v3 import Stage
from avatar.egg_notes import TTL
_spec=spec_from_file_location("egg_rehearsal",Path(__file__).resolve().parents[1]/"tools"/"egg_studio"/"rehearse.py")
_rehearsal=module_from_spec(_spec); _spec.loader.exec_module(_rehearsal)
Table=_rehearsal.Table


class EggRoutes(unittest.TestCase):
    @classmethod
    def setUpClass(cls): cls.stage=Stage()

    def setUp(self):
        self.pack=self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.dict(os.environ,ANTAGONIST_EGG_DIR=self.pack))
        for key in ("tea","senior","director","wait"):
            (Path(self.pack)/(key+".mp4")).write_bytes(b"\0\0\0\x18ftypmock")
        self.t=Table(self.stage); self.t.activate(); self.t.activate(8)

    def dm(self,s,**kw):return self.t.send(s,uid=11,private=True,**kw)
    def ask(self,s,**kw):return self.t.send("/ask@rehearsal_bot "+s,**kw)

    def test_dm_three_real_paths_no_llm_or_runtime_render(self):
        with patch.object(self.t.b,"reply",side_effect=AssertionError("egg must not call the model")), \
                patch.object(self.t.b.stage.picture,"video_note",side_effect=AssertionError("no renders per viewer")):
            self.assertEqual(self.dm("А чай ты в ней как пьёшь?")["value"],"tea.mp4")
            self.assertEqual(self.dm("/circle Позови старшего.")["value"],"senior.mp4")
            self.assertEqual(self.dm("/circle А директор есть?")["value"],"director.mp4")
            self.assertIn("ничего не сказал",self.dm("Что ты ответил выше?")["value"])
            self.assertEqual(self.dm("Я через пять минут.")["value"],"Подожду.")
            self.assertEqual(self.dm("/circle Ещё пять минут.")["value"],"wait.mp4")

    def test_group_wait_only_same_author_and_same_branch_or_unthreaded_ask(self):
        ack=self.ask("Я через 5 минут.")["id"]
        b=self.t.send("Ещё пять минут.",uid=13,reply=ack)
        self.assertNotIn("разбудите",b["value"]); self.assertEqual(b["kind"],"text")
        unrelated=self.ask("Добрый вечер.")
        self.assertNotIn("разбудите",self.t.send("Ещё пять минут.",reply=unrelated["id"])["value"])
        self.assertNotIn("разбудите",self.ask("Ещё пять минут.",topic=8)["value"])
        self.t.now+=300
        end=self.t.send("Ещё пять минут.",reply=ack)
        self.assertEqual((end["kind"],end["value"]),("video","wait.mp4"))
        self.assertEqual(end["dest"]["message_thread_id"],7)
        self.assertEqual(end["dest"]["reply_parameters"]["message_id"],self.t.mid)
        self.assertNotIn("разбудите",self.t.send("Ещё пять.",reply=ack)["value"])

    def test_group_senior_can_be_picked_up_by_another_speaker_only_on_delivered_anchor(self):
        self.assertIsNone(self.t.send("Позови старшего."))  # ordinary chatter
        self.assertIsNone(self.t.send("А директор есть?"))
        first=self.t.send("/circle@rehearsal_bot Позови старшего.")
        self.assertEqual(first["value"],"senior.mp4")
        self.t.now+=76
        self.assertNotEqual(self.t.send("А директор есть?",uid=13,reply=9999)["value"],"director.mp4")
        self.assertEqual(self.t.send("А директор есть?",uid=13,reply=first["id"])["value"],"director.mp4")
        self.assertNotEqual(self.t.send("А директор есть?",uid=14,reply=first["id"])["value"],"director.mp4")

    def test_quiet_recall_and_real_admin_take_priority(self):
        self.dm("Без шуток."); self.assertEqual(self.dm("Позови старшего.")["kind"],"text")
        self.dm("Давай снова пошутим.")
        self.assertEqual(self.dm("Позови старшего.")["value"],"senior.mp4")
        recall=self.dm("Что ты ответил выше?")["value"];self.assertIn("Что я опять сделал?",recall)
        self.ask("Мне нужен администратор, хочу пожаловаться.")
        self.assertNotIn("опять сделал",self.ask("Позови старшего.")["value"])

    def test_opt_out_explicit_text_and_automatic_quota(self):
        self.dm("/text");self.assertEqual(self.dm("Как ты пьёшь чай в балаклаве?")["kind"],"text")
        self.dm("/auto")
        self.assertEqual(self.dm("Позови старшего.")["value"],"senior.mp4")
        self.dm("Я через пять минут.")
        self.t.now+=301
        self.assertEqual(self.dm("Ещё пять минут.")["value"],"Как выйдете — разбудите.")
        self.assertEqual(self.ask("А чай ты в ней как пьёшь?")["kind"],"text")

    def test_manual_replay_works_after_text_only_but_never_overrides_quiet(self):
        self.dm("/text")
        self.assertEqual(self.dm("Позови старшего.")["kind"],"text")
        self.assertEqual(self.dm("/circle Позови старшего.")["value"],"senior.mp4")
        self.dm("Без шуток.")
        with patch.object(self.t.dm.perform,"_respond",return_value={"message_id":510}):
            self.dm("/circle Позови старшего.")
        self.assertNotEqual(self.t.api.sent[-1]["value"],"senior.mp4")

    def test_no_retrigger_on_forward_undo_expiry_or_unpaired_chat(self):
        self.assertIsNone(self.t.send("Позови старшего.",private=True,uid=70))
        self.assertIsNone(self.t.send("/circle@rehearsal_bot Позови старшего.",extra={"forward_origin":{"type":"user"}}))
        self.dm("Я через пять минут.")
        self.t.now+=TTL
        self.assertNotIn("разбудите",self.dm("Ещё пять минут.")["value"])
        self.dm("/stop"); self.assertIsNone(self.dm("А чай ты в ней как пьёшь?"))

    def test_missing_pack_is_local_text_and_ambiguous_upload_is_not_retried(self):
        with patch.dict(os.environ,ANTAGONIST_EGG_DIR=str(Path(self.pack)/"not-installed")):
            self.assertEqual(self.dm("Позови старшего.")["kind"],"text")
        self.t.api.fail=OSError("connection interrupted");before=len(self.t.api.sent)
        with self.assertRaises(OSError):self.dm("/circle А чай ты в ней как пьёшь?")
        self.assertEqual(len(self.t.api.sent),before)

    def test_group_existing_media_cooldown_and_exact_rejection(self):
        first=self.t.send("/circle@rehearsal_bot Позови старшего.")
        self.assertEqual(first["kind"],"video")
        self.assertEqual(self.t.send("А директор есть?",uid=13,reply=first["id"])["kind"],"text")
        self.t.now+=80
        self.t.api.fail=self.t.b.app.TelegramError("Telegram HTTP 400.")
        out=self.t.send("/circle@rehearsal_bot А чай ты в ней как пьёшь?")
        self.assertEqual(out["kind"],"text")
