"""Direct the acting, not the human: deterministic cues for the content of a line."""
import re
from dataclasses import dataclass
from .workplace import MODES
from . import social_play

PROOF = re.compile(r"\b(?:докаж(?:и|ите)|доказательств\w*|обоснуй(?:те)?|не\s+соглас(?:ен|на|ны)|"
                   r"почему\s+(?:ты|вы)\s+(?:так|счита\w*)|на\s+ч[её]м\s+основан\w*)\b",re.I)
IRONY = re.compile(r"\b(?:ну\s+(?:да,\s*)?конечно|ага,\s*конечно|"
                   r"сквозняк\w*\b.{0,32}\b(?:кнопк\w*|вызвал\w*|нажал\w*))\b",re.I)
SERIOUS = re.compile(r"\b(?:без\s+(?:иронии|шуток)|(?:я\s+)?серь[её]зно|мне\s+страшно|не\s+шути\w*|хватит)\b",re.I)
STOP = re.compile(r"^(?:пожалуйста,?\s+)?(?:стоп|хватит|прекрат(?:и|ите)|перестан(?:ь|ьте)|"
                  r"оставь(?:те)? меня в покое|не отвечай(?:те)?(?: мне)?)\s*(?:пожалуйста)?[.!?… ]*$",re.I)
SHORT = re.compile(r"(?:да|нет|именно|верно|и\s+что|почему)[.!?… ]*",re.I)

@dataclass(frozen=True)
class Choice:
    mode: str
    reason: str
    guard: str | None = None
    voice_hint: str = ""  # ephemeral intent enum, not the incoming message
    beat: social_play.Beat | None = None


_UNCHECKED=object()

def decide(text, history, rules, default, override="auto", *, checked_guard=_UNCHECKED):
    if override != "auto" and override not in MODES:
        raise ValueError("Unknown direction")
    line=rules._clean(text)
    guard=("stop" if STOP.fullmatch(line) else rules._guard(line)) if checked_guard is _UNCHECKED else checked_guard
    if guard: return Choice("cold","граница роли",guard)
    beat=social_play.read(line,history)
    if beat and beat.kind in {"plain","explain","admit","yield","resume"}:
        return Choice("cold", "ответ без нажима", beat=beat)
    if SERIOUS.search(line): return Choice("cold","просьба говорить прямо")
    if override != "auto": return Choice(override,"выбор оператора",beat=beat)
    if beat and beat.playful and not PROOF.search(line):
        return Choice("irony","подхват реплики",beat=beat)
    def cue(s):
        if PROOF.search(s): return Choice("proof","просьба обосновать")
        if IRONY.search(s): return Choice("irony","ироничное объяснение")
        return None
    choice=cue(line)
    if choice: return choice
    # Short follow-ups inherit an explicit cue only in the history supplied by v3.
    if history and SHORT.fullmatch(line):
        for previous,_ in reversed(history[-4:]):
            clean=rules._clean(previous)
            if rules._guard(clean) or SERIOUS.search(clean): break
            item=cue(clean)
            if item: return Choice(item.mode,"продолжение той же цепочки")
            if not SHORT.fullmatch(clean): break
    return Choice(default,"обычная реплика")
