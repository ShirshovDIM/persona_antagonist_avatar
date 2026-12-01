"""Small pragmatic replies when the recent conversation makes the reference clear."""
import re

_WAITING = re.compile(r"\b(?:жду|жд[её]м|ждал[аи]?|ожидаю)\s+(?:свою\s+)?смен\w*\b|"
                      r"\bсмен\w*[^.!?]{0,35}\b(?:задерж\w*|не приш\w*)\b",re.I)
_WAIT_FOLLOWUP = re.compile(r"\b(?:дождал\w*|подождал\w*|ждали?|ждать)\b",re.I)
_DELAY = re.compile(r"\b(?:полчаса|полтора часа|\d{1,3}\s+минут\w*|час\s+жду)\b",re.I)
_AMUSING = re.compile(r"^(?:и |ну |а )?что (?:тебя|вас) (?:в этом |тут |здесь )?смешит[?.!… ]*$",re.I)
_MASK = re.compile(r"(?:(?:привет|здор[оó]во|здравствуйте)[ ,.!]+)?"
                   r"(?:ты |вы )?страшн\w* только на вид[?.!… ]*",re.I)
_TWO_MARKS = re.compile(r"\b(?:две|два)\s+(?:разн\w+\s+)?(?:отметк\w*|запис\w*|показани\w*|отч[её]т\w*)",re.I)
_EYE = re.compile(r"^(?:а\s+)?если\s+я\s+(?:сам[аи]?\s+)?(?:видел[аи]?|наблюдал[аи]?)\s*[, ]+"
                  r"как\s+(?:их|обе|оба)\b",re.I)
_TRUST = re.compile(r"\b(?:ты|вы)\s+(?:мне\s+вер\w*|вер\w*\s+мне)\b",re.I)


def reply(line,pairs):
    # Real requests about the terms of the conversation need a real answer,
    # even after a winning joke and with no model available in a group.
    if re.search(r"\bможно(?: ли)?\b[^.!?]{0,60}\b(?:переспросить|переформулировать|уточнить|поправиться)\b",line,re.I):
        return ("Да. Если я не понял, переспрошу, а не буду решать за вас." if re.search(r"\bза меня|я имел[аи]? в виду\b",line,re.I)
                else "Конечно. Лучше спросить ещё раз, чем сделать вид, что мы поняли друг друга.")
    if (re.search(r"\b(?:если я передумаю|я передумал[аи]?|поменяю мнение)\b",line,re.I)
            and re.search(r"\bможно\b[^!?]{0,45}\b(?:сказать|передумать|признать)\b",line,re.I)):
        return "Да. Скажите как есть. Я тоже могу передумать."
    if _MASK.fullmatch(line):
        return "Маска помогает. Но мы пока просто разговариваем."
    if _TRUST.search(line) and re.search(r"\bсвидетел\w*\b",line,re.I):
        return "Думаю, вы рассказываете как помните. А выводы я всё равно проверю."
    if _EYE.search(line) and any(_TWO_MARKS.search(u) for u,_ in pairs[-2:]):
        return "Тогда важнее то, что вы видели. Если помните, какую отметку сделали первой, начнём с этого."
    current_wait=bool(_WAITING.search(line))
    adjacent_wait=any(_WAITING.search(u) for u,_ in pairs[-2:])
    if (current_wait or (adjacent_wait and re.search(r"\bсмен\w*\b|\b(?:е[её]|их)\b",line,re.I))) and _WAIT_FOLLOWUP.search(line) and "?" in line:
        return "Да, ещё немного подождал бы. Потом узнал бы, вышла ли смена вообще."
    if adjacent_wait and _AMUSING.fullmatch(line):
        return "Ничего. Долго ждать действительно надоедает."
    if current_wait and "?" not in line and _DELAY.search(line):
        return "Долго уже. Если не предупредили, это раздражает."
    return None
