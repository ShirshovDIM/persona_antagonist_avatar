"""Operator rehearsal: actual paired-DM command, provider and Opus; entirely fake Telegram.

Scripted dialogue answers isolate acting from chat model variability. --circle adds
one real Blender video note. Only these public, synthetic prompts are saved.
"""
import argparse
import json
from pathlib import Path
import shutil
import subprocess
import sys
import time
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from avatar.private_dialog import PrivateDialog, digest
from avatar.qwen_voice import ActorConfig, QwenVoice
from avatar.telegram_room import Binding
from avatar.v3 import Stage,DEFAULT_V3
from avatar.workplace import Workplace

CASES=[
    ("plain","Чаю хочешь?","Мне без сахара. И чашку побольше, пожалуйста."),
    ("catch","Я не открывал конверт.","Я нарочно оставил край открытым. А теперь он заклеен."),
    ("play","У лифта опять выходной?","Третий за неделю. Мне бы его профсоюз."),
    ("curious","Нашёл записку у стойки.","А где она лежала: под ключами или сверху?"),
    ("explain","Объясни, почему так.","Сначала погас свет. Потом щёлкнул замок. Не наоборот."),
    ("firm","А можно я тебя перебью?","Дай мне договорить. Потом твоя очередь."),
]

class Recorder:
    def __init__(self,folder):self.folder=folder;self.path=None;self.method=None;self.n=0
    def call(self,name,params,**kw):
        self.n+=1;return {"message_id":self.n}
    def upload(self,method,field,path,mime,dest):
        self.path=self.folder/(self.name+path.suffix);self.method=method
        with path.open("rb") as src,self.path.open("xb") as dst:shutil.copyfileobj(src,dst)
        self.n+=1;return {"message_id":self.n}

class Observe:
    def __init__(self,actor):self.actor=actor;self.state=None
    def synthesize(self,line,path,*,state):
        self.state=state
        self.actor.synthesize(line,path,state=state)
    def close(self):self.actor.close()

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--qwen-config",type=Path,required=True)
    p.add_argument("--out",type=Path,required=True)
    p.add_argument("--v3",type=Path,default=DEFAULT_V3)
    p.add_argument("--circle",action="store_true")
    a=p.parse_args();a.out.mkdir(parents=True,exist_ok=False)
    actor=Observe(QwenVoice(ActorConfig.load(a.qwen_config)))
    binding=Binding(Workplace.load(),Stage(a.v3),offline=True,actor=actor)
    api=Recorder(a.out);invite="synthetic-rehearsal-invite-xxxxxxx"
    dm=PrivateDialog(binding,api,"test_avatar",digest(invite))
    def send(n,text):
        dm.handle({"chat":{"type":"private","id":91},"from":{"id":91,"is_bot":False},
                   "message_id":n,"text":text})
    send(1,"/start "+invite)
    cases=[(*c,"say") for c in CASES]
    if a.circle:cases.append(("plain","Чай ещё остался?","Мне без сахара.","circle"))
    rows=[]
    try:
        for i,(state,line,answer,fmt) in enumerate(cases,2):
            start=time.monotonic()
            api.name=state if fmt=="say" else "circle";api.path=actor.state=None
            with patch("avatar.dialogue_v2.reply",return_value=answer):
                send(i,"/"+fmt+" "+line)
            assert actor.state==state and api.path,(state,actor.state,"voice did not reach upload")
            assert api.method==("sendVoice" if fmt=="say" else "sendVideoNote")
            streams=json.loads(subprocess.check_output(["ffprobe","-v","error","-show_entries",
                "stream=codec_name,channels,sample_rate,duration,width,height","-of","json",str(api.path)]))["streams"]
            if fmt=="say":assert len(streams)==1 and (streams[0]["codec_name"],streams[0]["channels"])==("opus",1)
            else:assert {s["codec_name"] for s in streams}=={"h264","aac"}
            row=dict(state=state,answer=answer,file=api.path.name,method=api.method,
                wall_s=round(time.monotonic()-start,2),streams=streams)
            rows.append(row)
            print(state,api.method,row["wall_s"],flush=True)
    finally:
        actor.close()
        with (a.out/"report.json").open("x",encoding="utf8") as f:json.dump(rows,f,ensure_ascii=False,indent=2)

if __name__=="__main__":main()
