"""Private direction for the synthetic actor. Neither stage cues nor phonetic hints enter chat."""
from dataclasses import dataclass
import re

# The immutable lines are transcripts of operator-owned reference performances,
# not possible chatbot replies. A named cast supplies the actual plain anchor transcript;
# legacy installs instead take identity from the envelope ("catch").
REFS = {
    "plain": "Чай буду, спасибо. Мне без сахара.",
    "catch": "Спасибо, что заклеили. Я его нарочно оставил открытым.",
    "play": "Лифт взял выходной? А нас предупредить забыл.",
    "curious": "Погоди. А записка лежала сверху или под ключами?",
    "explain": "Сначала щёлкнул замок. Потом открылась дверь. Именно в таком порядке.",
    "firm": "Секунду. Дай мне договорить.",
}
_HINTS = {"нарочно": "нарошно", "спасибо": "спасиба"}
_TOKENS = re.compile(
    r"(?:https?://|tg://|www\.)\S+|[\w.+-]+@[\w.-]+\.\w+|[@#]\w+|"
    r"(?P<word>(?<![\w\u0300-\u036f])(?:нарочно|спасибо)(?![\w\u0300-\u036f]))", re.I)

@dataclass(frozen=True)
class Take:
    display: str
    spoken: str

def prepare(text: str) -> Take:
    if not isinstance(text, str) or not text.strip() or len(text) > 250:
        raise ValueError("Supply one 1–250 character line.")
    if any(ch in text for ch in "[]<>") or "<|" in text:
        raise ValueError("Supply spoken words, not stage directions or markup.")
    def respell(m):
        word=m["word"]
        if not word: return m[0]
        val=_HINTS[word.lower()]
        return val.upper() if word.isupper() else val.capitalize() if word[0].isupper() else val
    return Take(text, _TOKENS.sub(respell,text))

def _rx(pattern): return re.compile(pattern,re.I)
_DIRECT = _rx(r"без (?:шуток|иронии|подколов)|не (?:шут[икч]|до шуток|смешно)|(?:мне|нам) (?:страшно|тревожно|плохо)|мне не по себе|говори прямо")
_PROOF = _rx(r"\b(?:объясни(?:те)?|обоснуй(?:те)?|докажи(?:те)?|почему так|по порядку|каким образом)\b")
_JOKE = _rx(r"\b(?:шут(?:ка|ку|ки)|пошутил[аи]?|анекдот|ха[х-]?ха|ахаха\w*|смешно|бастует|выходной|отпуск)\b|[😂😄]")
_FIRM = _rx(r"\b(?:дай(?:те)? (?:мне )?договорить|не перебивай(?:те)?|я не договорил|довольно(?=[.!?]|$)|на этом (?:закончим|вс[её])|с меня хватит)\b")
_CATCH = _rx(r"\b(?:(?<!не )нарочно (?:оставил|положил|спросил|подложил)\w*|ты попался|вы попались|проговорил(?:ся|ась|ись)|выдал[аио]? себя|раньше (?:ты|вы) говорил\w*|не сходится|нестыковк\w*|откуда же (?:ты|вы) зна\w*)\b")
_OBS = _rx(r"не (?:трогал[аи]?|открывал[аи]?|заходил[аи]?)|(?:там|здесь) не был[аи]?")
_OBS_ANSWER = _rx(r"заклеил|отпечат|открыт|печат[ьи]|откуда.*зна|ключ.*карман")
_PLAY = _rx(r"(?:лифт|замок|сквозняк|стул)\b.{0,25}(?:выходной|в отпуск|басту|преми|сверхурочн)|мне бы (?:его|её|их) профсоюз|запи[сш]\w*.{0,25}(?:виноват|свидетел)|шутк\w* (?:беру|засчитана|удалась)")
_DETAIL = _rx(r"\b(?:кто|что именно|како[йея]|в которо\w*|когда|откуда|где|куда|сверху|или|покажи|интересно)\b")
_ORDER = _rx(r"\bсначала\b.{1,130}\b(?:потом|затем|после)|\bво-первых\b|\bпричина в том")

def hint_for(line):
    """Small per-turn enum only; never retain or send another person's text to TTS."""
    if _DIRECT.search(line): return "straight"
    if _PROOF.search(line): return "proof"
    if _JOKE.search(line): return "joke"
    if _OBS.search(line): return "denial"
    return ""

def delivery(answer, hint="", mode="cold"):
    """Act the *answer*. A requester's joke or denial alone is not a performance cue."""
    if hint=="straight" or _DIRECT.search(answer): return "plain"
    if hint=="dry-play": return "catch"  # same cast; contained, not the cheery play sample
    if _FIRM.search(answer): return "firm"
    if _CATCH.search(answer) or (hint=="denial" and _OBS_ANSWER.search(answer)): return "catch"
    if _ORDER.search(answer) or ((mode=="proof" or hint=="proof") and len(answer.split())>=5): return "explain"
    if _PLAY.search(answer) or (mode=="irony" and "?" in answer) or (hint=="joke" and re.search(r"неплохо|годится|беру|запишем|уволим|надо же|даже|хоть|тост|профсоюз|засчита",answer,re.I)): return "play"
    if "?" in answer and _DETAIL.search(answer): return "curious"
    return "plain"
