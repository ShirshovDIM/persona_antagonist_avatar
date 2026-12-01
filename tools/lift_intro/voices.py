"""Three original lines. The two people are separate synthetic actors, not pitch variants."""
import argparse
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT))


def passenger(model_dir, out):
    import numpy as np
    import torch
    import soundfile as sf
    from qwen_tts import Qwen3TTSModel
    torch.set_num_threads(6)
    torch.manual_seed(1939)
    model = Qwen3TTSModel.from_pretrained(str(model_dir),local_files_only=True,device_map="cpu",
                                          dtype=torch.bfloat16,attn_implementation="sdpa")
    codec=model.model.speech_tokenizer
    codec.model.to(device="cpu",dtype=torch.float32)
    codec.device=torch.device("cpu")
    wav,sr=model.generate_voice_design(text="Придержите, пожалуйста!",language="Russian",
        instruct="An original adult Russian woman speaking in her everyday, natural Moscow voice. She is a few steps from the elevator. A quick friendly request to a stranger, on one breath, with a tiny bit of urgency. Ordinary conversational volume, not a stage performance.",
        non_streaming_mode=True,max_new_tokens=76)
    y=np.asarray(wav[0],dtype=np.float32).reshape(-1)
    if not np.isfinite(y).all() or not .6<len(y)/sr<3.6:
        raise ValueError("Invalid passenger line")
    with out.open("xb") as f:sf.write(f,y,sr,format="WAV",subtype="PCM_16")


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("out",type=Path)
    p.add_argument("--passenger-model",type=Path,required=True)
    p.add_argument("--worker",action="store_true")
    a=p.parse_args();folder=a.out.resolve();model=a.passenger_model.resolve()
    if a.worker:
        passenger(model,folder/"passenger.wav")
    else:
        from avatar.qwen_voice import QwenVoice,select_config,_environment
        folder.mkdir(exist_ok=True,parents=True)
        cfg=select_config("qwen")
        if cfg.actor_id!="kromka-b":raise ValueError("Expected the cast synthetic actor Kromka-B.")
        actor=QwenVoice(cfg,timeout=240)
        try:
            for name,line,mode in (("hold","Держу.","plain"),("button","Кнопку держу.","catch")):
                if not (folder/(name+".wav")).exists():actor.synthesize(line,folder/(name+".wav"),state=mode)
        finally:actor.close()
        if not (folder/"passenger.wav").exists():
            subprocess.run([str(cfg.python),"-B","-X","utf8",__file__,str(folder),"--passenger-model",str(model),
                            "--worker"],env=_environment(cfg),timeout=360,check=True)
