from importlib.util import spec_from_file_location,module_from_spec
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from avatar.owner_access import OwnerAccess
from avatar.presentation import GroupShow, ShowStore
from avatar.private_dialog import PrivateDialog
from avatar.v3 import Stage


_spec=spec_from_file_location("stage_show_wire",Path(__file__).resolve().parents[1]/"tools"/"egg_studio"/"rehearse.py")
_wire=module_from_spec(_spec); _spec.loader.exec_module(_wire)


class PresentationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.stage=Stage()

    def setUp(self):
        d=self.enterContext(tempfile.TemporaryDirectory())
        self.access=OwnerAccess.initialize(Path(d)/"owner"/"access.sqlite3",77)
        self.access.claim(11,self.access.invitation());self.store=ShowStore(self.access)
        self.t=_wire.Table(self.stage)
        self.me={"username":"rehearsal_bot","id":77,"can_join_groups":True}
        self.boot()

    def boot(self):
        t=self.t
        t.dm=PrivateDialog(t.b,t.api,"rehearsal_bot",None,owner_access=self.access,clock=lambda:t.now)
        t.rooms=GroupShow(t.dm,t.api,self.access,self.me,clock=lambda:t.now,wall=lambda:t.now)
        t.rooms.sync()

    def connect(self):
        self.store.arm();self.t.rooms.sync()
        out=self.t.send("/group",private=True,uid=11)
        self.assertIn("?startgroup=",out["value"])
        code=out["value"].split("?startgroup=")[1].split()[0]
        m=self.t.send("/start@rehearsal_bot "+code,uid=11)
        self.assertIn("Подключён",m["value"])

    def test_closed_by_default_no_invite_for_other_person_no_persisting_dm_or_group_text(self):
        self.assertIsNone(self.store.state());self.assertFalse(self.t.rooms.sync())
        self.store.arm();self.t.rooms.sync()
        self.assertIsNone(self.t.send("/group",private=True,uid=12))
        self.connect();s=self.store.state()
        self.assertEqual(set(s),{"epoch","room","chat","at"});self.assertEqual(len(s["room"]),64)
        self.assertIsNone(self.t.send("/ask@rehearsal_bot Я через пять минут.",topic=8))
        self.assertIsNone(self.t.send("Я через пять минут."))

    def test_room_survives_dm_idle_and_worker_restart_but_only_in_the_original_topic(self):
        self.connect();self.t.now+=4*3600;self.t.dm.tick()
        self.assertIsNone(self.t.dm.owner)
        self.assertEqual(self.t.send("/ask@rehearsal_bot Я через пять минут.")["value"],"Подожду.")
        self.boot()
        self.assertIsNone(self.t.send("/ask@rehearsal_bot Я через пять минут.",topic=8))
        self.assertEqual(self.t.send("/ask@rehearsal_bot Я через пять минут.")["value"],"Подожду.")
        self.assertIsNone(self.t.dm.owner)

    def test_revocation_or_admin_loss_suppresses_group_and_does_not_erase_owner(self):
        self.connect();self.boot();call=self.t.api.call
        with patch.object(self.t.api,"call",side_effect=lambda m,b:[] if m=="getChatAdministrators" else call(m,b)):
            self.assertIsNone(self.t.send("/ask@rehearsal_bot Я через пять минут."))
        self.t.send("/showoff",private=True,uid=11)
        self.assertIsNone(self.store.state())
        self.assertIsNone(self.t.send("/ask@rehearsal_bot Я через пять минут."))
        self.assertTrue(self.access.is_owner(11))
        self.assertEqual(self.t.send("/text",private=True,uid=11)["kind"],"text")

    def test_removal_survives_restart_and_stop_cannot_rearm_after_start(self):
        self.connect();self.boot()
        self.t.rooms.membership({"chat":{"id":-41,"type":"supergroup"},"date":self.t.now+1,
                                "new_chat_member":{"status":"left","user":{"id":77}}})
        self.assertFalse(self.store.state()["room"])
        self.assertIsNone(self.t.send("/ask@rehearsal_bot Я через пять минут."))
        self.t.send("/stop",private=True,uid=11);self.t.send("/start",private=True,uid=11)
        self.assertIsNone(self.store.state())
