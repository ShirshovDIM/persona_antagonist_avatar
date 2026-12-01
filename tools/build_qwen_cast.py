"""Build six original actor references locally; never consumes human speech or Telegram messages.

For a new speaker, pass the project's approved synthetic anchor byte-for-byte and its
real transcript. With no --actor-id/--actor-text the old envelope workflow is preserved.
A finished manifest is published last; weights are local.
"""
import argparse
import hashlib
import io
import json
import re
from pathlib import Path
import subprocess
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from avatar.qwen_lines import REFS, prepare

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--actor",type=Path,required=True,help="The selected original synthetic mono PCM16 WAV")
    p.add_argument("--actor-id",help="Stable local casting label; used with --actor-text")
    p.add_argument("--actor-text",help="Exact transcript of that WAV, not its acting direction")
    p.add_argument("--model-dir",type=Path,required=True)
    p.add_argument("--out",type=Path,required=True,help="New operator-local directory")
    a=p.parse_args()
    if not a.actor.is_file() or a.out.exists():p.error("Supply the approved take and a new directory.")
    if (a.actor_id is None)!=(a.actor_text is None):p.error("Provide --actor-id and --actor-text together.")
    if a.actor_id is not None:
        if not re.fullmatch(r"[a-z][a-z0-9-]{0,39}",a.actor_id):p.error("Invalid casting label.")
        try:anchor_text=prepare(a.actor_text).display
        except ValueError as e:p.error(str(e))
        anchor="plain";meta={"version":2,"actor_id":a.actor_id,"plain_transcript":anchor_text}
    else:
        anchor="catch";anchor_text=REFS[anchor];meta={"version":1}
    import numpy as np
    import soundfile as sf
    import torch
    from qwen_tts import Qwen3TTSModel
    src,sr=sf.read(a.actor,dtype="float32")
    if (src.ndim!=1 or not 2<len(src)/sr<10 or not np.isfinite(src).all()
            or sf.info(a.actor).subtype!="PCM_16"):p.error("Expected a short mono PCM16 synthetic anchor.")
    torch.set_num_threads(4)
    gpu=torch.cuda.is_available()
    model=Qwen3TTSModel.from_pretrained(str(a.model_dir.resolve()),device_map="cuda:0" if gpu else "cpu",
          dtype=torch.bfloat16 if gpu else torch.float32,attn_implementation="sdpa",local_files_only=True)
    prompt=model.create_voice_clone_prompt(ref_audio=(src,sr),ref_text=anchor_text)
    a.out.mkdir(parents=True,exist_ok=False)
    cast={}
    for state,text in REFS.items():
        target=a.out/(state+".wav")
        if state==anchor:
            data=a.actor.read_bytes()
            with target.open("xb") as f:f.write(data)
        else:
            torch.manual_seed(91)
            waves,rate=model.generate_voice_clone(text=prepare(text).spoken,language="Russian",
                voice_clone_prompt=prompt,max_new_tokens=180,non_streaming_mode=True)
            y=np.asarray(waves[0],dtype=np.float32).reshape(-1)
            if not np.isfinite(y).all() or not 1<len(y)/rate<13:raise RuntimeError("Invalid reference")
            # Small reference-only timing cues. 'Curious' relies on an actual open
            # question; don't lift every word or lower pitch across the board.
            if a.actor_id is not None:
                # No pitch, EQ or tempo processing of the chosen actor. The five
                # examples are all spoken by that same original audition reference.
                with target.open("xb") as f:sf.write(f,y,rate,format="WAV",subtype="PCM_16")
            else:
                pace={"plain":1,"play":1.045,"curious":1,"explain":.97,"firm":1.025}[state]
                raw=io.BytesIO();sf.write(raw,y,rate,format="WAV",subtype="PCM_16")
                subprocess.run(["ffmpeg","-nostdin","-loglevel","error","-n","-i","pipe:0","-af",f"atempo={pace}",
                    "-ac","1","-ar","24000","-c:a","pcm_s16le",str(target)],input=raw.getvalue(),check=True,timeout=15)
            data=target.read_bytes()
        cast[state]=hashlib.sha256(data).hexdigest()
        print(state,round(sf.info(target).duration,2),flush=True)
    with (a.out/"cast.json").open("x",encoding="utf8") as f:
        json.dump({**meta,"sha256":cast},f,ensure_ascii=False,indent=2)

if __name__=="__main__":main()
