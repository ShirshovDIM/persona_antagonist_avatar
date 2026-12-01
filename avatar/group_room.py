"""Ephemeral, explicitly addressed Telegram group scopes for one paired owner.

The service calls this alongside its DM handler from the same polling loop.
Never poll, register commands, change Telegram settings, or persist data here.
"""
from __future__ import annotations

from collections import OrderedDict, deque
from dataclasses import dataclass, field
import hashlib
import hmac
import re
import secrets
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import RLock
import time
import unicodedata

from .director import Choice
from . import dialogue_v2, egg_notes, social_play, speech_style, turn_order, visible_dialogue
from .media_direction import wants_text


INVITE_SECONDS = 10 * 60
MAX_SCOPES = 3
MAX_MESSAGE_AGE = 3 * 60
HISTORY_SECONDS = 15 * 60
HISTORY_BRANCHES = 24
HISTORY_TURNS = 6
MEDIA_PER_HOUR = 4
MEDIA_INTERVAL = 75
TURNS_PER_MINUTE = 18

_COMMAND = re.compile(
    r"/([a-z]+)@([A-Za-z0-9_]{5,32})(?:\s+([\s\S]*))?\Z", re.ASCII | re.IGNORECASE
)
_TOKEN = re.compile(r"g_[A-Za-z0-9_-]{32}\Z", re.ASCII)
_EMBEDDED_TOKEN = re.compile(r"g_[A-Za-z0-9_-]{32}", re.ASCII)
_GROUPS = frozenset({"group", "supergroup"})
_FILTER = ("forward_origin", "forward_date", "sender_chat", "business_connection_id", "via_bot")
_FILTER_FLAGS = ("is_automatic_forward", "is_from_offline")
_RESPONSE_MODES = {"ask": "text", "say": "say", "circle": "circle"}
_DEFINITE_MEDIA_REJECTIONS = frozenset({"Telegram HTTP 400.", "Telegram HTTP 403.", "Telegram HTTP 413."})


def _contains_token(line: str) -> bool:
    normalized = unicodedata.normalize("NFKC", line)
    # At minimum catch the forms that the dialogue engine would normalize to
    # the real credential (e.g. full-width g or hidden zero-width controls).
    visible = "".join(char for char in normalized if not unicodedata.category(char).startswith("C"))
    return bool(_EMBEDDED_TOKEN.search(visible))


def _token_digest(value: str) -> bytes:
    return hashlib.sha256(value.encode("ascii")).digest()


@dataclass(frozen=True, slots=True)
class _Pending:
    owner: int
    expiry: float
    digest: bytes = field(repr=False)


@dataclass(slots=True)
class _Delivered:
    stamp: float
    pairs: tuple[tuple[str, str], ...]
    prop: str  # blank for recall, serious turns, etc., even if pairs includes an earlier joke


@dataclass(slots=True)
class _Room:
    owner: int
    activated_at: int
    last_id: int
    # Exact scope in the outer map; both author and answered bot message in this map.
    history: OrderedDict[tuple[int, int], _Delivered] = field(default_factory=OrderedDict, repr=False)
    # Tone requests apply even to a different /ask branch *by this speaker*.
    # No text, nicknames or cross-topic profiles; same RAM budget as the branches.
    tones: OrderedDict[int, tuple[float, str]] = field(default_factory=OrderedDict, repr=False)
    eggs: egg_notes.EggBook = field(default_factory=egg_notes.EggBook,repr=False)


class GroupRooms:
    def __init__(self, binding, api, *, bot_id, username, owner, can_join=True,
                 clock=time.monotonic, wall=time.time, enlist=None, dismiss=None, capacity=MAX_SCOPES):
        if type(bot_id) is not int or bot_id <= 0:
            raise ValueError("Invalid bot identity.")
        if not isinstance(username, str) or not re.fullmatch(r"[A-Za-z0-9_]{5,32}", username):
            raise ValueError("Invalid bot username.")
        self.b = binding
        self.app = binding.app
        self.api = api
        self.bot_id = bot_id
        self.username = username.lower()
        self._owner = owner
        self._can_join = bool(can_join)
        self._enlist,self._dismiss,self._capacity = enlist,dismiss,capacity
        self._clock, self._wall = clock, wall
        self._started = int(wall())
        self._lock = RLock()
        self._pending: _Pending | None = None
        self._rooms: dict[tuple[int, int | None], _Room] = {}
        self._media = deque()
        self._turns = deque()
        cfg = self.app.Config("", frozenset(), frozenset(), "strict")
        self._pilot = self.app.Pilot(cfg, api, bot_id, username)

    @property
    def count(self) -> int:
        """An aggregate status only; no room identifiers."""
        with self._lock:
            self._paired()
            return len(self._rooms)

    def clear(self) -> None:
        with self._lock:
            self._pending = None
            self._rooms.clear()
            self._media.clear()
            self._turns.clear()

    def _paired(self) -> int | None:
        uid = self._owner()
        if not self._can_join or type(uid) is not int or uid <= 0:
            self._pending = None
            self._rooms.clear()
            return None
        if self._pending and self._pending.owner != uid:
            self._pending = None
        for scope, room in tuple(self._rooms.items()):
            if room.owner != uid:
                del self._rooms[scope]
        return uid

    def invite(self, uid) -> str:
        """Mint/rotate one owner-bound token. Invoke only from the owner's DM."""
        with self._lock:
            owner = self._paired()
            if owner is None or type(uid) is not int or owner != uid:
                raise ValueError("Group invitations are unavailable to this chat.")
            token = "g_" + secrets.token_urlsafe(24)
            self._pending = _Pending(uid, self._clock() + INVITE_SECONDS, _token_digest(token))
            return token

    @staticmethod
    def _scope(message, chat):
        chat_id = chat.get("id")
        if type(chat_id) is not int or chat_id >= 0 or chat.get("type") not in _GROUPS:
            return None
        thread = message.get("message_thread_id")
        if message.get("is_topic_message") is True:
            if chat.get("type") != "supergroup" or type(thread) is not int or thread <= 0:
                return None
            return chat_id, thread
        if thread is not None:  # Never silently widen an unidentified thread.
            return None
        return chat_id, None

    def _identity(self, message):
        if (not isinstance(message, dict)
                or any(message.get(key) is not None for key in _FILTER)
                or any(message.get(key) for key in _FILTER_FLAGS)):
            return None
        chat, sender = message.get("chat"), message.get("from")
        if not isinstance(chat, dict) or not isinstance(sender, dict) or sender.get("is_bot") is not False:
            return None
        uid, mid, date = sender.get("id"), message.get("message_id"), message.get("date")
        if type(uid) is not int or uid <= 0 or type(mid) is not int or mid <= 0 or type(date) is not int:
            return None
        now = self._wall()
        if date <= self._started or not now - MAX_MESSAGE_AGE <= date <= now + 10:
            return None
        scope = self._scope(message, chat)
        return (scope, uid, mid, date) if scope else None

    @staticmethod
    def _dest(scope, mid=None):
        chat, thread = scope
        out = {"chat_id": chat}
        if thread is not None:
            out["message_thread_id"] = thread
        if mid is not None:
            out["reply_parameters"] = {"message_id": mid}
        return out

    def _text(self, dest, line):
        return self.api.call("sendMessage", {**dest, "text": line})

    @staticmethod
    def _admin_id(item):
        if not isinstance(item, dict) or item.get("status") not in {"creator", "administrator"}:
            return None
        user = item.get("user")
        uid = user.get("id") if isinstance(user, dict) else None
        return uid if type(uid) is int and uid > 0 else None

    def verified_admin(self, chat_id, accepts):
        try:
            admins = self.api.call("getChatAdministrators", {"chat_id": chat_id})
            if not isinstance(admins, list):
                return False
            ids = {self._admin_id(item) for item in admins}
            owner=next((uid for uid in ids if uid is not None and accepts(uid)),None)
            if None in ids or owner is None or self.bot_id in ids:
                return False
            me = self.api.call("getChatMember", {"chat_id": chat_id, "user_id": self.bot_id})
        except (self.app.TelegramError, OSError):
            return False
        user = me.get("user") if isinstance(me, dict) and me.get("status") == "member" else None
        return owner if isinstance(user, dict) and type(user.get("id")) is int and user["id"] == self.bot_id else None

    def _verified_member(self, chat_id, owner):
        return self.verified_admin(chat_id,lambda uid:uid==owner)==owner

    def restore(self,scope,owner,date,mid):
        # Called only after a persisted operator grant AND a fresh Telegram admin/member check.
        if scope not in self._rooms:self._rooms[scope]=_Room(owner,date,mid-1)

    def _activate(self, arg, scope, uid, mid, date, owner):
        pending = self._pending
        if pending and self._clock() >= pending.expiry:
            self._pending = pending = None
        if uid != owner or pending is None or not _TOKEN.fullmatch(arg):
            return
        if not hmac.compare_digest(_token_digest(arg), pending.digest):
            return
        # An otherwise valid owner's activation consumes the credential, even
        # when admin status or capacity later fails. Never quote or forward it.
        self._pending = None
        if scope in self._rooms or len(self._rooms) >= self._capacity:
            return
        if not self._verified_member(scope[0], uid):
            return
        if self._enlist and not self._enlist(scope,date):return
        self._rooms[scope] = _Room(uid, date, mid)
        self._text(self._dest(scope),
                   f"Подключён только здесь. /ask@{self.username} — вопрос; "
                   f"/say@{self.username} — голос; /circle@{self.username} — кружок.")

    def membership(self, update) -> None:
        """Consume a Bot API my_chat_member payload and revoke all unsafe chat scopes."""
        with self._lock:
            if self._paired() is None or not isinstance(update, dict):
                return
            chat, member = update.get("chat"), update.get("new_chat_member")
            if not isinstance(chat, dict) or chat.get("type") not in _GROUPS or not isinstance(member, dict):
                return
            chat_id, user = chat.get("id"), member.get("user")
            if (type(chat_id) is not int or not isinstance(user, dict)
                    or type(user.get("id")) is not int or user["id"] != self.bot_id
                    or member.get("status") == "member"):
                return
            date = update.get("date")
            for scope, room in tuple(self._rooms.items()):
                if scope[0] == chat_id and (type(date) is not int or date >= room.activated_at):
                    del self._rooms[scope]

    def _reply_id(self, message, scope):
        prior = message.get("reply_to_message")
        if not isinstance(prior, dict):
            return None
        actor = prior.get("from")
        if not isinstance(actor, dict) or type(actor.get("id")) is not int or actor["id"] != self.bot_id:
            return None
        chat = prior.get("chat")
        if chat is not None and (not isinstance(chat, dict) or self._scope(prior, chat) != scope):
            return None
        mid = prior.get("message_id")
        return mid if type(mid) is int and mid > 0 else None

    @staticmethod
    def _expire(queue, now, window):
        while queue and now - queue[0] >= window:
            queue.popleft()

    def _format(self, mode, now, guard):
        if mode == "text" or guard:
            return "text"
        self._expire(self._media, now, 3600)
        if len(self._media) >= MEDIA_PER_HOUR or (self._media and now - self._media[-1] < MEDIA_INTERVAL):
            return "text"
        self._media.append(now)
        return mode

    def _respond(self, mode, answer, dest, work):
        try:
            return self._pilot._respond(mode, answer, dest, work)
        except self.app.TelegramError as exc:
            if mode == "text" or str(exc) not in _DEFINITE_MEDIA_REJECTIONS:
                raise  # No second send after an ambiguous upload.
            return self._pilot._respond("text", answer, dest, work)

    def _dispatch(self, room, scope, uid, prior, mid, mode, line, now, *, natural=False, egg_anchor=None):
        for key, delivered in tuple(room.history.items()):
            if now - delivered.stamp >= HISTORY_SECONDS:
                del room.history[key]
        entry = room.history.get((uid, prior))
        history = entry.pairs if entry else ()
        dest = self._dest(scope, mid)
        rules = self.b.stage.rules
        clean = rules._clean(line, 600)
        guard = dialogue_v2.classify_guard(rules, line)
        for speaker,(stamp,_) in tuple(room.tones.items()):
            if now - stamp >= HISTORY_SECONDS:
                del room.tones[speaker]
        preference = social_play.preference(clean)
        if preference and (preference == "quiet" or guard is None):
            room.tones[uid] = (now, preference)
            room.tones.move_to_end(uid)
            while len(room.tones) > HISTORY_BRANCHES:
                room.tones.popitem(last=False)
        if guard is None or guard in dialogue_v2.BIO_GUARDS:
            # Literal recall is local and read-only, even under a media command.
            # Re-anchor the same history at its reply without retaining a quote
            # of the whole history as if it were a new actor's utterance.
            if query := visible_dialogue.intent(clean):
                literal = visible_dialogue.render(query, history)
            else:
                literal = turn_order.answer(clean, history)
            if literal is not None:
                result = self._text(dest, literal)
                if history:
                    self._remember(room, uid, result, now, history)
                return
        if guard is None:
            beat=room.eggs.choose(line,uid,now,egg_anchor,group=True,quiet=room.tones.get(uid,(0,""))[1]=="quiet",
                                  replay=not natural and mode=="circle")
            if beat:
                desired=("circle" if natural else mode) if beat.clip and not wants_text(line) else "text"
                fmt=self._format(desired,now,None)
                if fmt=="say":
                    delivered=beat.spoken or beat.text
                    with TemporaryDirectory(prefix="fb-group-egg-") as tmp:
                        result=self._respond("say",delivered,dest,Path(tmp))
                else:
                    result,delivered=egg_notes.send(self.api,dest,beat,fmt=="circle",self.app.TelegramError)
                room.eggs.delivered(beat,uid,result,now,egg_anchor,group=True)
                self._remember(room,uid,result,now,(*history,(line,delivered))[-HISTORY_TURNS:])
                return
        else:
            room.eggs.boundary(line,uid,now)
        initial = self.b.current.set(Choice(self.b.fallback, "групповая реплика"))
        try:
            try:
                prop, other = "", False
                if not history:
                    # Only *our delivered* message in this very scope is an anchor.
                    # A fresh /ask may continue the speaker's last bit, never anyone else's.
                    for (author,out_id),delivered in reversed(room.history.items()):
                        if (prior is not None and out_id == prior) or (prior is None and author == uid):
                            prop = delivered.prop
                            other = author != uid
                            break
                with social_play.group_scope(prop, room.tones.get(uid, (0,""))[1], other):
                    answer = self.app.clip_reply(speech_style.delivery(self.b.reply(line, history)))
            except self.app.persona.PersonaError:
                self._text(dest, self.app.UNAVAILABLE)
                return
            guard = guard or self.b.current.get().guard
            if guard == "stop":
                room.tones.pop(uid, None)
                for key in tuple(room.history):
                    if key[0] == uid:
                        del room.history[key]
            if "«" in answer and "»" in answer:
                mode = "text"  # Also keep implicit history citations out of speech.
            mode = self._format(mode, now, guard)
            with TemporaryDirectory(prefix="fb-group-") as tmp:
                result = self._respond(mode, answer, dest, Path(tmp))
            if guard is None:
                beat = getattr(self.b.current.get(), "beat", None)
                prop = social_play.public_prop((line, answer)) if beat and beat.playful else ""
                self._remember(room, uid, result, now, (*history, (line, answer))[-HISTORY_TURNS:], prop)
        finally:
            self.b.current.reset(initial)

    @staticmethod
    def _remember(room, uid, result, now, history, prop=""):
        out_id = result.get("message_id") if isinstance(result, dict) else None
        if type(out_id) is int and out_id > 0:
            room.history[(uid, out_id)] = _Delivered(now, history, prop)
            while len(room.history) > HISTORY_BRANCHES:
                room.history.popitem(last=False)

    def handle(self, message) -> None:
        with self._lock:
            identified = self._identity(message)
            if identified is None or (owner := self._paired()) is None:
                return
            scope, uid, mid, date = identified
            raw = message.get("text")
            if not isinstance(raw, str) or not 1 <= len(raw) <= 4096:
                return
            raw = raw.strip()
            command = _COMMAND.fullmatch(raw)
            if raw.startswith("/") and (not command or command[2].lower() != self.username):
                return
            name = command[1].lower() if command else None
            line = (command[3] or "").strip() if command else raw
            if name == "start":
                self._activate(line, scope, uid, mid, date, owner)
                return
            room = self._rooms.get(scope)
            if room is None or mid <= room.last_id or date < room.activated_at:
                return
            if name == "groupoff":
                if uid == owner and not line:
                    del self._rooms[scope]
                    if self._dismiss:self._dismiss(scope)
                    self._text(self._dest(scope, mid), "Здесь отключён.")
                return
            if name is not None and name not in _RESPONSE_MODES:
                return
            prior = self._reply_id(message, scope)
            if (name is None and prior is None) or _contains_token(line):
                return
            room.last_id = mid
            now = self._clock()
            self._expire(self._turns, now, 60)
            if len(self._turns) >= TURNS_PER_MINUTE:
                return
            self._turns.append(now)
            if not line:
                self._text(self._dest(scope, mid), "Добавьте вопрос после команды.")
                return
            anchor=prior if prior is not None or "reply_to_message" not in message else -1
            self._dispatch(room, scope, uid, prior, mid, _RESPONSE_MODES.get(name, "text"), line[:600], now,
                           natural=name is None, egg_anchor=anchor)
