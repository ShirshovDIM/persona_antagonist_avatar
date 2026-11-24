"""Read-only questions about the order of *utterances*, not of events in the world."""
import re

_ME = r"(?:я|мы)"
_YOU = r"(?:ты|вы)"
_SAY = r"(?:сказ\w*|говор\w*|напис\w*|писал\w*|упом\w*|спрос\w*|спраш\w*|зада\w*|ответ\w*|отвеч\w*|обсуж\w*|назва\w*|нач[аи]л\w*|начин\w*|присла\w*)"
_DIALOG = re.compile(r"\b(?:(?:" + _ME + "|" + _YOU + r")\s+(?:(?:тогда|уже|сначала|снова|только что|тебя|вас|у тебя|у вас|меня|у меня)\s+){0,2}" + _SAY +
                     r"|(?:наш\w* |эт\w* )?(?:разговор\w*|переписк\w*|диалог\w*)|"
                     r"(?:мой|моя|моё|мое|мои|твой|ваш\w*|тво[еёяи])\s+(?:(?:перв\w*|втор\w*|последн\w*|предыдущ\w*)\s+)?"
                     r"(?:вопрос\w*|ответ\w*|реплик\w*|сообщени\w*|слов\w*))\b",re.I)
_ACTOR = re.compile(r"\b(?:" + _YOU + r"\s+(?:(?:только что|тогда)\s+)?" + _SAY +
                    r"|(?:тво[йяеию]|ваш\w*)\s+(?:\w+\s+)?(?:реплик\w*|ответ\w*|сообщени\w*|вопрос\w*))\b",re.I)
_QUESTION = re.compile(r"\b(?:спрос\w*|спраш\w*|зада\w*\s+вопрос\w*|вопрос\w*)\b",re.I)
_FIRST = re.compile(r"\b(?:перв\w*|вначале|изначально|сначала|в самом начале|в начале|начал\w*|начинал\w*)\b",re.I)
_SECOND = re.compile(r"\bвтор\w*\b",re.I)
_THIRD = re.compile(r"\bтрет\w*\b",re.I)
_LAST = re.compile(r"\b(?:последн\w*|предыдущ\w*|до этого|только что|перед этим)\b",re.I)
_SERIES = re.compile(r"\b(?:поряд\w*|хронологи\w*|последовательност\w*|по порядку)\b",re.I)
_MENTIONS = re.compile(r"\b(?:я|мы)\s+(?:упомян\w*|назва\w*|перечисл\w*)\s+(.+?)\s*[?.!…]*$",re.I)
_BEFORE_AFTER = re.compile(r"\b(перед|до|после|раньше|позже)\s+(.+?)\s*[?.!…]*$",re.I)
_IGNORE = set("еще уже тут про это того это этого этого то тем как я мы ты вы вопрос вопроса того когда словами слова слов сообщение сообщения сообщением сообщении ответ ответом ответа реплика реплики репликой темой темы тему перед этим чем сразу упоминания упоминанием про нас ваш моего моей свой моей моим твоим вашим про об этом о том что".split())
_TELL = re.compile(r"\b" + _SAY + r"\b",re.I)
_WORLD_TIME = re.compile(r"\b(?:произош\w*|случил\w*)\s+(?:перв\w*|раньше|сначала)\b",re.I)
_HYPOTHETICAL = re.compile(r"\b(?:что|как|кого|како\w*|о ч[её]м)\s+(?:бы\s+|(?:мне\s+)?(?:надо|нужно)\s+)"
                           r"|\b(?:первым|сперва|сначала)\s+(?:делать|сделать|спросить)\b",re.I)


def hypothetical(line):
    return bool(_HYPOTHETICAL.search(line))


def _quote(line, limit):
    s = line.strip().strip("«»").rstrip(".!?… ")
    if len(s)>limit:
        head=s[:limit-1]; space=head.rfind(" ")
        s=(head[:space] if space>limit//2 else head).rstrip(" ,:;")+"…"
    return "«"+s+"»"


def _report(prefix, line, limit=148):
    quoted = _quote(line,limit)
    if line.rstrip().endswith("?") and not quoted.endswith("…»"):
        return prefix+quoted[:-1]+"?»"
    return prefix+quoted+"."


def _tokens(line):
    return [w for w in re.findall(r"[а-яёa-z0-9]+",line.casefold().replace("ё","е")) if len(w)>2
            and w not in _IGNORE and not _TELL.fullmatch(w)]


def _pos(needle, line):
    words, hay = _tokens(needle), _tokens(line)
    if not words: return None
    indices=[]
    for word in words:
        # Scope is the nearby named turn, not a semantic search across participants.
        stem=word[:3 if len(word)<6 else 4]
        ix=next((i for i,w in enumerate(hay) if w==word or w.startswith(stem)),None)
        if ix is None: return None
        indices.append(ix)
    return min(indices)


def answer(line, pairs):
    s=line.casefold().replace("ё","е").strip()
    if hypothetical(s):
        return None
    previous = pairs[-1][0] if pairs else ""
    if re.fullmatch(r"(?:а |и )?(?:перв\w*|втор\w*|трет\w*|последн\w*)[?!.… ]*",s,re.I) and _DIALOG.search(previous):
        for marker in (_FIRST, _SECOND, _THIRD, _LAST):
            previous = marker.sub("",previous)
        s=previous.strip(" ?!.,")+" "+s
    if not _DIALOG.search(s) or _WORLD_TIME.search(s) and not _SERIES.search(s): return None
    adjacent = _BEFORE_AFTER.search(s)
    head = s[:adjacent.start()] if adjacent else s
    idx = 1 if _ACTOR.search(head) else 0
    role = "Моя" if idx else "Ваша"
    is_question = bool(_QUESTION.search(head))
    # "Что ты ответил на мой вопрос?" seeks the reply, not an assistant question.
    if idx and re.search(r"ответ\w*|отвеч\w*",head): is_question=False
    key = (lambda row: bool("?" in row[idx] or re.match(r"^(?:а |и )?(?:когда|почему|зачем|где|откуда|сколько|кто |что (?:за|это)|како[йея])",row[idx],re.I))) if is_question else (lambda row: True)
    if _SERIES.search(s):
        mentions = _MENTIONS.search(s)
        if mentions:
            parts=[p.strip(' «»"') for p in re.split(r"\s*,\s*|\s+и\s+",mentions[1]) if p.strip(' «»"')]
            if 2<=len(parts)<=5:
                positions=[]
                for part in parts:
                    pos=next(((i,n) for i,row in enumerate(pairs) if (n:=_pos(part,row[0])) is not None),None)
                    if pos is None: return "Не все эти упоминания есть в доступной части переписки."
                    positions.append((pos,part))
                return "Вы упомянули по порядку: "+", затем ".join(_quote(p,21) for _,p in sorted(positions))+"."
        rows=[row[idx] for row in pairs if key(row)]
        if not rows: return "До этого таких реплик в доступной переписке нет."
        if len(rows)==1: return role+" реплика была одна: "+_quote(rows[0],128)+"."
        text="В начале: "+_quote(rows[0],48)+". Следом: "+_quote(rows[1],48)+"."
        return text+(" Последней была: "+_quote(rows[-1],48)+"." if len(rows)>2 else "")
    if adjacent and _tokens(adjacent[2]) and _tokens(adjacent[2])!=["этого"]:
        candidates=[i for i,pair in enumerate(pairs)
                    if _pos(adjacent[2],pair[0]) is not None or _pos(adjacent[2],pair[1]) is not None]
        if not candidates: return "Такого ориентира в доступной части разговора я не нахожу."
        if len(candidates)>1:
            # Recent paraphrases quoting an old statement are not its first occurrence.
            pos=candidates[0]
        else: pos=candidates[-1]
        before=adjacent[1] in {"до","перед","раньше"}
        if idx and re.search(r"после (?:того[, ]+как )?(?:я |моего |моей )",s):
            scan=range(pos,len(pairs))  # My response follows the user's message in the same turn.
        else: scan=range(pos-1,-1,-1) if before else range(pos+1,len(pairs))
        value=next((pairs[i][idx] for i in scan if key(pairs[i])),None)
        return (_report(("Перед этим" if before else "После этого")+(" я сказал: " if idx else " вы сказали: "),value,144)
                if value else "Другой подходящей реплики там не было.")
    n = 2 if _THIRD.search(s) else 1 if _SECOND.search(s) else 0 if _FIRST.search(s) else -1 if _LAST.search(s) else None
    if n is None: return None
    replying_to_question=idx and re.search(r"(?:ответил\w*|отвечал\w*).*?\bна\b.{0,32}\bвопрос\w*",s)
    rows=[row[idx] for row in pairs if ("?" in row[0] if replying_to_question else key(row))]
    if not rows or n>=len(rows): return "Такой реплики в доступной части переписки нет."
    # Never imply we still see the actual beginning of a long or expired session.
    opening={0:"Сначала",1:"Во второй раз",2:"В третий раз",-1:"Последним"}[n]
    if replying_to_question: return _report("Я ответил: ",rows[n])
    who=("я спросил" if idx else "вы спросили") if is_question else ("я сказал" if idx else "вы сказали")
    if n==-1: return _report("Последняя реплика, которую я помню: ",rows[n])
    return _report(opening+" "+who+": ",rows[n])
