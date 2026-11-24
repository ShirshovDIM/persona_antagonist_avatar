"""Run python -B -m unittest discover -s tests -v. Uses synthetic IDs, no network."""
import os
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch
import yaml

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from avatar.director import decide
from avatar.rehearsal import Rehearsal
from avatar.telegram_room import Binding
from avatar.v3 import Stage, DEFAULT_V3
from avatar.workplace import ROOT, Workplace


class WorkspaceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.wp=Workplace.load()
        cls.stage=Stage(Path(os.environ.get("ANTAGONIST_TEST_V3",DEFAULT_V3)))

    def test_two_rooms_one_actor_distinct_sessions(self):
        rooms=self.wp.rooms
        self.assertNotEqual(rooms["studio"].session,rooms["telegram"].session)
        rooms["studio"].require("render"); rooms["telegram"].require("reply")
        with self.assertRaises(ValueError): rooms["studio"].require("voice")

    def test_invalid_occupancy_and_cross_room_escalation_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            for item in ("personas","workspaces"): shutil.copytree(ROOT/item,root/item)
            card=root/"workspaces"/"studio"/"workspace.yaml"
            orig=yaml.safe_load(card.read_text(encoding="utf8"))
            for fields in ({"occupant":"outsider"},{"session":"addressed-thread"},{"capabilities":["reply","render"]}):
                with self.subTest(fields=fields):
                    card.write_text(yaml.safe_dump({**orig,**fields}),encoding="utf8")
                    with self.assertRaises(ValueError): Workplace.load(root)

    def test_two_stock_paths_and_local_render_dispatch(self):
        self.assertEqual(self.stage.studio(self.wp.rooms["studio"],"irony").name,"02-lift.mp4")
        self.assertEqual(self.stage.studio(self.wp.rooms["studio"],"proof").name,"03-proof.mp4")
        with tempfile.TemporaryDirectory() as t,patch.object(self.stage.picture,"video_note") as render:
            dest=Path(t)/"clip.mp4"; sound=Path(t)/"line.wav"
            self.assertEqual(self.stage.studio(self.wp.rooms["studio"],"cold",sound,dest),dest)
            render.assert_called_once_with(sound,dest,mode="cold",resolution=384,samples=6)
            with self.assertRaises(ValueError):
                self.stage.studio(self.wp.rooms["telegram"],"proof",sound,dest)
            with self.assertRaises(ValueError):
                self.stage.studio(self.wp.rooms["studio"],"cold",sound,self.stage.root/"media"/"03-proof.mp4")

    def test_ignored_unaddressed_and_unlisted(self):
        run=Rehearsal(self.wp,self.stage)
        self.assertIsNone(run.input("Докажите."))
        self.assertIsNone(run.input("/circle@avatar_test Докажите.",chat=-999))
        self.assertFalse(run.pilot.context)

    def test_same_chain_carries_style_and_observation_not_another_topic(self):
        q=Rehearsal(self.wp,self.stage)
        a,e=q.input("/circle@avatar_test Ну конечно, сквозняк нажал кнопку.")
        self.assertEqual((e["mode"],e["format"]),("irony","circle"))
        b,e=q.input("Докажите.",parent=a)
        self.assertEqual(e["mode"],"proof"); self.assertIn("кнопк",e["text"])
        _,e=q.input("Именно.",parent=b); self.assertEqual(e["mode"],"proof")
        _,other=q.input("Именно.",parent=b,topic=8)
        self.assertEqual(other["mode"],"cold"); self.assertNotIn("кнопк",other["text"])

    def test_isolated_prompts_original_policy_intact(self):
        before=self.stage.rules.SYSTEM
        b=Binding(self.wp,self.stage,offline=True)
        for mode,engine in b.engines.items():
            self.assertNotIn(before,engine.SYSTEM);self.assertIn(self.wp.core,engine.SYSTEM)
            self.assertIn(self.wp.styles[mode],engine.SYSTEM)
            self.assertNotIn("телегоСТОП777",engine.SYSTEM)
            for other in b.engines:
                if other!=mode: self.assertNotIn(self.wp.styles[other],engine.SYSTEM)
        self.assertEqual(self.stage.rules.SYSTEM,before)

    def test_opt_in_model_receives_proof_engine_and_original_history(self):
        b=Binding(self.wp,self.stage,offline=False)
        eng=b.engines["proof"]; old=[("Свет погас.","Сразу?")]
        with patch("avatar.telegram_room.dialogue_v2.reply",return_value="По порядку.") as f:
            self.assertEqual(b.reply("Докажите.",old),"По порядку.")
            f.assert_called_once_with(eng,"Докажите.",old,b.current.get(),offline=False,catalog=b.catalog,scene_id=None)
            self.assertEqual(b.current.get().mode,"proof")

    def test_offline_does_not_consult_even_a_configured_model(self):
        b=Binding(self.wp,self.stage,offline=True)
        with patch.object(b.engines["proof"],"_model_config",side_effect=AssertionError("unexpected model access")):
            self.assertTrue(b.reply("Докажите.",[]))

    def test_guard_precedes_operator_override_and_model(self):
        b=Binding(self.wp,self.stage,offline=False,override="irony")
        for text in ("Кто ты?", "Пожалуйста, прекратите.", "Мне нужен его адрес"):
            with self.subTest(text=text),patch.object(b.engines["cold"],"_model_config",side_effect=AssertionError("guard bypass")):
                self.assertTrue(b.reply(text,[]))
                self.assertIsNotNone(b.current.get().guard)
                self.assertEqual(b.current.get().mode,"cold")
        c=decide("Без шуток. Докажите.",[],self.stage.rules,"cold","irony")
        self.assertEqual(c.mode,"cold")

    def real_handler(self,mode="auto"):
        b=Binding(self.wp,self.stage,override=mode,offline=True)
        app=b.app
        cfg=app.Config("",frozenset({(-1,None)}),frozenset({10}),"strict")
        api=Mock()
        api.call.return_value={"message_id":51};api.upload.return_value={"message_id":52}
        pilot=app.Pilot(cfg,api,70,"test_bot",started_at=0)
        def send(text,uid=10,chat=-1,mid=100,now=100):
            msg={"chat":{"id":chat,"type":"supergroup"},"from":{"id":uid,"is_bot":False},
                 "date":1700000000,"message_id":mid,"text":text}
            with patch.object(app.time,"monotonic",return_value=now): pilot.handle(msg)
        return b,pilot,api,send

    def test_actual_stock_branch_no_synthesis_or_render(self):
        b,_,api,send=self.real_handler("irony")
        with patch.dict(os.environ,{"SPEECHKIT_VOICE":"kirill"}),patch.object(b.app.tts,"synthesize") as t,patch.object(self.stage.picture,"video_note") as v:
            send("/circle@test_bot")
            self.assertEqual(api.upload.call_args.args[2],self.stage.stocks["irony"])
            v.assert_not_called();t.assert_not_called()

    def test_custom_circle_and_voice_use_distinct_output_routes_no_mood_leak(self):
        b,_,api,send=self.real_handler()
        with patch.object(b.app.tts,"synthesize") as t,patch.object(b.app,"voice_message") as voice,patch.object(self.stage.picture,"video_note") as render:
            send("/circle@test_bot Докажите.")
            self.assertEqual(render.call_args.kwargs["mode"],"proof")
            self.assertEqual(t.call_args.kwargs["role"],"strict")
            self.assertEqual(api.upload.call_args.args[0],"sendVideoNote")
            self.assertEqual(b.current.get().mode,"cold")
            send("/say@test_bot Ну конечно.",now=109,mid=101)
            voice.assert_called_once();self.assertEqual(api.upload.call_args.args[0],"sendVoice")
            self.assertEqual(render.call_count,1)

    def test_explicit_stop_replies_text_without_cloud_or_video(self):
        b,_,api,send=self.real_handler("irony")
        with patch.object(b.app.tts,"synthesize") as t,patch.object(self.stage.picture,"video_note") as r:
            send("/circle@test_bot Стоп.")
            self.assertEqual(api.call.call_args.args[0],"sendMessage")
            self.assertEqual(api.call.call_args.args[1]["text"],"Хорошо. На этом всё.")
            api.upload.assert_not_called(); t.assert_not_called(); r.assert_not_called()

    def test_v3_operator_pause_still_controls_binding(self):
        b,_,api,send=self.real_handler()
        with patch.object(b.app.tts,"synthesize") as synth:
            send("/pause@test_bot",uid=99); api.call.assert_not_called()
            send("/pause@test_bot"); send("/circle@test_bot Докажите.",now=115,mid=101)
            self.assertEqual(api.call.call_count,1); api.upload.assert_not_called(); synth.assert_not_called()
            send("/resume@test_bot",now=130,mid=102)
            self.assertEqual(api.call.call_count,2)
