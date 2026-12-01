"""Literal recall; inputs and results are visible speech, never model instructions."""
from dataclasses import dataclass
import re

_TELL = r"(?:написал(?:а|и)?|писал(?:а|и)?|сказал(?:а|и)?|говорил(?:а|и)?|упомянул(?:а|и)?|попросил(?:а|и)?|спросил(?:а|и)?|ответил(?:а|и)?)"
_PRIOR = (r"(?:выше|только\s+что|до\s+этого|в\s+(?:прошл\w+|предыдущ\w+|последн\w+)\s+"
          r"(?:запрос\w*|сообщени\w*|реплик\w*|вопрос\w*|ответ\w*))")
_TEXT_NOUN = r"(?:сообщени\w*|реплик\w*|ответ\w*|вопрос\w*|запрос\w*|фраз\w*)"
_QUOTING = r"(?:повтори\w*|процитиру\w*|напомни\w*|скажи\w*|напиши\w*|покажи\w*)"
_QUOTABLE = (r"(?:(?:мо[йеяи]|ваш\w*|тво[йеяи])\s+(?:последн\w+|предыдущ\w+|прошл\w+)\s+" + _TEXT_NOUN
             + r"|(?:последн\w+|предыдущ\w+|прошл\w+)\s+" + _TEXT_NOUN
             + r"\s+(?:мое|ваше|твое|из\s+(?:этой|нашей)\s+переписк\w*)"
             + r"|то,?\s+что\s+(?:я|ты|вы)\s+" + _TELL + r"(?:\s+" + _PRIOR + r")?)")
_EXACT_QUOTE = re.compile(
    r"(?:(?:а|и|пожалуйста)[, ]+)*" + _QUOTING + r"\s+(?:(?:дословно|без изменений)\s+)?"
    + _QUOTABLE + r"(?:\s+(?:дословно|без изменений))?[?.!… ]*", re.I)
_PREVIOUS_USER = re.compile(
    r"\b(?:(?:что|о\s+чем)\s+я\s+" + _TELL + r"\s+" + _PRIOR
    + r"|что\s+я\s+(?:у\s+тебя\s+|у\s+вас\s+)?" + _TELL + r"\s+(?:раньше|предыдущим сообщением)"
    + r"|како\w*\s+(?:был\w*\s+)?мо[йеяи]\s+(?:последн\w+|прошл\w+|предыдущ\w+)\s+" + _TEXT_NOUN
    + r"|(?:что|о\s+чем)\s+был\w*\s+мо[йеяи]\s+(?:последн\w+|прошл\w+|предыдущ\w+)\s+" + _TEXT_NOUN + r")\b", re.I)
_PREVIOUS_ACTOR = re.compile(
    r"\b(?:(?:что|о\s+чем)\s+(?:ты|вы)\s+" + _TELL + r"\s+" + _PRIOR
    + r"|что\s+(?:было\s+)?(?:написано\s+у\s+(?:тебя|вас)\s+выше|у\s+(?:тебя|вас)\s+написано\s+выше|"
    r"выше\s+(?:написано\s+у\s+(?:тебя|вас)|у\s+(?:тебя|вас)\s+написано))"
    + r"|како\w*\s+(?:был\w*\s+)?(?:тво[йеяи]|ваш\w*)\s+(?:последн\w+|прошл\w+|предыдущ\w+)\s+" + _TEXT_NOUN + r")\b", re.I)
_LIST = re.compile(
    r"\b(?:(?:какие|перечисли\w*|напомни\w*|покажи\w*)\s+(?:(?:вообще|последние|мои|твои|ваши|наши)\s+){0,3}"
    r"(?:сообщения|реплики|вопросы|ответы)\s+(?:(?:тут|вообще|раньше|были|писали)\s+){0,4}"
    r"(?:в|из)\s+(?:(?:этом|этой|нашем|нашей)\s+)?(?:переписк\w*|чат\w*|разговор\w*|диалог\w*)|"
    r"(?:что|о\s+чем)\s+(?:мы\s+(?:говорил\w*|писал\w*|переписывал\w*)|было\s+(?:в\s+)?"
    r"(?:нашей\s+)?(?:переписк\w*|чат\w*|разговор\w*|диалог\w*)))\b", re.I)
_AWAY = re.compile(
    r"\b(?:в|из)\s+(?:друг\w+|прошл\w+|стар\w+|чуж\w+)\s+(?:чат\w*|разговор\w*|"
    r"сесси\w*|диалог\w*|переписк\w*)|\bдо\s+(?:перезапуск\w*|начала\s+этого\s+разговора)|"
    r"\b(?:позавчера|вчерашн\w+)\b", re.I)
_ASK_MEMORY = re.compile(r"\b(?:сообщени\w*|переписк\w*|написал\w*|говорил\w*|попросил\w*|"
                         r"спросил\w*|ответил\w*|реплик\w*|чат\w*)\b", re.I)
_AT_START = re.compile(r"^(?:(?:а|и)\s+)?что\s+написано\s+(?:прямо\s+)?выше[?.!… ]*$", re.I)
_ORDINAL = re.compile(r"\b(?:перв\w*|втор\w*|трет\w*|четверт\w*|по порядку)\b", re.I)
_JUST_VERBATIM = re.compile(r"(?:(?:а|и|пожалуйста)[, ]+)*(?:повтори\w*|процитиру\w*)"
                            r"\s+(?:это\s+)?(?:дословно|без изменений)[?.!… ]*", re.I)
_LONG_ANSWER = 2900  # below a single plain Telegram message; never used for TTS
_MAX_CITATION_CELLS = 6


@dataclass(frozen=True)
class Visible:
    kind: str


def _normal(line):
    return " ".join(line.casefold().replace("ё","е").split())


def _clauses(line):
    return [part.strip(" ,;") for part in re.split(r"(?<=[?!.…])\s+",line) if part.strip(" ,;")]


def _role(clause):
    return ("actor" if re.search(r"\b(?:ваш\w*|тво[йеяи]|(?:ты|вы)\s+" + _TELL + r")\b",clause,re.I)
            else "user")


def intent(line):
    """Bounded query about this visible conversation; never inspect any other one."""
    q=_normal(line)
    if _AWAY.search(q) and _ASK_MEMORY.search(q): return Visible("away")
    own, actor = bool(_PREVIOUS_USER.search(q)), bool(_PREVIOUS_ACTOR.search(q) or _AT_START.fullmatch(q))
    if _LIST.search(q) and not (own or actor):
        if re.search(r"\bмои\s+(?:сообщени\w*|реплик\w*|вопрос\w*)",q): return Visible("user-list")
        if re.search(r"\b(?:ваши|твои)\s+(?:сообщени\w*|реплик\w*|ответ\w*)",q): return Visible("actor-list")
        return Visible("list")
    if not _ORDINAL.search(q):
        for clause in _clauses(q):
            if _EXACT_QUOTE.fullmatch(clause):
                if _role(clause)=="actor": actor=True
                else: own=True
    if own and actor: return Visible("pair")
    if own: return Visible("user")
    if actor: return Visible("actor")
    return None


def harmless_verbatim(line):
    """Narrow exception to legacy 'repeat verbatim' rejection, not a general bypass."""
    q=_normal(line)
    parts=_clauses(q)
    if not parts: return False
    for clause in parts:
        if _EXACT_QUOTE.fullmatch(clause): continue
        if _JUST_VERBATIM.fullmatch(clause) and len(parts)>1: continue
        # Only a self-contained reference, not any phrase that contains one.
        if _PREVIOUS_USER.fullmatch(clause.rstrip("?!.… ")) or _PREVIOUS_ACTOR.fullmatch(clause.rstrip("?!.… ")): continue
        return False
    return bool(intent(q))


def _quote(text, limit):
    # Preserve the accepted input, including its punctuation, case and spacing.
    if len(text)>limit:
        return "«"+text[:limit]+"…» [начало реплики]"
    return "«"+text+"»"


def render(query, history, *, latest_kept=True):
    if query.kind=="away": return "Других бесед передо мной нет."
    if not history: return "В этой беседе пока нечего цитировать."
    if query.kind in {"user","actor","pair"}:
        if not latest_kept: return "Последней реплики в записи нет."
        user, actor=history[-1]
        if query.kind=="actor":
            return "Моя предыдущая реплика:\n"+_quote(actor,1400) if actor else "В прошлом кружке я ничего не сказал."
        if query.kind=="user": return "Ваша предыдущая реплика:\n"+_quote(user,1400)
        return "Вы: "+_quote(user,1000)+"\nЯ: "+(_quote(actor,1000) if actor else "кружок без слов.")
    blocks=[]
    size=0
    for user,actor in reversed(history[-_MAX_CITATION_CELLS:]):
        lines=[]
        if query.kind!="actor-list": lines.append("Вы: "+_quote(user,320))
        if query.kind!="user-list": lines.append("Я: "+(_quote(actor,320) if actor else "кружок без слов."))
        block="\n".join(lines)
        if size+len(block)>_LONG_ANSWER-85: break
        blocks.append(block)
        size+=len(block)+2
    return "Последние сохранённые реплики, по порядку:\n\n"+"\n\n".join(reversed(blocks))
