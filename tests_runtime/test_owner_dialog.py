"""Fake transport, real account checks and disk grant across fresh bot instances."""
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock

from avatar.owner_access import OwnerAccess
from avatar.private_dialog import PrivateDialog, FLASH_NOTICE, IDLE_SECONDS
from avatar.private_service import dispatch_update
from avatar.telegram_room import Binding
from avatar.v3 import Stage, DEFAULT_V3
from avatar.workplace import Workplace


class PermanentDM(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.stage=Stage(Path(os.getenv("ANTAGONIST_TEST_V3",DEFAULT_V3)))
        cls.work=Workplace.load()

    def setUp(self):
        self.tmp=TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.p=Path(self.tmp.name)/"private"/"owner.sqlite3"
        self.bot=176555;self.uid=922003511
        self.code=OwnerAccess.initialize(self.p,self.bot).invitation()
        self.t=5000;self.seq=0;self.restart()

    def restart(self,flash=False):
        self.api=Mock();self.spoken=Mock(return_value="Я тут.")
        self.ac=OwnerAccess.open(self.p,self.bot)
        self.b=Binding(self.work,self.stage,offline=True)
        self.d=PrivateDialog(self.b,self.api,"test_private",None,owner_access=self.ac,
                    clock=lambda:self.t,responder=self.spoken if flash else None)

    def send(self,text,uid=None,kind="private",**extra):
        uid=self.uid if uid is None else uid;self.seq+=1
        msg={"from":{"id":uid,"is_bot":False},"chat":{"id":uid,"type":kind},"text":text,"message_id":self.seq,**extra}
        dispatch_update(self.d,None,{"message":msg})

    def test_wait_days_claim_once_idle_days_and_restart_first_ordinary_turn(self):
        self.t+=4*86400;self.d.tick();self.assertFalse(self.d.done)
        self.send("/start");self.send("Привет.");self.api.call.assert_not_called()
        self.send("/start "+self.code)
        self.assertEqual(self.api.call.call_args.args[1]["text"],"Я слушаю.")
        self.send("/text")
        self.send("Синтетическая фраза для проверки памяти")
        self.assertTrue(self.d.history)
        self.t+=IDLE_SECONDS*26;self.d.tick()
        self.assertFalse(self.d.history);self.assertFalse(self.d.done)
        self.send("Добрый вечер.")
        self.assertEqual(self.d.owner,self.uid);self.assertEqual(self.d.history[-1][1],"Добрый вечер.")
        self.restart()
        self.assertFalse(self.d.history);self.send("Ты тут?")
        self.assertEqual(self.d.history[-1][1],"Ты тут?")
        self.assertEqual(self.d.pairing,"restored")
        for p in self.p.parent.glob("*"):
            data=p.read_bytes()
            for v in (str(self.uid),self.code,"Синтетическая фраза","Добрый вечер","Ты тут?"):
                self.assertNotIn(v.encode(),data)

    def test_only_real_private_owner_can_claim_or_return(self):
        code="/start "+self.code
        self.send(code,kind="supergroup")
        self.send(code,forward_origin={"type":"user"})
        self.send(code,chat={"id":self.uid+1,"type":"private"})
        self.send(code,**{"from":{"id":self.uid,"is_bot":True}})
        self.api.call.assert_not_called()
        self.send(code);self.restart(flash=True)
        self.send(code,uid=self.uid+1);self.send("Привет",uid=self.uid+1)
        self.send("/say Привет",kind="group");self.send("Пересланный текст",forward_origin={"type":"user"})
        self.api.call.assert_not_called();self.spoken.assert_not_called()
        self.send("/group")
        self.assertIsNone(self.d.group_inviter)
        self.assertNotIn("startgroup",str(self.api.call.call_args))

    def test_ordinary_turn_after_restart_keeps_notice_gate_and_does_not_repeat_it(self):
        self.send("/start "+self.code);self.restart(flash=True)
        self.api.call.side_effect=OSError("notice not sent")
        with self.assertRaises(OSError):self.send("Первый вопрос")
        self.spoken.assert_not_called();self.assertEqual(self.ac.flags(self.uid),(False,False))
        self.api.call.side_effect=None;self.api.reset_mock();self.send("Второй вопрос")
        self.assertEqual(self.api.call.call_args_list[0].args[1]["text"],FLASH_NOTICE)
        self.spoken.assert_called_once();self.assertEqual(self.ac.flags(self.uid),(True,False))
        self.restart(flash=True);self.send("Третий вопрос")
        self.spoken.assert_called_once()
        self.assertNotIn(FLASH_NOTICE,str(self.api.call.call_args_list))

    def test_stop_is_a_private_pause_not_a_shutdown_or_a_new_invitation(self):
        self.send("/start "+self.code);self.send("/stop")
        self.assertFalse(self.d.done);self.assertEqual(self.ac.flags(self.uid),(False,True))
        self.restart();self.send("Не отвечай");self.send("/start",uid=self.uid+1)
        self.api.call.assert_not_called()
        self.send("/start");self.assertEqual(self.ac.flags(self.uid),(False,False))
        self.send("Привет");self.assertTrue(self.d.history)
        self.ac.revoke();self.api.reset_mock()
        self.send("/say Привет");self.send("/start "+self.code)
        self.api.call.assert_not_called();self.api.upload.assert_not_called()
