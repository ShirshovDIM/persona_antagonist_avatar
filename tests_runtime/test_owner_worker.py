"""Two complete poller lifetimes, fake Bot API (including offline startup); no real users."""
from contextlib import redirect_stdout, redirect_stderr
from io import StringIO
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import private_chat as cli
from avatar import private_service as service
from avatar.owner_access import OwnerAccess
from avatar.v3 import Stage, DEFAULT_V3


class WorkerTests(unittest.TestCase):
    bot=184273;owner=71399201

    def setUp(self):
        tmp=TemporaryDirectory();self.addCleanup(tmp.cleanup)
        self.base=Path(tmp.name);self.file=self.base/"owner"/"access.sqlite3"
        self.key=self.base/"local.token";self.key.write_text(str(self.bot)+":"+"S"*36,encoding="ascii")

    def cli(self,*action):
        out=StringIO()
        with patch("sys.argv",["private_chat.py",*action,"--bot-file",str(self.key),"--username","test_only_bot"]), \
                patch.object(cli,"OWNER_FILE",self.file),redirect_stdout(out),redirect_stderr(out):
            rc=cli.main()
        return rc,out.getvalue().strip().splitlines()[-1]

    def test_local_cli_never_enrols_on_startup_and_never_falls_back_in_owner_install(self):
        from avatar.owner_access import AccessError
        with self.assertRaises(AccessError):self.cli("serve","--access","owner")
        rc,link=self.cli("owner-link")
        self.assertEqual(rc,0);self.assertEqual(self.cli("owner-link"),(0,link))
        self.assertIn("?start=",link)
        with self.assertRaises(SystemExit):self.cli("launch","--access","session")
        grant=OwnerAccess.open(self.file,self.bot);grant.claim(self.owner,link.split("?start=")[1])
        self.assertEqual(self.cli("owner-link"),(0,"https://t.me/test_only_bot"))
        with self.assertRaises(SystemExit):self.cli("owner-revoke")
        self.assertTrue(grant.is_owner(self.owner))

    def test_retry_offline_startup_then_restart_retains_owner_and_no_duplicate_or_group_delivery(self):
        root=Path(os.getenv("ANTAGONIST_TEST_V3",DEFAULT_V3))
        grant=OwnerAccess.initialize(self.file,self.bot);code=grant.invitation()
        def dm(n,who,what,kind="private"):
            return {"update_id":n,"message":{"from":{"id":who,"is_bot":False},"chat":{"type":kind,"id":who},
                        "message_id":n,"text":what}}
        seen=dm(101,self.owner,"/start "+code)
        original=Stage.new_bot
        def drive(run,batch):
            sent=[];offsets=[];identity=[]
            def offline_app(stage):
                app=original(stage)
                class Fake:
                    def __init__(self,token):pass
                    def call(this,method,args=None,**kw):
                        if method=="getMe":
                            identity.append(True)
                            if len(identity)==1:raise app.TelegramError("Telegram unavailable.")
                            return {"username":"test_only_bot","is_bot":True,"id":self.bot,"can_join_groups":True}
                        if method=="getWebhookInfo":return {"url":""}
                        if method=="getUpdates":
                            self.assertEqual(args["allowed_updates"],["message","callback_query"])
                            offsets.append(args["offset"])
                            if len(offsets)==1:return batch
                            (self.base/"stop.request").write_text(run,encoding="ascii")
                            return []
                        self.assertEqual(method,"sendMessage");sent.append(args);return {}
                app.Telegram=Fake
                return app
            with patch.object(service,"BASE",self.base),patch.object(Stage,"new_bot",offline_app),patch.object(service,"_backoff") as retry:
                self.assertEqual(service.run_service(run,None,root,self.key,None,"test_only_bot",owner_file=self.file),0)
                retry.assert_called_once()
            return offsets,[m["text"] for m in sent],{m["chat_id"] for m in sent}
        self.assertEqual(drive("first",[seen]),([0,102],["Я слушаю."],{self.owner}))
        self.assertEqual(drive("second",[seen,dm(102,self.owner+1,"/start "+code),dm(103,self.owner,"/help","group"),
                                        dm(104,self.owner,"/text")]),([102,105],["Хорошо. Только текст."],{self.owner}))
        self.assertTrue(OwnerAccess.open(self.file,self.bot).is_owner(self.owner))
        self.assertNotIn(str(self.owner), (self.base/"status.json").read_text())
