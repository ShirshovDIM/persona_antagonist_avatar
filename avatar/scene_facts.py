"""Answer explicit fact checks using what the player actually said."""
from dataclasses import dataclass
import re

from .memory_v2 import Utterance,_HYPOTHESIS,_words,_STEMS
from .speech_style import initial_upper

_SUMMARY = re.compile(r"\b(?:что\s+(?:(?:же|тогда|теперь|в итоге)\s+){0,2}мы\s+"
                      r"(?:(?:теперь|уже)\s+)?знаем\s+(?:точно|наверняка)|"
                      r"что\s+(?:точно|наверняка)\s+известно)\b",re.I)
_LINK = re.compile(r"(?:^|[.!?…]\s*)(?:а\s+)?(?:и\s+)?(?:это\s+)?"
                   r"(?:связан\w*|между\s+этим\s+есть\s+связь)\s*[?!.… ]*$",re.I)
_CORRECTION = re.compile(r"^(?:(?:нет\s*[,.:]\s*)?(?:поправлюсь|исправлюсь|поправка|уточнение|точнее)"
                         r"\s*[:,. -]+\s*|я\s+(?:ошибся|ошиблась|перепутал|перепутала)\s*[,.:]\s*)",re.I)
_OBSERVATION = re.compile(r"^я\s+(?:сам[аи]?\s+)?(?:видел[аи]?|слышал[аи]?|заметил[аи]?|прочитал[аи]?)"
                          r"\s*,?\s*(?:что|как)\s+",re.I)
_REPORTED_BY = re.compile(r"\b(?:слышал\w*|видел\w*|заметил\w*)\s+(?:только\s+)?"
                          r"(?:жилец|дежурн\w*|сторож|сосед\w*|охранник|механик)\b",re.I)
_CONCRETE = re.compile(r"\b(?:погас\w*|мигнул\w*|загорел\w*|щ[её]лкнул\w*|услышал\w*|слышал\w*|видел\w*|"
                       r"закры\w*|откр\w*|приеха\w*|уш[её]л\w*|сдвину\w*|задержа\w*|остановил\w*)\b",re.I)
_HARD_TOPIC = frozenset(_STEMS)
_INTRO = re.compile(r"^(?:а|но|и)\s+",re.I)
_FIRST_PERSON = re.compile(r"^(?:я|мы)\b",re.I)
_SENSE = re.compile(r"^я\s+(?:(сам[аи]?)\s+)?(не\s+)?(видел|слышал|заметил|прочитал)[аи]?\b",re.I)


@dataclass(frozen=True)
class Note:
    text: str
    topics: frozenset[str]
    reported: bool


def explicit_correction(line):
    if not (m:=_CORRECTION.match(line)) or "?" in line:
        return None
    tail=line[m.end():].strip()
    if 4<=len(tail)<=140 and _CONCRETE.search(tail):
        # Acknowledge what changed in their account; do not claim to have seen it.
        prefix="Понял. Тогда " if tail.lower().startswith(("свет ","дверь ","лифт ")) else "Хорошо, поправлюсь: "
        return prefix+tail[:1].lower()+tail[1:].rstrip(".!… ")+"."
    return None


def _collect(lines):
    notes=[]
    for line in lines:
        for part in re.split(r"(?<=[.!?…])\s+|\n+",line):
            if not part or "?" in part or _HYPOTHESIS.search(part):
                continue
            text=_INTRO.sub("",_CORRECTION.sub("",part.strip())).rstrip(".!… ")
            if not (5<=len(text)<=140 and _CONCRETE.search(text)):
                continue
            topics=frozenset(_words(text)&_HARD_TOPIC)
            if not topics:
                continue
            reported=Utterance("user",text).evidence=="reported" or bool(_REPORTED_BY.search(text))
            text=_OBSERVATION.sub("",text)
            # Last correction of one clue supersedes that clue, not a neighbour.
            note=Note(text,topics,reported)
            notes=[item for item in notes if not (note.topics&item.topics and note.reported==item.reported)]
            notes.append(note)
    return notes


def _their_words(text):
    if seen:=_SENSE.match(text):
        return ("По вашим словам, вы "+("сами " if seen[1] else "")
                +(seen[2] or "")+seen[3].lower()+"и"+text[seen.end():]+".")
    if _FIRST_PERSON.search(text):
        return "Вы сказали: «"+text+"»."
    return "По вашим словам, "+text[:1].lower()+text[1:]+"."


def reply(line,pairs):
    if _LINK.search(line) and not re.search(r"\b(?:каждый раз|потому что|из-за этого)\b",line,re.I):
        notes=_collect([line])
        if len(notes)<2:
            notes=_collect([u for u,_ in pairs[-3:]]+[line])
        if len(notes)>=2:
            return "Пока не вижу связи. То, что одно случилось рядом с другим, ещё ничего не доказывает."
    if _SUMMARY.search(line):
        notes=_collect([u for u,_ in pairs[-6:]])
        if notes:
            latest=notes[-2:]
            if any(item.reported for item in latest):
                first=[item for item in latest if not item.reported]
                reports=[item for item in latest if item.reported]
                pieces=[]
                for note in first+reports:
                    if len(note.text)>93:continue
                    if not note.reported:
                        pieces.append(_their_words(note.text))
                    elif _REPORTED_BY.search(note.text):
                        pieces.append(initial_upper(note.text)+".")
                    else:
                        pieces.append("А это вы знаете с чужих слов: "+note.text+".")
                if pieces:return " ".join(pieces)
            note=latest[-1]
            return _their_words(note.text)
        return "Пока ничего, за что можно поручиться."
    return explicit_correction(line)
