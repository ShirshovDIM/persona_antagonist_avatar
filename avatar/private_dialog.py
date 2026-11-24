"""Single, opt-in private dialog. No group handling, outgoing greetings or chat transcripts on disk."""
from .director import Choice, STOP
from .media_direction import MediaDirection
from .telegram_episode import PanelEpisode
from . import dialogue_v2, speech_style, visible_dialogue
from collections import deque
from contextlib import suppress
import hashlib
import hmac
from pathlib import Path
import re
from tempfile import TemporaryDirectory
import time

INVITE_SECONDS = 30*60
HISTORY_SECONDS = 15*60
HISTORY_TURNS = 16
IDLE_SECONDS = 2*60*60
CODE = re.compile(r"[a-zA-Z0-9_-]{24,64}")
GROUP_CODE=re.compile(r"g_[A-Za-z0-9_-]{20,62}")
CMD = re.compile(r"/([A-Za-z]+)(?:@([A-Za-z0-9_]+))?(?:\s+([\s\S]*))?")
WELCOME = "Я слушаю."
GUIDE = ("Можно просто писать. /text - только текст; /auto - иногда голос или кружок. "
         "/say и /circle - выбрать формат. /episode - сыграть сцену со щитком. "
         "/group - подключить группу. /stop - закончить сессию.")
FLASH_NOTICE = ("В этой тестовой личке часть ответов генерирует Yandex AI Studio. "
                "Туда передаётся текст и недавний контекст. Не присылайте чувствительные данные.")


def digest(text):
    return hashlib.sha256(text.encode("ascii")).hexdigest()


class PrivateDialog:
    def __init__(self,binding,api,username,invitation_hash,*,clock=time.monotonic,delivery=None,
                 group_inviter=None,responder=None):
        if not re.fullmatch(r"[0-9a-f]{64}",invitation_hash): raise ValueError("Invalid invitation")
        self.b=binding; self.app=binding.app; self.api=api; self.name=username.lower()
        self.clock=clock; self.born=clock(); self.last_activity=self.born
        self.secret=invitation_hash; self.owner=None; self.last_mid=0; self.done=False
        self.history=deque(maxlen=HISTORY_TURNS); self.recent_mode=binding.fallback
        self.latest_kept=True
        self.media=delivery if delivery is not None else MediaDirection(clock=clock)
        self.group_inviter=group_inviter
        self.responder=responder
        self.automatic=True
        self.turns=deque(); self.media_turns=deque(); self.warned=-float("inf")
        cfg=self.app.Config("",frozenset(),frozenset(),"strict")
        self.perform=self.app.Pilot(cfg,api,0,username)
        self.ended_reason=None
        self.episode=PanelEpisode(api,binding.stage,self.app.TelegramError,clock=clock)

    def finish(self,why):
        self.ended_reason=why;self.done=True;self.secret=None;self.owner=None
        self.history.clear();self.turns.clear();self.media_turns.clear();self.media.reset()
        self.episode.clear()

    def tick(self):
        now=self.clock()
        if self.done:return
        if self.owner is None and now-self.born>=INVITE_SECONDS: self.finish("invite-expired")
        elif self.owner is not None:
            while self.history and now-self.history[0][0]>=HISTORY_SECONDS:self.history.popleft()
            if now-self.last_activity>=HISTORY_SECONDS:self.recent_mode=self.b.fallback
            if now-self.last_activity>=IDLE_SECONDS:self.finish("idle-expired")

    def text(self,dest,line):
        return self.api.call("sendMessage",{**dest,"text":line})

    def record(self,line,answer,keep):
        self.latest_kept=keep
        if keep:
            self.history.append((self.clock(),line,answer))

    def handle_callback(self, query):
        self.tick()
        if not self.done and self.episode.callback(self.owner, query):
            self.last_activity=self.clock()
            self.media.note_manual("circle")

    def handle(self,msg):
        self.tick()
        if self.done or not isinstance(msg,dict):return
        chat=msg.get("chat"); sender=msg.get("from")
        if (not isinstance(chat,dict) or chat.get("type")!="private" or not isinstance(sender,dict)
                or sender.get("is_bot") is not False or any(msg.get(k) for k in ("sender_chat","business_connection_id","via_bot"))):return
        uid=sender.get("id"); mid=msg.get("message_id")
        if (type(uid) is not int or uid<=0 or type(chat.get("id")) is not int or chat["id"]!=uid
                or type(mid) is not int or mid<=0):return
        raw=msg.get("text"); raw=raw.strip() if isinstance(raw,str) else ""
        cmd=CMD.fullmatch(raw) if raw.startswith("/") else None
        if raw.startswith("/") and (not cmd or (cmd[2] and cmd[2].lower()!=self.name)):return
        name=cmd[1].lower() if cmd else None; arg=(cmd[3] or "").strip() if cmd else ""
        # A genuine DM, not a stack of re-quoted message headers. Group
        # threading is a separate path and is unchanged.
        dest={"chat_id":uid}
        if self.owner is None:
            # No first-writer-wins fallback. Only someone with the out-of-band invite can bind.
            if (name!="start" or any(msg.get(k) for k in ("forward_origin","forward_date","is_automatic_forward"))
                    or not CODE.fullmatch(arg) or not hmac.compare_digest(digest(arg),self.secret)):return
            if self.responder is not None:
                self.text(dest,FLASH_NOTICE)
            self.secret=None; self.owner=uid; self.last_activity=self.clock(); self.last_mid=mid
            self.text(dest,WELCOME);return
        if self.owner!=uid or mid<=self.last_mid:return
        self.last_mid=mid
        if not raw and not isinstance(msg.get("voice"),dict):return
        if name=="stop" or (not name and STOP.fullmatch(raw)):
            self.finish("stopped-by-participant");self.text(dest,"Хорошо. На этом всё.");return
        if name=="start" and arg:return  # Never pass a start payload on to TTS, history or the LLM.
        now=self.clock(); self.last_activity=now
        while self.turns and now-self.turns[0]>=60:self.turns.popleft()
        while self.media_turns and now-self.media_turns[0]>=3600:self.media_turns.popleft()
        wants_episode=name=="episode" and not arg
        requested_media=2 if wants_episode else int(name in ("say","circle"))
        if len(self.turns)>=15 or (requested_media and len(self.media_turns)+requested_media>12):
            if now-self.warned>=30:self.warned=now;self.text(dest,"Дайте мне немного времени. Вернёмся к этому чуть позже.")
            return
        self.turns.append(now)
        if self.responder is not None and (
                msg.get("forward_origin") is not None or msg.get("forward_date") is not None
                or msg.get("is_automatic_forward")):
            # Do not add a forwarded message from another chat to the AI Studio context.
            self.text(dest, "Пересылки здесь не принимаю. Напишите от себя.");return
        if wants_episode:
            if any(msg.get(k) is not None for k in ("forward_origin","forward_date")) or msg.get("is_automatic_forward"):
                return
            if self.episode.start(uid):
                self.media_turns.extend((now,now))
                self.media.note_manual("circle")
            return
        if name=="group" and not arg:
            if any(msg.get(k) for k in ("forward_origin","forward_date","is_automatic_forward")):return
            if self.group_inviter is None:
                self.text(dest,"Подключение групп здесь не запущено.");return
            try:code=self.group_inviter(uid)
            except ValueError:
                self.text(dest,"Приглашение не выпущено. Проверьте, разрешено ли боту вступать в группы, или отключите одну из подключённых групп.");return
            if not isinstance(code,str) or not GROUP_CODE.fullmatch(code):
                self.text(dest,"Не получилось выпустить приглашение.");return
            link=f"https://t.me/{self.name}?startgroup={code}"
            note="Выберите группу, где вы админ. Добавьте меня обычным участником. Ссылка одноразовая, на 10 минут.\n\n"
            topic=f"\n\nДля конкретной темы сначала добавьте меня вручную, затем отправьте в той теме от своего имени:\n/start@{self.name} {code}"
            self.api.call("sendMessage",{**dest,"text":note+link+topic,"link_preview_options":{"is_disabled":True}})
            return
        if name in ("text","auto") and not arg:
            self.automatic=(name=="auto")
            self.text(dest,"Хорошо. Только текст." if not self.automatic else
                      "Договорились. Иногда голосом или кружком.")
            return
        if name in ("help","start") or (name and name not in ("say","circle")):
            self.text(dest,GUIDE);return
        if name in ("say","circle"):self.media_turns.append(now)
        initial=self.b.current.set(Choice(self.recent_mode,"личная сессия"))
        try:
            with TemporaryDirectory(prefix="fb-private-") as tmp:
                work=Path(tmp)
                if name and not arg:
                    mode=self.recent_mode
                    self.media.note_manual(name)
                    if name=="circle":
                        self.api.upload("sendVideoNote","video_note",self.b.stage.stocks[mode],"video/mp4",dest)
                    else:
                        voice=work/"approved.ogg"; source=self.b.stage.root/"audio"/f"{mode}-kirill-strict.mp3"
                        try:self.app.voice_message(source,voice)
                        except (self.app.MediaError,OSError):
                            self.text(dest,self.b.stage.lines[mode]["text"]);return
                        self.api.upload("sendVoice","voice",voice,"audio/ogg",dest)
                    return
                if name: line=arg[:600]
                elif raw: line=raw[:600]
                else:
                    line=self.perform._read_voice(msg["voice"],work)
                    if not line: self.text(dest,self.app.NO_AUDIO);return
                prior=[(u,a) for _,u,a in self.history]
                rules=self.b.stage.rules
                guard=dialogue_v2.classify_guard(rules,line)
                if (guard is None or guard in dialogue_v2.BIO_GUARDS) and (query:=visible_dialogue.intent(rules._clean(line,600))):
                    # Neither the incoming quote request nor the literal reply
                    # is interpreted by the model or sent to cloud speech.
                    answer=visible_dialogue.render(query,prior,latest_kept=self.latest_kept)
                    self.media.choose(line,answer,requested="text")
                    self.text(dest,answer);self.record(line,answer,True);return
                # A typing/upload hint is best-effort, sent only to the authenticated DM.
                with suppress(self.app.TelegramError,OSError):
                    action="typing" if guard else {"say":"record_voice","circle":"record_video_note"}.get(name,"typing")
                    self.api.call("sendChatAction",{"chat_id":uid,"action":action})
                respond = self.b.reply if self.responder is None else self.responder
                try: answer=self.app.clip_reply(speech_style.delivery(respond(line,prior)))
                except self.app.persona.PersonaError:
                    self.text(dest,self.app.UNAVAILABLE);return
                choice=self.b.current.get()
                if choice.guard=="stop":
                    self.finish("stopped-by-participant");self.text(dest,answer);return
                # Decide only after we have a real answer. Commands and automatic
                # deliveries use that exact line, never a generic stock take.
                fmt=self.media.choose(line,answer,choice,requested=name or "auto",
                                      enabled=self.automatic)
                if fmt=="text":
                    self.text(dest,answer)
                else:
                    if not name:
                        with suppress(self.app.TelegramError,OSError):
                            self.api.call("sendChatAction",{"chat_id":uid,"action":
                                          "record_video_note" if fmt=="circle" else "record_voice"})
                    self.perform._respond("circle" if fmt=="circle" else "say",answer,dest,work)
                if choice.guard is None: self.recent_mode=choice.mode
                self.record(line,answer,dialogue_v2.can_remember(choice.guard))
        finally:
            self.b.current.reset(initial)
