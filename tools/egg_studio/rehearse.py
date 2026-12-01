"""Replay the Telegram message handlers with invented users and a local recording transport."""
import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from avatar.group_room import GroupRooms
from avatar.media_direction import MediaDirection
from avatar.private_dialog import PrivateDialog, digest
from avatar.private_service import dispatch_update
from avatar.telegram_room import Binding
from avatar.v3 import Stage
from avatar.workplace import Workplace


class Wire:
    def __init__(self):
        self.sent=[]; self.mid=200; self.fail=None

    def event(self,kind,value,body):
        self.mid+=1
        self.sent.append({"kind":kind,"value":value,"id":self.mid,"dest":dict(body)})
        return {"message_id":self.mid}

    def call(self,method,body):
        if method=="getChatAdministrators":return [{"status":"creator","user":{"id":11}}]
        if method=="getChatMember":return {"status":"member","user":{"id":77}}
        if method=="sendChatAction":return True
        if method!="sendMessage":raise AssertionError(method)
        return self.event("text",body["text"],body)

    def upload(self,method,field,path,mime,body):
        if self.fail:raise self.fail
        assert (method,field,mime)==("sendVideoNote","video_note","video/mp4")
        with path.open("rb") as f:assert f.read(8)[4:]==b"ftyp"
        return self.event("video",path.name,body)


class Table:
    def __init__(self,stage=None):
        self.now=11000;self.mid=0;self.api=Wire()
        self.b=Binding(Workplace.load(),stage or Stage(),offline=True)
        self.dm=PrivateDialog(self.b,self.api,"rehearsal_bot",digest("sample_rehearsal_ticket_0000"),clock=lambda:self.now,
                              delivery=MediaDirection(clock=lambda:self.now,rng=lambda:1.0))
        self.rooms=GroupRooms(self.b,self.api,bot_id=77,username="rehearsal_bot",owner=lambda:self.dm.owner,
                              clock=lambda:self.now,wall=lambda:self.now)
        self.now+=1
        self.send("/start sample_rehearsal_ticket_0000",private=True,uid=11)

    def activate(self,topic=7):
        return self.send("/start@rehearsal_bot "+self.rooms.invite(11),uid=11,topic=topic)

    def send(self,text,*,private=False,uid=12,topic=7,reply=None,extra=None):
        self.mid+=1;self.now+=1
        msg={"message_id":self.mid,"date":int(self.now),"text":text,"from":{"id":uid,"is_bot":False}}
        if private:msg["chat"]={"type":"private","id":uid}
        else:msg.update(chat={"type":"supergroup","id":-41},message_thread_id=topic,is_topic_message=True)
        if reply is not None:
            msg["reply_to_message"]={"from":{"id":77,"is_bot":True},"message_id":reply,"chat":msg["chat"]}
            if not private:msg["reply_to_message"].update(message_thread_id=topic,is_topic_message=True)
        if extra:msg.update(extra)
        n=len(self.api.sent)
        dispatch_update(self.dm,self.rooms,{"message":msg})
        return self.api.sent[-1] if len(self.api.sent)>n else None


def scenes():
    table=Table(); out={}
    def public(e):return {k:e[k] for k in ("kind","value")}
    for key,line in (("tea","А чай ты в ней как пьёшь?"),("senior","Позови старшего.")):
        # Separate conversations: never fudge the shared automatic media quota.
        t=Table(table.b.stage)
        result=t.send(line,private=True,uid=11)
        assert result and result["value"]==key+".mp4"
        out[key]=[{"who":"Собеседник","line":line},{"who":"Антагонист",**public(result)}]
        if key=="senior":
            encore=t.send("/circle А директор есть?",private=True,uid=11,reply=result["id"])
            assert encore["kind"]=="video" and encore["value"]=="director.mp4"
            out["director"]=[{"who":"Собеседник","line":"А директор есть?"},{"who":"Антагонист",**public(encore)}]
    t=table;invited=t.activate()
    # The published intro shows a reply in a group, not a DM dressed up as one.
    group=Table(table.b.stage); opening=group.activate()
    request="Позови старшего."
    show=group.send(request,reply=opening["id"])
    assert (show["kind"],show["value"])==("video","senior.mp4")
    out["group_senior"]=[{"who":"Собеседник","line":request},{"who":"Антагонист",**public(show)}]
    q="Я через пять минут."
    ack=t.send(q,reply=invited["id"]);assert ack["value"]=="Подожду."
    t.now+=300
    more="Ещё пять минут."
    end=t.send(more,reply=ack["id"])
    assert (end["kind"],end["value"])==("video","wait.mp4")
    out["wait"]=[{"who":"Маша","line":q},{"who":"Антагонист",**public(ack)},
                 {"later_minutes":5},{"who":"Маша","line":more},{"who":"Антагонист",**public(end)}]
    return out


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("report",type=Path)
    args=p.parse_args();args.report.write_text(json.dumps(scenes(),ensure_ascii=False,indent=2),encoding="utf8")
    print("OK: private scenes, group intro and two-turn group callback; no Telegram connection.")
