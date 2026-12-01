"""Package four operator-owned takes, with the same Telegram encoder as a live /say.

Runs locally: no TTS calls, model/key lookup, Telegram polling or playback.
Inputs are real recordings of the *same* line. Output must be a new folder.
"""
import argparse
import importlib.util
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import wave


def run(*args):
    return subprocess.run(args, check=True, capture_output=True, timeout=40)


def pcm_at_level(source, out):
    # Use a constant gain only. No pitch-shifting, time-stretch or compression;
    # preserve the breath, pauses and dynamics the listener is comparing.
    opts = ["ffmpeg","-hide_banner","-nostdin","-i",str(source),"-vn","-map","0:a:0"]
    log = run(*opts,"-af","loudnorm=I=-19:TP=-1.5:LRA=11:print_format=json","-f","null","-").stderr.decode("utf8","replace")
    data = json.loads(log[log.rindex("{"):log.rindex("}")+1])
    gain = min(-19.0-float(data["input_i"]),-1.5-float(data["input_tp"]))
    if not -40 < gain < 40:
        raise ValueError("Unreadable or silent sample")
    run(*opts,"-ac","1","-ar","48000","-af",f"volume={gain:.4f}dB","-c:a","pcm_s16le","-n",str(out))
    return round(gain,3)


def build(sources, out, v3):
    spec = importlib.util.spec_from_file_location("casting_media",v3/"pilot"/"media_tools.py")
    media = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(media)
    if out.exists():
        raise ValueError("Choose a new output folder; existing takes are not replaced.")
    if not all(path.is_file() for path in sources.values()):
        raise ValueError("Supply existing A, B, C and current voice recordings.")
    with TemporaryDirectory(prefix="fb-voice-casting-") as temp:
        work=Path(temp)
        report={}
        for label,src in sources.items():
            wav=work/(label+".wav")
            gain=pcm_at_level(src,wav)
            with wave.open(str(wav),"rb") as f:
                duration=f.getnframes()/f.getframerate()
                if not .3 <= duration <= 15:
                    raise ValueError("Use short 0.3–15 second takes for a fair listening test.")
            media.voice_message(wav,work/(label+".ogg"))
            report[label]={"duration_s":round(duration,3),"gain_db":gain}
        with wave.open(str(work/"blind.wav"),"wb") as reel:
            reel.setparams((1,2,48000,0,"NONE","not compressed"))
            for label in ("A","B","C"):
                if label!="A":
                    reel.writeframes(bytes(48000*2))  # one second of real silence, no music
                with wave.open(str(work/(label+".wav")),"rb") as take:
                    reel.writeframes(take.readframes(take.getnframes()))
        media.voice_message(work/"blind.wav",work/"blind.ogg")
        out.mkdir(parents=True)
        for label in ("A","B","C","current","blind"):
            (out/(label+".ogg")).write_bytes((work/(label+".ogg")).read_bytes())
    return report


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    for label in ("A","B","C","current"):
        p.add_argument("--"+label,type=Path,required=True)
    p.add_argument("--out",type=Path,required=True)
    p.add_argument("--v3",type=Path,default=Path(__file__).resolve().parents[2]/"antagonist-b-performance-v3")
    a=p.parse_args()
    print(json.dumps(build({k:getattr(a,k) for k in ("A","B","C","current")},a.out,a.v3),indent=2))
