"""Atomically mark a *local* note pack ready after a checked render and Telegram rehearsal. No upload."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import uuid
from cues import FRAMES,FPS


def manifest(work,pack):
    checked=json.loads((work/"acting-check.json").read_text(encoding="utf8"))
    events=json.loads((work/"show-lines.json").read_text(encoding="utf8"))
    if set(checked)!=set(FRAMES):raise ValueError("Missing contact checks")
    hashes={}
    for key,count in FRAMES.items():
        name=key+".mp4";clip=pack/name
        if not any(turn.get("kind")=="video" and turn.get("value")==name for turn in events[key]):
            raise ValueError("Missing fake-Telegram upload: "+key)
        streams=json.loads(subprocess.check_output(["ffprobe","-v","error","-show_streams","-of","json",str(clip)]))["streams"]
        if (len(streams)!=2 or streams[0]["codec_name"]!="h264" or streams[1]["codec_name"]!="aac"
            or (streams[0]["width"],streams[0]["height"])!=(512,512)
            or int(streams[0]["nb_frames"])!=count or abs(float(streams[1]["duration"])-count/FPS)>.06):
            raise ValueError("Wrong note format: "+key)
        subprocess.run(["ffmpeg","-nostdin","-v","error","-xerror","-i",str(clip),"-f","null","-"],check=True)
        hashes[name]=hashlib.sha256(clip.read_bytes()).hexdigest()
    return {"pack":"hands-v2","sha256":hashes}


def publish(work,pack):
    m=manifest(work,pack);out=pack/"READY"
    if out.exists():
        if json.loads(out.read_text(encoding="utf8"))!=m:raise ValueError("Refusing to change an already-live pack")
        return
    tmp=pack/("validated-"+uuid.uuid4().hex+".tmp")
    with tmp.open("x",encoding="utf8") as w:
        json.dump(m,w);w.flush();os.fsync(w.fileno())
    tmp.rename(out)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("work",type=Path);p.add_argument("pack",type=Path)
    a=p.parse_args();publish(a.work,a.pack);print("Local pack ready; no Telegram messages sent.")
