"""A local actor process shared by DM and authorised rooms; no Telegram/cloud credentials."""
import atexit
import base64
from dataclasses import dataclass
import hashlib
import io
import json
import os
from pathlib import Path
import queue
import re
import subprocess
import sys
import threading
import wave

from .qwen_lines import REFS, prepare

ROOT=Path(__file__).resolve().parents[1]
DEFAULT_CONFIG=Path(os.getenv("LOCALAPPDATA") or Path.home()/".local"/"share")/"PersonaAntagonistAvatar"/"voice"/"qwen.json"
MAX_PACKET=3_000_000

class VoiceUnavailable(RuntimeError):pass

@dataclass(frozen=True)
class ActorConfig:
    file: Path
    python: Path
    model: Path
    cast: Path
    paths: tuple
    actor_id: str
    anchor_state: str
    anchor_text: str

    def ref_text(self,state):
        return self.anchor_text if state==self.anchor_state else REFS[state]

    @classmethod
    def load(cls,path):
        try:
            path=Path(path).expanduser().resolve()
            def small(p):
                if p.stat().st_size>65536: raise ValueError()
                return json.loads(p.read_text(encoding="utf-8-sig"))
            obj=small(path)
            def local(v):
                if not isinstance(v,str) or not v:raise ValueError()
                p=Path(v).expanduser()
                return (path.parent/p).resolve()
            if obj["version"]!=1:raise ValueError()
            py,model,cast=local(obj.get("python",sys.executable)),local(obj["model_dir"]),local(obj["cast_dir"])
            pp=obj.get("python_paths",[])
            if not isinstance(pp,list) or len(pp)>8:raise ValueError()
            pp=tuple(local(p) for p in pp)
            if (not py.is_file() or not all(p.is_dir() for p in pp)
                    or small(model/"config.json").get("tts_model_type")!="base"
                    or not all(p.is_file() for p in (model/"model.safetensors",model/"speech_tokenizer/model.safetensors"))):
                raise ValueError()
            manifest=small(cast/"cast.json")
            hashes=manifest["sha256"]
            if set(hashes)!=set(REFS) or len(set(hashes.values()))!=len(REFS):raise ValueError()
            if manifest["version"]==1:
                actor_id,anchor,transcript="legacy","catch",REFS["catch"]
            elif manifest["version"]==2:
                actor_id,anchor=manifest["actor_id"],"plain"
                if not re.fullmatch(r"[a-z][a-z0-9-]{0,39}",actor_id):raise ValueError()
                transcript=prepare(manifest["plain_transcript"]).display  # exact words, no respelling
            else:raise ValueError()
            if "expected_anchor_sha256" in obj and obj["expected_anchor_sha256"]!=hashes[anchor]:raise ValueError()
            for name in REFS:
                wav=cast/(name+".wav")
                if wav.stat().st_size>5_000_000 or hashlib.sha256(wav.read_bytes()).hexdigest()!=hashes[name]:raise ValueError()
                with wave.open(str(wav),"rb") as w:
                    if not (w.getnchannels()==1 and w.getsampwidth()==2 and 1<=w.getnframes()/w.getframerate()<=15):raise ValueError()
            return cls(path,py,model,cast,pp,actor_id,anchor,transcript)
        except (OSError,ValueError,KeyError,TypeError,wave.Error,EOFError):
            raise VoiceUnavailable("Check the local Qwen config, Base weights and six signed-off actor WAVs.") from None

def select_config(provider="auto",path=None):
    path=path or os.getenv("ANTAGONIST_QWEN_CONFIG")
    if provider=="speechkit":return None
    if provider not in ("auto","qwen"):raise VoiceUnavailable("Unknown voice provider.")
    if provider=="auto" and path is None and not DEFAULT_CONFIG.exists():return None
    return ActorConfig.load(path or DEFAULT_CONFIG)

def _environment(config):
    keep={"SYSTEMROOT","WINDIR","PATH","PATHEXT","COMSPEC","TEMP","TMP","TMPDIR","LD_LIBRARY_PATH",
          "HOME","USERPROFILE","HOMEDRIVE","HOMEPATH","LOCALAPPDATA","APPDATA","PROGRAMDATA",
          "PROGRAMFILES","PROGRAMFILES(X86)","CUDA_PATH","CUDA_VISIBLE_DEVICES","CUDA_CACHE_PATH","NUMBA_CACHE_DIR"}
    env={k:v for k,v in os.environ.items() if k.upper() in keep}
    env.update(PYTHONPATH=os.pathsep.join(map(str,config.paths)),HF_HUB_OFFLINE="1",TRANSFORMERS_OFFLINE="1",
               PYTHONIOENCODING="utf-8",PYTHONDONTWRITEBYTECODE="1",TOKENIZERS_PARALLELISM="false")
    return env

def _pump(stream,out):
    try:
        while True:
            line=stream.readline(MAX_PACKET+1)
            if not line or len(line)>MAX_PACKET:break
            out.put(line)
    except (OSError,ValueError):pass
    finally:out.put(None)

class QwenVoice:
    def __init__(self,config,*,timeout=95,idle_seconds=180):
        self.config,self.timeout,self.idle=config,timeout,idle_seconds
        self._proc=self._timer=None
        self._lock=threading.Lock()
        atexit.register(self.close)

    def _stop(self):
        if self._timer:self._timer.cancel();self._timer=None
        p,self._proc=self._proc,None
        if p is None:return
        try:
            if p.stdin:p.stdin.close()
            p.wait(timeout=2)
        except (OSError,subprocess.TimeoutExpired):
            if p.poll() is None:
                p.kill()
                p.wait(timeout=5)
        finally:
            if p.stdout:p.stdout.close()

    def close(self):
        with self._lock:self._stop()

    def _start(self):
        self._proc=subprocess.Popen([str(self.config.python),"-B","-X","utf8","-m","avatar.qwen_worker",str(self.config.file)],
            cwd=ROOT,env=_environment(self.config),stdin=subprocess.PIPE,stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
        self._replies=queue.SimpleQueue()
        threading.Thread(target=_pump,args=(self._proc.stdout,self._replies),daemon=True).start()

    def _release_idle(self,timer):
        with self._lock:
            if self._timer is timer:self._stop()

    def synthesize(self,text,destination,*,state):
        try:
            line=prepare(text).spoken
            if state not in REFS:raise ValueError()
        except (TypeError,ValueError):
            raise VoiceUnavailable("Expected a short plain actor line.") from None
        with self._lock:
            try:
                if self._timer:self._timer.cancel();self._timer=None
                if self._proc is None or self._proc.poll() is not None:
                    self._stop();self._start()
                self._proc.stdin.write((json.dumps([state,line],ensure_ascii=True)+"\n").encode("ascii"))
                self._proc.stdin.flush()
                packet=self._replies.get(timeout=self.timeout)
                if not packet:raise ValueError()
                data=base64.b64decode(json.loads(packet)["wav"],validate=True)
                with wave.open(io.BytesIO(data),"rb") as w:
                    if (w.getnchannels(),w.getsampwidth(),w.getframerate())!=(1,2,24000) or not .16<w.getnframes()/24000<=36:raise ValueError()
                with Path(destination).open("xb") as f:f.write(data)
            except (KeyError,TypeError,ValueError,OSError,EOFError,queue.Empty,wave.Error,subprocess.SubprocessError):
                self._stop()
                raise VoiceUnavailable("Local voice unavailable; use the original text.") from None
            t=threading.Timer(self.idle,lambda:self._release_idle(t))
            t.daemon=True;self._timer=t;t.start()
