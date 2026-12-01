"""Three invited Telegram bits. Only authored cues, timestamps and delivered message ids live in RAM."""
from collections import OrderedDict
from dataclasses import dataclass
import os
from pathlib import Path
import re

from . import social_play

TTL = 15 * 60
CAPACITY = 24
DEFAULT_PACK = Path(__file__).resolve().parents[2] / "antagonist-telegram-eggs" / "notes-v1"
REJECTIONS = {"Telegram HTTP 400.", "Telegram HTTP 403.", "Telegram HTTP 413."}


@dataclass(frozen=True)
class Beat:
    key: str
    text: str              # The joke must also work for a text-only participant.
    spoken: str = ""       # Only what the audience actually heard goes into recall.
    clip: str = ""


TEA = Beat("tea", "При вас — никак. Отвернитесь на глоток.", "Отвернитесь.", "tea.mp4")
SENIOR = Beat("senior", "Минуту. Всё, теперь я старший. Что я опять сделал?",
              "Минуту. Что я опять сделал?", "senior.mp4")
DIRECTOR = Beat("director", "Сейчас. Бейдж переверну.", "", "director.mp4")
PROMISE = Beat("promise", "Подожду.")
WAIT = Beat("wait", "Как выйдете — разбудите.", "Как выйдете — разбудите.", "wait.mp4")
ENCORE = {"tea":Beat("encore","Чай ещё не остыл."), "senior":Beat("encore","Старший ещё здесь.")}
_TEA_WORDS = set("а и ну так ты вы чай то как пьешь пьете попиваешь попиваете в этой такой своей твоей вашей ней нем "
                 "маске балаклаве не снимая снять маску маски балаклаву балаклавы вообще тогда".split())
_SENIOR = re.compile(r"(?:(?:а|ну|тогда) )?(?:позов(?:и|ите)|зови(?:те)?|можно) "
                     r"(?:(?:мне|сюда|своего|вашего|твоего|тут) ){0,2}старшего(?: пожалуйста)?")
_BOSS = re.compile(r"(?:(?:а|и) )?(?:(?:у вас|у тебя) )?(?:директор(?: то)? (?:есть|будет)|"
                   r"(?:можно|позов(?:и|ите)) (?:теперь )?директора)")
_FIVE = r"(?:пять|5)\s+минут(?:ок|ки)?"
_FIRST = re.compile(r"(?:я (?:уже )?(?:(?:буду|выйду|выхожу|подойду|приду|вернусь) )?|"
                    r"(?:буду|выйду|подойду|приду|вернусь) )через "+_FIVE+
                    r"(?: (?:буду|выйду|подойду|приду|вернусь))?")
_MORE = re.compile(r"(?:мне )?еще (?:буквально )?(?:пять|5)(?: минут(?:ок|ки)?)?")
_HELP = re.compile(r"\b(?:админ\w*|модератор\w*|поддержк\w*|жалоб\w*|пожаловаться|травят|шантаж\w*|угрожают|"
                   r"оскорбляют|опасност\w*|помогите|срочно|нужна помощь|у (?:нас|меня) (?:серь[её]зная )?проблема)\b",re.I)


def _words(line):
    if len(line)>120 or any(c in line for c in ('«','»','"','“','”','\n',':','/','@')):
        return ""
    return " ".join(re.sub(r"[,.!?…–—-]+"," ",line.casefold().replace("ё","е")).split())


def _tea(s):
    w=set(s.split())
    return (w <= _TEA_WORDS and {"чай","как"} <= w and bool(w & {"пьешь","пьете","попиваешь","попиваете"})
            and bool(re.search(r"\b(?:в (?:(?:этой|твоей|вашей|такой|своей) )?(?:ней|нем|маске|балаклаве)"
                               r"|не снимая (?:маски|маску|балаклавы|балаклаву))\b",s)))


class EggBook:
    """One book per authorised DM or group topic. No names, words or platform profiles."""
    def __init__(self):
        self.waits=OrderedDict()       # uid -> (stamp, acknowledgement id)
        self.seniors=OrderedDict()     # sent bot id -> (stamp, author)
        self.cool=OrderedDict()        # (uid, clip key) -> (stamp,)
        self.hushed=OrderedDict()      # uid -> (stamp,), recent genuine escalation
        self.last_senior=None          # implicit director callback is private only

    def _expire(self,now):
        for book in (self.waits,self.seniors,self.cool,self.hushed):
            while book and now-next(iter(book.values()))[0]>=TTL: book.popitem(last=False)

    @staticmethod
    def _set(book,key,value):
        book[key]=value; book.move_to_end(key)
        if len(book)>CAPACITY:book.popitem(last=False)

    def forget(self,uid):
        self.waits.pop(uid,None);self.hushed.pop(uid,None)
        for mid,(_,author) in tuple(self.seniors.items()):
            if author==uid:self.seniors.pop(mid)
        for k in tuple(self.cool):
            if k[0]==uid:self.cool.pop(k)
        if self.last_senior not in self.seniors:self.last_senior=None

    def boundary(self,line,uid,now):
        self.forget(uid)
        if _HELP.search(line) or social_play.SERIOUS.search(line) or social_play.preference(line)=="quiet":
            self._set(self.hushed,uid,(now,))

    def choose(self,line,uid,now,prior=None,*,group=False,quiet=False,replay=False):
        self._expire(now)
        pref=social_play.preference(line)
        if pref=="open":self.hushed.pop(uid,None)
        if quiet or pref=="quiet" or social_play.SERIOUS.search(line) or _HELP.search(line):
            self.boundary(line,uid,now)
            return None
        if uid in self.hushed:return None
        s=_words(line)
        if _BOSS.fullmatch(s):
            anchor=prior if group or prior is not None else self.last_senior
            if anchor in self.seniors:return DIRECTOR
        if not group:self.last_senior=None
        if _tea(s):beat=TEA
        elif _SENIOR.fullmatch(s):beat=SENIOR
        elif "?" not in line and (_FIRST.fullmatch(s) or _MORE.fullmatch(s)):
            ack=self.waits.get(uid)
            if ack and (prior is None or prior==ack[1]): return WAIT
            if _FIRST.fullmatch(s):return PROMISE
            return None
        else:return None
        return ENCORE[beat.key] if not replay and (uid,beat.key) in self.cool else beat

    def delivered(self,beat,uid,result,now,prior=None,*,group=False):
        mid=result.get("message_id") if isinstance(result,dict) else None
        if type(mid) is not int or mid<=0:return
        if beat is PROMISE:self._set(self.waits,uid,(now,mid))
        if beat is WAIT:self.waits.pop(uid,None)
        if beat is SENIOR:
            self._set(self.seniors,mid,(now,uid))
            if not group:self.last_senior=mid
        if beat is DIRECTOR:
            self.seniors.pop(prior if group or prior is not None else self.last_senior,None)
            self.last_senior=None
        if beat.clip:self._set(self.cool,(uid,beat.key),(now,))


def pack_dir():
    explicit=os.getenv("ANTAGONIST_EGG_DIR")
    if explicit:return Path(explicit)
    revised=DEFAULT_PACK.with_name("notes-v2")
    # Publish READY last after the four notes pass decode and the room rehearsal.
    if (revised/"READY").is_file() and all((revised/(k+".mp4")).is_file() for k in ("tea","senior","director","wait")):
        return revised
    return DEFAULT_PACK


def send(api,dest,beat,video,telegram_error):
    """One send. Only a definite rejection or unavailable local clip can become text."""
    if video and beat.clip:
        pack=pack_dir()
        path=pack/beat.clip
        try:ready=path.is_file() and 0<path.stat().st_size<49_000_000
        except OSError:ready=False
        if ready:
            try:
                result=api.upload("sendVideoNote","video_note",path,"video/mp4",dest)
                return result, beat.spoken  # silent director carries no invented spoken words
            except telegram_error as exc:
                if str(exc) not in REJECTIONS:raise
    return api.call("sendMessage",{**dest,"text":beat.text}),beat.text
