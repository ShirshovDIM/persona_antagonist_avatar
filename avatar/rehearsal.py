"""A Telegram-shaped rehearsal: real v3 dispatch, fake IDs, RAM only, no transport."""
from unittest.mock import patch

from .telegram_room import Binding


class Sink:
    def __init__(self):
        self.events=[]
        self.seq=1000

    def emit(self, payload):
        self.seq+=1
        self.events.append(payload)
        return {"message_id":self.seq}

    def call(self, method, payload):
        assert method=="sendMessage"
        return self.emit({"format":"text","text":payload["text"]})

    def upload(self,*args): raise AssertionError("No real upload in rehearsal")


class SocialWire:
    """Text-only fake Telegram transport for the DM + GroupRooms social rehearsal."""
    def __init__(self):
        self.sent = []

    def call(self, method, body):
        if method == "getChatAdministrators":
            return [{"status": "creator", "user": {"id": 11}}]
        if method == "getChatMember":
            return {"status": "member", "user": {"id": 77}}
        if method == "sendChatAction":
            return True
        assert method == "sendMessage", method
        self.sent.append(body["text"])
        return {"message_id": 500 + len(self.sent)}


class Rehearsal:
    def __init__(self, workplace, stage, override="auto", *, scene_id=None):
        self.bound=Binding(workplace,stage,offline=True,override=override,scene_id=scene_id)
        app=self.bound.app
        room=self.bound
        class DryPilot(app.Pilot):
            def _respond(self,fmt,answer,dest,work):
                choice=room.current.get()
                return self.api.emit({"mode":choice.mode,"reason":choice.reason,
                            "format":"text" if choice.guard=="stop" else ("circle" if fmt=="circle" else "voice"),
                            "text":answer})
        self.sink=Sink()
        config=app.Config("",frozenset({(-100011,None)}),frozenset({101}),"strict")
        self.pilot=DryPilot(config,self.sink,700,"avatar_test",started_at=0)
        self.turn=0

    def input(self,text,*,parent=None,topic=7,chat=-100011):
        self.turn+=1
        msg={"message_id":self.turn,"date":1700000000+self.turn,
             "chat":{"id":chat,"type":"supergroup"},"from":{"id":101,"is_bot":False},
             "is_topic_message":True,"message_thread_id":topic,"text":text}
        if parent is not None:
            msg["reply_to_message"]={"message_id":parent,"from":{"id":700}}
        before=len(self.sink.events)
        with patch.object(self.bound.app.time,"monotonic",return_value=1000+self.turn*10):
            self.pilot.handle(msg)
        return None if len(self.sink.events)==before else (self.sink.seq,self.sink.events[-1])


def demo(workplace,stage):
    run=Rehearsal(workplace,stage)
    scenario=[
        ("У двери было тихо.",False,7),
        ("/say@avatar_test У двери было тихо.",False,7),
        ("Ну конечно, сквозняк сам нажал кнопку лифта.",True,7),
        ("Докажите, что это не совпадение.",True,7),
        ("Именно.",True,7),
        ("Прекрати.",True,7),
    ]
    parent=None
    for line,reply,topic in scenario:
        result=run.input(line,parent=parent if reply else None,topic=topic)
        print("Участник:",line)
        if result is None: print("  — Молчит: к нему не обращались."); continue
        parent,event=result
        print(f"  [{event['mode']}; {event['format']}] {event['text']}")
