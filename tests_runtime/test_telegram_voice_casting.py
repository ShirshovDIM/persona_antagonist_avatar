"""Through the real private command router; no Telegram or TTS access."""
from pathlib import Path
import os
import subprocess
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

from avatar.private_dialog import PrivateDialog, digest
from avatar.telegram_room import Binding
from avatar.v3 import DEFAULT_V3, Stage
from avatar.voice_samples import FILES, VoiceSamples
from avatar.workplace import Workplace


class CastingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.work=Workplace.load()
        cls.stage=Stage(Path(os.getenv("ANTAGONIST_TEST_V3",DEFAULT_V3)))
        cls.tmp=TemporaryDirectory()
        cls.addClassCleanup(cls.tmp.cleanup)
        directory=Path(cls.tmp.name)
        fixture=os.getenv("FB_TEST_VOICE_SAMPLES")
        if fixture:
            cls.pack=VoiceSamples(fixture)
        else:
            # Tiny decodable test tones; these are never presented as real auditions.
            for i,name in enumerate(FILES.values()):
                subprocess.run(["ffmpeg","-nostdin","-loglevel","error","-f","lavfi","-i",
                                f"sine=frequency={350+i*90}:duration=0.3","-ac","1","-c:a","libopus",
                                "-n",str(directory/name)],check=True)
            cls.pack=VoiceSamples(directory)

    def setUp(self):
        self.bind=Binding(self.work,self.stage,offline=True)
        self.api=Mock()
        self.code="X_test_invite_not_a_real_token_00001"
        self.dm=PrivateDialog(self.bind,self.api,"example_bot",digest(self.code),voice_samples=self.pack)
        self.bind.app.tts=SimpleNamespace(SpeechKitError=self.bind.app.tts.SpeechKitError,
                                          synthesize=Mock(side_effect=AssertionError("Unexpected TTS call")))
        self.bind.reply=Mock(side_effect=AssertionError("Unexpected LLM call"))
        self.seq=0

    def send(self,text,user=29,**extra):
        self.seq+=1
        self.dm.handle({"text":text,"chat":{"id":user,"type":"private"},"from":{"id":user,"is_bot":False},
                        "message_id":self.seq,**extra})

    def pair(self):
        self.send("/start "+self.code)
        self.api.reset_mock()

    def test_only_owner_explicitly_requests_one_decodable_voice_per_command(self):
        self.send("/voices");self.api.upload.assert_not_called()
        self.pair()
        self.send("/voices",user=92)
        self.send("/voices",forward_origin={"type":"user"})
        self.api.upload.assert_not_called()
        for cmd,label in [("/voices",""),("/voices a","A"),("/voices B","B"),("/voices C","C"),("/voices 0","0")]:
            self.api.reset_mock()
            self.send(cmd)
            args=self.api.upload.call_args.args
            self.assertEqual(args[:2],("sendVoice","voice"))
            self.assertEqual((args[2],args[3],args[4]["chat_id"]),(self.pack.file(label),"audio/ogg",29))
            self.assertEqual(self.api.upload.call_count,1)
            sig=subprocess.check_output(["ffprobe","-v","error","-select_streams","a:0","-show_entries",
                                         "stream=codec_name,channels","-of","csv=p=0",str(args[2])],text=True)
            self.assertEqual(sig.strip(),"opus,1")
        self.assertFalse(self.dm.history)
        self.bind.reply.assert_not_called()
        self.bind.app.tts.synthesize.assert_not_called()

    def test_unknown_never_becomes_path_and_normal_media_is_not_reconfigured(self):
        self.pair(); self.send("/voices ../oops");self.api.upload.assert_not_called()
        self.assertTrue(self.api.call.called)
        self.dm.perform._respond=Mock()
        self.bind.reply=Mock(return_value="Слышите? Это лифт.")
        self.send("/say где лифт?")
        self.dm.perform._respond.assert_called_once()
        self.assertEqual(self.dm.perform._respond.call_args.args[0],"say")

    def test_invalid_pack_fails_closed(self):
        with TemporaryDirectory() as td:
            with self.assertRaises(ValueError):
                VoiceSamples(td)
            for name in FILES.values():
                (Path(td)/name).write_bytes(b"Not an Opus file"*12)
            with self.assertRaises(ValueError):
                VoiceSamples(td)
