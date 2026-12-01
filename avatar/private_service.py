"""Explicit private Telegram worker. Ephemeral pilot or persistent single-owner DM."""
from contextlib import contextmanager
from functools import partial
import json
import os
from pathlib import Path
import re
import time
from types import SimpleNamespace
import urllib.request

from .private_dialog import INVITE_SECONDS, PrivateDialog
from .group_room import GroupRooms
from .telegram_room import Binding
from .v3 import Stage
from . import voice_delivery
from .qwen_voice import QwenVoice
from .owner_access import OwnerAccess
from .presentation import GroupShow
from .workplace import Workplace
from .yandex_flash import FlashProvider

EDITION="character-r10"
DEFAULT_STATE=Path(os.getenv("LOCALAPPDATA") or Path.home()/".local"/"state")/"PersonaAntagonistAvatar"/"private"
BASE=Path(os.environ["ANTAGONIST_STATE_DIR"]).expanduser() if os.getenv("ANTAGONIST_STATE_DIR") else DEFAULT_STATE
BOT_FILE=BASE/"secrets"/"telegram.token"
VOICE_FILE=BASE/"secrets"/"speechkit.token"
OWNER_FILE=BASE/"owner"/"access.sqlite3"


def status():
    try:
        value=json.loads((BASE/"status.json").read_text(encoding="utf8"))
        return value if isinstance(value,dict) else {}
    except (OSError,ValueError):return {}


def mark(run, phase, **details):
    tmp=BASE/(run+".tmp")
    raw={"run":run,"pid":os.getpid(),"edition":EDITION,"phase":phase,"updated":int(time.time()),**details}
    tmp.write_text(json.dumps(raw,ensure_ascii=True),encoding="utf8")
    tmp.replace(BASE/"status.json")


@contextmanager
def exclusive():
    BASE.mkdir(exist_ok=True,parents=True)
    with (BASE/"service.lock").open("a+b") as file:
        if file.tell()==0:file.write(b".");file.flush()
        file.seek(0)
        if os.name=="nt":
            import msvcrt
            msvcrt.locking(file.fileno(),msvcrt.LK_NBLCK,1)
        else:
            import fcntl
            fcntl.flock(file,fcntl.LOCK_EX|fcntl.LOCK_NB)
        yield  # Closing the descriptor releases the lock, including on abnormal exit.


def read_key(path, bot=False):
    with Path(path).open("rb") as fp: buf=fp.read(32769)
    if len(buf)>32768:raise ValueError("key-file-too-large")
    s=buf.decode("utf-16" if buf.startswith((b"\xff\xfe",b"\xfe\xff")) else "utf-8-sig").strip()
    if bot:
        unique=set(re.findall(r"(?<![A-Za-z0-9_-])([1-9][0-9]{4,16}:[A-Za-z0-9_-]{25,80})(?![A-Za-z0-9_-])",s))
        if len(unique)==1:return unique.pop()
    elif re.fullmatch(r"[A-Za-z0-9_=-]{12,256}",s):return s
    raise ValueError("unrecognized-key-file")


def force_stop(run):
    try:return (BASE/"stop.request").read_text(encoding="ascii").strip()==run
    except FileNotFoundError:return False


def dispatch_update(bot,groups,update):
    """One Telegram poll, independent authorization and memory per surface."""
    if not isinstance(update,dict):
        return
    if isinstance(update.get("callback_query"),dict):
        bot.handle_callback(update["callback_query"])
        return
    if groups is not None and isinstance(update.get("my_chat_member"),dict):
        groups.membership(update["my_chat_member"])
    message=update.get("message")
    if not isinstance(message,dict):
        return
    chat=message.get("chat")
    if not isinstance(chat,dict):
        return
    if chat.get("type")=="private":
        bot.handle(message)
    elif groups is not None and chat.get("type") in {"group","supergroup"}:
        groups.handle(message)


_TERMINAL_HTTP={"Telegram HTTP 400.","Telegram HTTP 401.","Telegram HTTP 403.","Telegram HTTP 404.","Telegram HTTP 409."}

class _Stopped(Exception):pass

def _backoff(run,seconds):
    end=time.monotonic()+seconds
    while time.monotonic()<end:
        if force_stop(run):raise _Stopped()
        time.sleep(max(0,min(1,end-time.monotonic())))

def _connect_call(client,method,error,run,permanent):
    delay=2
    while True:
        try:return client.call(method,timeout=10)
        except error as exc:
            if not permanent or str(exc) in _TERMINAL_HTTP:raise
            mark(run,"reconnecting",access="owner",reason="telegram-unavailable")
            _backoff(run,min(60,max(delay,exc.retry_after or 0)));delay=min(60,delay*2)

def run_service(run, secret_hash, root, bot_file, voice_file, expected, *, flash_config=None, voice_samples=None, actor_config=None, owner_file=None):
    with exclusive():
        mark(run,"starting")
        actor=None
        try:
            stage=Stage(root)
            actor=QwenVoice(actor_config) if actor_config else None
            b=Binding(Workplace.load(),stage,actor=actor)
            flash=FlashProvider(flash_config) if flash_config is not None else None
            for eng in b.engines.values(): eng._TIMEOUT=30
            app=b.app
            client=app.Telegram(read_key(bot_file,bot=True))
            from telegram_api import _NoRedirect
            client._opener=urllib.request.build_opener(urllib.request.ProxyHandler({}),_NoRedirect())
            permanent=owner_file is not None
            me=_connect_call(client,"getMe",app.TelegramError,run,permanent)
            if (not isinstance(me,dict) or me.get("is_bot") is not True or type(me.get("id")) is not int or me["id"]<=0
                    or not re.fullmatch(r"[A-Za-z0-9_]{5,32}",me.get("username",""))
                    or me["username"].lower()!=expected.lower()):
                mark(run,"error",reason="different-bot");return 1
            if me.get("can_read_all_group_messages") is True:
                mark(run,"error",reason="group-privacy-disabled");return 1
            if _connect_call(client,"getWebhookInfo",app.TelegramError,run,permanent).get("url"):
                mark(run,"error",reason="active-webhook");return 1
            access=OwnerAccess.open(owner_file,me["id"]) if permanent else None
            # Only a custom media reply touches the SpeechKit credential. It is
            # passed explicitly to the existing HTTPS provider transport, not
            # to the environment of FFmpeg, lip sync or Blender.
            tts=app.tts
            def synthesize(line, destination, *, role):
                try:key=read_key(voice_file)
                except (OSError,ValueError):raise tts.SpeechKitError("Voice key is not available.") from None
                return voice_delivery.synthesize(tts,key,line,destination,mode=b.current.get().mode)
            if actor is None:
                app.tts=SimpleNamespace(synthesize=synthesize,SpeechKitError=tts.SpeechKitError)
                os.environ["SPEECHKIT_VOICE"]="kirill"
            responder=partial(b.reply,flash=flash) if flash is not None else None
            bot=PrivateDialog(b,client,me["username"],secret_hash,responder=responder,voice_samples=voice_samples,owner_access=access)
            invite_until=int(time.time()+INVITE_SECONDS-(time.monotonic()-bot.born))
            can_join=not permanent and me.get("can_join_groups") is True
            groups=None
            show=GroupShow(bot,client,access,me) if permanent else None
            if not permanent:
                groups=GroupRooms(b,client,bot_id=me["id"],username=me["username"],owner=lambda:bot.owner,can_join=can_join)
                bot.group_inviter=groups.invite
            offset=0; first=True; failures=0
            while not bot.done and not force_stop(run):
                bot.tick()
                if bot.done:break
                if show:
                    can_join=show.sync()
                    groups=show if can_join else None
                try:
                    if access is not None:offset=access.offset()
                    updates=client.call("getUpdates",{"offset":offset,"limit":30,
                        "timeout":0 if first else 8,"allowed_updates":(["message","callback_query"] if permanent and not can_join else
                                                                    ["message","my_chat_member","callback_query"])},timeout=18)
                    if not isinstance(updates,list):raise ValueError("unexpected-update-list")
                    failures=0
                except app.TelegramError as exc:
                    if (first and not permanent) or str(exc) in _TERMINAL_HTTP:
                        # The v3 client reports a sanitized HTTP code, never the URL/body.
                        mark(run,"error",reason=("conflicting-poller" if str(exc)=="Telegram HTTP 409." else "telegram-unavailable"));return 1
                    failures+=1
                    if not permanent and failures>=8:mark(run,"error",reason="connection-lost");return 1
                    if permanent:mark(run,"reconnecting",access="owner",reason="telegram-unavailable")
                    _backoff(run,min(60,max(2,exc.retry_after or 3,min(2**min(failures,6),60) if permanent else 2)));continue
                first=False
                for update in updates:
                    if bot.done or force_stop(run):break
                    if not isinstance(update,dict) or type(update.get("update_id")) is not int:continue
                    if access is not None and not access.reserve(update["update_id"]):continue
                    offset=max(offset,update["update_id"]+1)
                    try:dispatch_update(bot,groups,update)
                    except (app.TelegramError,OSError):pass  # Do not retry an ambiguous send or log its content.
                if not bot.done:
                    mark(run,"paired" if bot.owner is not None else "ready",username=me["username"],
                         playbook="cold-troll-v1", group_show=("connected" if show.s["room"] else "awaiting-group") if show and show.s else "off",
                         can_join_groups=can_join,dm_llm="alice-flash" if flash is not None else "local",
                         voice_provider="qwen-local" if actor is not None else "speechkit",pairing=bot.pairing,
                         access="owner" if permanent else "session",
                         **({"owner_access":access.phase()} if permanent else {"invite_until":invite_until} if bot.owner is None else {}))
            mark(run,"stopped",reason=bot.ended_reason or "operator-stop",pairing=bot.pairing,
                 access="owner" if permanent else "session")
            return 0
        except _Stopped:
            mark(run,"stopped",reason="operator-stop");return 0
        except Exception as exc:
            mark(run,"error",reason=type(exc).__name__);return 1
        finally:
            if actor is not None:actor.close()
