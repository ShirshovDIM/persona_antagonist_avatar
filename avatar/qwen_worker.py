"""Offline Base inference. Only public, synthetic performances are cached; never a user's turn."""
import base64
from dataclasses import replace
import io
import json
import os
import sys
import wave

from .qwen_lines import REFS
from .qwen_voice import ActorConfig

class LocalActor:
    def __init__(self,cfg):
        import torch
        from qwen_tts import Qwen3TTSModel
        self.torch=torch
        torch.set_num_threads(4)
        gpu=torch.cuda.is_available()
        self.model=Qwen3TTSModel.from_pretrained(str(cfg.model),local_files_only=True,
              device_map="cuda:0" if gpu else "cpu",dtype=torch.bfloat16 if gpu else torch.float32,attn_implementation="sdpa")
        self.config=cfg;self.cast=cfg.cast
        anchor=self._reference(cfg.anchor_state)
        self.prompts={cfg.anchor_state:anchor}
        self.identity=anchor[0].ref_spk_embedding

    def _reference(self,state):
        import soundfile as sf
        y,sr=sf.read(self.cast/(state+".wav"),dtype="float32")
        return self.model.create_voice_clone_prompt(ref_audio=(y,sr),ref_text=self.config.ref_text(state))

    def _prompt(self,state):
        if state not in self.prompts:
            # Share the *same* speaker vector; the reference's acoustic tokens
            # carry phrasing and intensity, not the identity of a second actor.
            ref=self._reference(state)[0]
            self.prompts[state]=[replace(ref,ref_spk_embedding=self.identity)]
        return self.prompts[state]

    def speak(self,state,line):
        import numpy as np
        if state not in REFS or not isinstance(line,str) or not 1<=len(line)<=250 or any(c in line for c in "[]<>"):
            raise ValueError()
        prompt=self._prompt(state)
        self.torch.manual_seed(91)
        cap=min(410,max(115,len(line)*2+60))
        waves,sr=self.model.generate_voice_clone(text=line,language="Russian",voice_clone_prompt=prompt,
              non_streaming_mode=True,max_new_tokens=cap)
        y=np.asarray(waves[0],dtype=np.float32).reshape(-1)
        if sr!=24000 or not np.isfinite(y).all() or not .18<len(y)/sr<min(35.0,cap/12.0-.10):raise ValueError()
        # Trim only leading/trailing digital near-silence. Never cut internal pauses.
        n=240
        rms=np.sqrt(np.mean(y[:len(y)//n*n].reshape(-1,n)**2,axis=1))
        ix=np.flatnonzero(rms>max(.0012,float(rms.max())*.013))
        if not ix.size:raise ValueError()
        y=y[max(0,(ix[0]-7)*n):min(len(y),(ix[-1]+15)*n)]
        loud=rms[rms>max(.006,float(rms.max())*.12)]
        if not loud.size:raise ValueError()
        gain=min(.81/max(float(np.abs(y).max()),1e-6),float(np.clip(.112/np.sqrt(np.mean(loud**2)),.5,2)))
        raw=np.rint(np.clip(y*gain,-.99,.99)*32767).astype("<i2").tobytes()
        out=io.BytesIO()
        with wave.open(out,"wb") as w:w.setparams((1,2,24000,0,"NONE","not compressed"));w.writeframes(raw)
        return out.getvalue()

def packet(actor,raw):
    try:
        if len(raw)>8192:raise ValueError()
        state,line=json.loads(raw)
        return {"wav":base64.b64encode(actor.speak(state,line)).decode("ascii")}
    except Exception:
        return {"error":"voice-unavailable"}

def main():
    # Both Python prints and native-library stdout are kept off the audio protocol.
    proto=os.fdopen(os.dup(1),"wb",buffering=0)
    os.dup2(2,1)
    actor=LocalActor(ActorConfig.load(sys.argv[1]))
    for raw in sys.stdin.buffer:
        proto.write(json.dumps(packet(actor,raw)).encode("ascii")+b"\n")
        del raw

if __name__=="__main__":main()
