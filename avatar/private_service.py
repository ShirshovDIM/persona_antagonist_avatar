"""Run an explicitly requested, ephemeral personal pilot. Status contains no messages, IDs or keys."""
from contextlib import contextmanager
from functools import partial
import json
import os
from pathlib import Path
import re
import time
from types import SimpleNamespace
import urllib.request

from .private_dialog import PrivateDialog
from .group_room import GroupRooms
from .telegram_room import Binding
from .v3 import Stage
from . import voice_delivery
from .workplace import Workplace
from .yandex_flash import FlashProvider

EDITION="character-r10"
DEFAULT_STATE=Path(os.getenv("LOCALAPPDATA") or Path.home()/".local"/"state")/"PersonaAntagonistAvatar"/"private"
BASE=Path(os.environ["ANTAGONIST_STATE_DIR"]).expanduser() if os.getenv("ANTAGONIST_STATE_DIR") else DEFAULT_STATE
BOT_FILE=BASE/"secrets"/"telegram.token"
VOICE_FILE=BASE/"secrets"/"speechkit.token"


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
    if isinstance(update.get("my_chat_member"),dict):
        groups.membership(update["my_chat_member"])
    message=update.get("message")
    if not isinstance(message,dict):
        return
    chat=message.get("chat")
    if not isinstance(chat,dict):
        return
    if chat.get("type")=="private":
        bot.handle(message)
    elif chat.get("type") in {"group","supergroup"}:
        groups.handle(message)


def run_service(run, secret_hash, root, bot_file, voice_file, expected, *, flash_config=None):
    with exclusive():
        mark(run,"starting")
        try:
            stage=Stage(root)
            b=Binding(Workplace.load(),stage)
            flash=FlashProvider(flash_config) if flash_config is not None else None
            for eng in b.engines.values(): eng._TIMEOUT=30
            app=b.app
            client=app.Telegram(read_key(bot_file,bot=True))
            from telegram_api import _NoRedirect
            client._opener=urllib.request.build_opener(urllib.request.ProxyHandler({}),_NoRedirect())
            me=client.call("getMe",timeout=10)
            if (not isinstance(me,dict) or me.get("is_bot") is not True or type(me.get("id")) is not int or me["id"]<=0
                    or not re.fullmatch(r"[A-Za-z0-9_]{5,32}",me.get("username",""))
                    or me["username"].lower()!=expected.lower()):
                mark(run,"error",reason="different-bot");return 1
            if me.get("can_read_all_group_messages") is True:
                mark(run,"error",reason="group-privacy-disabled");return 1
            if client.call("getWebhookInfo",timeout=10).get("url"):
                mark(run,"error",reason="active-webhook");return 1
            # Only a custom media reply touches the SpeechKit credential. It is
            # passed explicitly to the existing HTTPS provider transport, not
            # to the environment of FFmpeg, lip sync or Blender.
            tts=app.tts
            def synthesize(line, destination, *, role):
                try:key=read_key(voice_file)
                except (OSError,ValueError):raise tts.SpeechKitError("Voice key is not available.") from None
                return voice_delivery.synthesize(tts,key,line,destination,mode=b.current.get().mode)
            app.tts=SimpleNamespace(synthesize=synthesize,SpeechKitError=tts.SpeechKitError)
            os.environ["SPEECHKIT_VOICE"]="kirill"
            responder=partial(b.reply,flash=flash) if flash is not None else None
            bot=PrivateDialog(b,client,me["username"],secret_hash,responder=responder)
            can_join=me.get("can_join_groups") is True
            groups=GroupRooms(b,client,bot_id=me["id"],username=me["username"],owner=lambda:bot.owner,can_join=can_join)
            bot.group_inviter=groups.invite
            offset=0; first=True; failures=0
            while not bot.done and not force_stop(run):
                bot.tick()
                if bot.done:break
                try:
                    updates=client.call("getUpdates",{"offset":offset,"limit":30,
                        "timeout":0 if first else 8,"allowed_updates":["message","my_chat_member","callback_query"]},timeout=18)
                    if not isinstance(updates,list):raise ValueError("unexpected-update-list")
                    failures=0
                except app.TelegramError as exc:
                    if first or str(exc) in {"Telegram HTTP 401.","Telegram HTTP 404.","Telegram HTTP 409."}:
                        # The v3 client reports a sanitized HTTP code, never the URL/body.
                        mark(run,"error",reason=("conflicting-poller" if str(exc)=="Telegram HTTP 409." else "telegram-unavailable"));return 1
                    failures+=1
                    if failures>=8:mark(run,"error",reason="connection-lost");return 1
                    time.sleep(max(2,min(30,exc.retry_after or 3)));continue
                first=False
                for update in updates:
                    if bot.done or force_stop(run):break
                    if not isinstance(update,dict) or type(update.get("update_id")) is not int:continue
                    offset=max(offset,update["update_id"]+1)
                    try:dispatch_update(bot,groups,update)
                    except (app.TelegramError,OSError):pass  # Do not retry an ambiguous send or log its content.
                if not bot.done:
                    mark(run,"paired" if bot.owner is not None else "ready",username=me["username"],
                         can_join_groups=can_join,dm_llm="alice-flash" if flash is not None else "local")
            mark(run,"stopped",reason=bot.ended_reason or "operator-stop")
            return 0
        except Exception as exc:
            mark(run,"error",reason=type(exc).__name__);return 1
