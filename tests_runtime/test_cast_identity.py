"""No GPU, bot or model download. Verify which actual take supplies the voice."""
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch
import wave

from avatar.qwen_lines import REFS
from avatar.qwen_voice import ActorConfig, VoiceUnavailable
from avatar.qwen_worker import LocalActor


@dataclass
class Prompt:
    ref_spk_embedding: str
    style: str


class CastIdentityTests(unittest.TestCase):
    def setUp(self):
        temp=TemporaryDirectory();self.addCleanup(temp.cleanup);self.p=Path(temp.name)
        model=self.p/"model";(model/"speech_tokenizer").mkdir(parents=True)
        (model/"config.json").write_text('{"tts_model_type":"base"}')
        (model/"model.safetensors").touch();(model/"speech_tokenizer"/"model.safetensors").touch()
        self.cast=self.p/"cast";self.cast.mkdir()
        hashes={}
        for i,s in enumerate(REFS,1):
            f=self.cast/(s+".wav")
            with wave.open(str(f),"wb") as w:
                w.setparams((1,2,16000,0,"NONE","not compressed"));w.writeframes(bytes([i,0])*17000)
            hashes[s]=hashlib.sha256(f.read_bytes()).hexdigest()
        self.line="Второй ключ я положил на полку. Там и посмотри."
        self.man={"version":2,"actor_id":"test-b","plain_transcript":self.line,"sha256":hashes}
        self.obj={"version":1,"python":sys.executable,"model_dir":"model","cast_dir":"cast","expected_anchor_sha256":hashes["plain"]}
        self.file=self.p/"cfg.json"

    def cfg(self):
        (self.cast/"cast.json").write_text(json.dumps(self.man),encoding="utf8")
        self.file.write_text(json.dumps(self.obj),encoding="utf8")
        return ActorConfig.load(self.file)

    def test_selected_actor_is_anchored_to_plain_not_regenerated_catch(self):
        cfg=self.cfg()
        self.assertEqual((cfg.actor_id,cfg.anchor_state,cfg.ref_text("plain")),("test-b","plain",self.line))
        self.assertEqual(cfg.ref_text("catch"),REFS["catch"])
        with patch.dict("sys.modules",{"torch":Mock(),"qwen_tts":Mock()}), \
             patch.object(LocalActor,"_reference",side_effect=lambda state:[Prompt(state+"-identity",state)]) as refs:
            actor=LocalActor(cfg)
            for s in REFS:
                pr=actor._prompt(s)[0]
                self.assertEqual((pr.ref_spk_embedding,pr.style),("plain-identity",s))
            actor._prompt("plain");actor._prompt("play")
            self.assertEqual(refs.call_count,6)
            self.assertEqual(refs.call_args_list[0].args,("plain",))

    def test_wrong_source_hash_text_or_duplicate_wav_fails_closed(self):
        self.obj["expected_anchor_sha256"]=self.man["sha256"]["catch"]
        with self.assertRaises(VoiceUnavailable):self.cfg()
        self.obj.pop("expected_anchor_sha256")
        self.man["plain_transcript"]="[directions]"
        with self.assertRaises(VoiceUnavailable):self.cfg()
        self.man["plain_transcript"]=self.line;self.man["sha256"]["firm"]=self.man["sha256"]["plain"]
        with self.assertRaises(VoiceUnavailable):self.cfg()

    def test_original_installations_remain_envelope_anchored(self):
        self.obj.pop("expected_anchor_sha256")
        self.man={"version":1,"sha256":self.man["sha256"]}
        cfg=self.cfg()
        self.assertEqual((cfg.anchor_state,cfg.ref_text("catch")),("catch",REFS["catch"]))
        self.assertEqual(cfg.ref_text("plain"),REFS["plain"])
