"""Plain presentation for the actor's new lines, never for literal history."""
import re

_DECORATION = re.compile(r"\*\*([^*\n]+)\*\*|__([^_\n]+)__|(?<!\w)\*([^*\n]+)\*(?!\w)")
_ASIDE = re.compile(r"^\s*\((?:молчит|пауза|вздыхает|улыбается|хмыкает|смеётся)\)\s*",re.I)
_PROMPT_LABEL = re.compile(r"^\s*(?:антагонист|ответ|реплика)\s*:\s*",re.I)
_FILLER_START = re.compile(r"^\s*(?:конечно|безусловно|итак|разумеется),\s+(?=\S)",re.I)
_BAD_FORMAT = re.compile(r"(?:```|https?://|www\.|<[^>]+>|\[[^\]\r\n]+\]\s*\(|(?:^|\n)\s*(?:\d+[.)]|[*•#>-])\s+)",re.I)
_INVISIBLE = str.maketrans({"\u200b":"","\ufeff":"","\u2066":"","\u2067":"","\u2068":"","\u2069":""})
_PUNCT = str.maketrans({"“":'"',"”":'"',"„":'"',"…":"...","–":"-","—":"-","−":"-"})
_QUOTE = re.compile(r"(«[^»]*»)",re.S)


def initial_upper(line):
    return line[:1].upper()+line[1:]


def delivery(line: str):
    """Do not alter punctuation inside a quoted utterance."""
    parts=_QUOTE.split(line)
    for i in range(0,len(parts),2):
        parts[i]=parts[i].translate(_INVISIBLE).translate(_PUNCT)
    return "".join(parts).strip()


def generated(raw: str) -> str | None:
    if not isinstance(raw,str) or len(raw)>1200 or _BAD_FORMAT.search(raw):
        return None
    text=raw.translate(_INVISIBLE).strip()
    text=_DECORATION.sub(lambda m: next(g for g in m.groups() if g is not None),text)
    text=_ASIDE.sub("",_PROMPT_LABEL.sub("",text))
    text=_FILLER_START.sub("",text)
    return initial_upper(delivery(text))
