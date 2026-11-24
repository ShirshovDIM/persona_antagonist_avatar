"""Unconfirmed biography is not world lore.

A faction name can be the user's referent without being an approved entity in
this revision, and without having any established relationship to the actor.
Read only nearby user utterances; an assistant line can never supply evidence.
"""
from collections.abc import Sequence
from dataclasses import dataclass
import re

from . import character_voice, visible_dialogue


# Grammatical labels only. Spellings are always taken from this user's words;
# there is no archive or world-name dictionary in this adapter.
_GROUP_KIND = r"(?:организаци\w*|фракци\w*|группировк\w*|групп\w*|служб\w*|корпораци\w*|отряд\w*|ведомств\w*)"
_WORD = r"[A-Za-zА-ЯЁа-яё][A-Za-zА-ЯЁа-яё0-9-]{1,29}"
_PROPER_WORD = r"[A-ZА-ЯЁ][A-Za-zА-ЯЁа-яё0-9-]{1,29}"
_PROPER = _PROPER_WORD + r"(?:\s+" + _PROPER_WORD + r"){0,2}"
_NAME = r'(?:[«"](?P<quoted>' + _WORD + r'(?:\s+' + _WORD + r'){0,3})[»"]|(?P<proper>' + _PROPER + r"))"
_COMMON_PARTY = r'(?P<common>(?i:бюро|отдел\w*|комитет\w*|палат\w*|совет\w*))\b(?!\s+(?:[«"]|[A-ZА-ЯЁ]))'
_LOWER_NAME = r"(?P<lower>[a-zа-яё][a-zа-яё0-9-]{1,29})(?=\s*(?:[.!?…,;:—–]|$))"
_TIE_HEAD = (
    r"(?i:\b(?:(?:что\s+общего|какая\s+связь)\s+между\s+(?:тобой|вами)\s+и"
    r"|что\s+у\s+(?:тебя|вас)\s+общего\s+с|что\s+связыва\w*\s+(?:тебя|вас)\s+с"
    r"|что\s+(?:тебя|вас)\s+связыва\w*\s+с)\s+)")
_TIE_QUERY = re.compile(_TIE_HEAD + r"(?:" + _NAME + r"|" + _COMMON_PARTY + r")")
_TIE_PRONOUN = re.compile(_TIE_HEAD + r"(?i:ним|ними|не[йю])\b")
_TASK_WORD = r"(?:задач\w*|задани\w*|поручени\w*|приказ\w*)"
_TASK_VERB = (r"(?:выполняешь|выполняете|исполняешь|исполняете|"
              r"бер[её]шь|бер[её]те|получаешь|получаете|делаешь|делаете)")
_TASK_TARGET = re.compile(
    r"(?i:\b(?:" + _TASK_VERB + r"(?:\s+" + _TASK_WORD + r")?|" + _TASK_WORD +
    r")\s+(?:от|для|по поручению|по заданию)\s+)"
    + r"(?:" + _NAME + r"|" + _COMMON_PARTY + r"|" + _LOWER_NAME + r")")
_TASK_TERMS = re.compile(r"\b"+_TASK_WORD+r"\b", re.I)
_PERSONAL_TASK = re.compile(r"\b"+_TASK_VERB+r"\b", re.I)
_TASK_PRONOUN = re.compile(
    r"\b(?:(?:от|для)\s+(?:них|него|не[её])|(?:их|его|е[её]|чьи)\s+" + _TASK_WORD + r")\b", re.I)
_TYPED = re.compile(r"(?i:\b" + _GROUP_KIND + r"\s+)" + _NAME)
_DEFINITION = re.compile(
    r'(?:^|[.!?;:—–]\s*|(?<=\s)-\s+)[«"]?(?P<definition>' + _WORD
    + r'(?:\s+' + _WORD + r'){0,2}?)[»"]?\s*'
    r'(?:(?:[—–-]\s*)?(?:это\s+)|[—–-]\s*)'
    r'(?:(?:просто|именно|лишь|только|всего\s+лишь)\s+){0,2}' + _GROUP_KIND + r"\b", re.I)
_RELATION_TARGET = re.compile(
    r"(?i:\b(?:на\s+сторон\w+|(?:ты|вы)\s+(?:(?:точно|тоже|вс[её]-таки|не)\s+)?(?:из|в|за)|"
    r"помога\w*|поддерж\w*|прикрыва\w*|подчиня\w*|руковод\w*|"
    r"работа\w*\s+(?:на|у|в)|служ\w*\s+(?:в|у)|состо\w*\s+в|"
    r"переш\w*\s+к|присоедини\w*\s+к|вступи\w*\s+в)\s+)"
    + r"(?:" + _NAME + r"|" + _COMMON_PARTY + r")")
_NAME_INTRO = re.compile(
    r"(?i:^(?:(?:а|и|ну|так)\s+)*(?:что\s+такое|кто\s+такие|что\s+за\s+организаци\w*)\s+)"
    + _NAME + r"\s*[.!?…]*$")
_ABOUT_LABEL = re.compile(
    r"(?i:(?:^|[,;:.!?]\s*)(?:(?:нет|а|не|теперь|именно)\s*[, ]+\s*){0,3}"
    r"(?:(?:я|речь)\s+(?:теперь\s+)?(?:не\s+)?|(?:поговорим|расскаж\w*)\s+)?"
    r"(?:про|о|об)\s+)" + _NAME)
_NAME_NOISE = frozenset(("организация", "фракция", "отряд", "служба", "группа",
                         "лифт", "дверь", "коридор", "выход", "проход", "окно", "створка",
                         "склад", "ворота", "лампа", "свет", "сторож", "жилец",
                         "вентилятор", "герой", "там", "они", "мне", "вы", "ты",
                         "них", "него", "неё", "нее", "ними", "мной", "нами", "тебя", "вас",
                         "меня", "нас", "себя", "других", "всех"))
_SECOND = re.compile(r"\b(?:ты|вы|тебя|тебе|тобой|вас|вам|вами|тво\w*|ваш\w*)\b", re.I)
_FIRST = re.compile(r"\b(?:я|мы|мне|меня|нам|нас|мой|моя|мои|наш(?:а|е|и|их|им|его|ей|ему)?)\b", re.I)
_THEM = re.compile(r"\b(?:их|им|них|ними|не[йю]|у нее|в ней|эт\w+\s+(?:организац\w*|фракци\w*|служб\w*|групп\w*)|"
                   r"туда|оттуда|с кем|там\s+служи\w*)\b", re.I)
_ORG = r"(?:организаци\w*|фракци\w*|служб\w*|ведомств\w*|группировк\w*|корпораци\w*|структур\w*|систем\w*|отряд\w*|спецслужб\w*|чекист\w*)"
_ORG_WORD = re.compile(r"\b"+_ORG+r"\b",re.I)
_PART = r"(?:частью|часть|членом|член|сотрудником|сотрудник|бойцом|бойцы|агентом|агент)"
_JOIN = re.compile(
    r"\b(?:вступи(?:л\w*|ть|ли|шь)|присоедини(?:л\w*|ться|шься)|"
    r"переш[её]л\w*|перешли|вош[её]л\w*|вошли|попал\w*|завербова\w*|взяли\s+на\s+службу|"
    r"(?:стал[аи]?|оказал\w*|были?|быть|станови\w*|стать|явля\w*)\s+(?:(?:их|е[её]|его|всегда)\s+)?"+_PART+r")\b",re.I)
_JOIN_TARGET = re.compile(r"\b(?:присоедини\w*|вступи\w*|завербова\w*|часть\w*|член\w*|сотрудни\w*|"
                          r"агент\w*|переш\w*\s+(?:на\s+сторон\w*|к\s+ним)|"+_ORG+r"|(?:к|у|на)\s+ни[мх]|"
                          r"в\s+(?:их|е[её]|его)\s+ряд\w*|(?:ряды|службу))\b",re.I)
_OPEN_JOIN = re.compile(r"^(?:(?:а|и|ну|так|вообще|ладно)\s+|(?:расскажи\w*|скажи\w*)\s+)*(?:как|когда|зачем|почему|с\s+какого\s+года)\b",
                        re.I)
_TOOL = re.compile(r"\b(?:марионет\w*|пешк\w*|инструмент\w*|цепн\w+\s+п[её]с\w*|кукл\w*)\b",re.I)
_TOOL_SLOT = re.compile(r"\b(?:каково\s+(?:это\s+)?быть|как\s+это\s+быть|как\s+оно\s+быть)\b",re.I)
_SIDES = re.compile(r"\b(?:(?:на|по)\s+(?:(?:их|е[её]|его|этой|той)\s+)?сторон\w+|подчиня\w*|служи\w*|состои\w*|числи\w*|"
                    r"работа\w*\s+(?:на|у|в)|сотрудни\w*|принадлеж\w*|"+_PART+r"|"
                    r"(?:приня\w*|выбра\w*|заня\w*)\s+(?:их|е[её]|его)\s+сторон\w*|"
                    r"(?:поддерж\w*|защища\w*|помога\w*|прикрыва\w*)\s+(?:им|их|е[её]|его|"+_ORG+r")|"
                    r"(?:чей|чья|чь[её])\s+(?:приказ\w*|команд\w*)|"
                    r"(?:из|в)\s+(?:(?:их|этой|той|какой|своей|вашей)\s+)?"+_ORG+r")\b",re.I)
_PERSONAL_AUTHORITY = re.compile(r"\b(?:на чь[её]й(?: ты| вы)? стороне|"
                    r"(?:кто|чьи)\s+(?:тебе\s+|вам\s+)?(?:плати\w*|отда[её]\w*\s+приказ\w*|да[её]\w*\s+приказ\w*|"
                    r"заплати\w*|нанял\w*)|"
                    r"(?:како\w*\s+)?у\s+(?:тебя|вас)\s+"+_ORG+r"|(?:кто|кому)\s+(?:ты|вы)\s+подчиня\w*|"
                    r"(?:ты|вы)\s+кому\s+подчиня\w*|"
                    r"(?:како\w*|какая)\s+у\s+(?:тебя|вас)\s+(?:должност\w*|зван\w*|чин\w*|ранг\w*))\b",re.I)
_SECOND_VERB = re.compile(r"\b(?:служишь|служите|работаешь|работаете|состоишь|состоите|числишься|числитесь|"
                           r"подчиняешься|подчиняетесь|принадлежишь|принадлежите|"
                           r"вступишь|переш[её]л\s*\?|присоединился\s*\?)\b",re.I)
_LOYALTY = re.compile(r"\b(?:(?:ты|вы)\s+(?:(?:тоже|ведь|реально|теперь|вс[её]-таки)\s+)?за\b|"
                      r"за\s+(?:кого|них|"+_ORG+r")\s+(?:ты|вы)\b)",re.I)
_WHICH = re.compile(r"\b(?:како\w*|как\s+называ\w*|како\w*\s+названи\w*)"
                    r"(?:\s+(?:кстати|же|именно|конкретно|это|была|было|той|этой)){0,4}\s+"+_ORG+r"\b",re.I)
_ONLY_WHICH = re.compile(r"^(?:(?:а|и|ну|так|из|в)\s+)*како\w*(?:\s+(?:кстати|же|именно|конкретно))?\s+"
                         +_ORG+r"\s*[.!?… ]*$",re.I)
_WHEN = re.compile(r"\b(?:когда|с\s+какого\s+года|сколько\s+лет|с\s+каких\s+пор)\b",re.I)
_TOPIC_SHIFT = re.compile(r"\b(?:речь\s+(?:теперь\s+)?(?:не\s+)?(?:про|о|об)|"
                          r"я\s+(?:теперь\s+)?(?:про|о|об)|поговорим\s+(?:про|о|об))\b",re.I)
_ELLIPSIS = re.compile(r"^(?:(?:а|и|ну|так|то\s+есть)\s+)*(?:(?:их|чей)\s+приказ|"
                      r"откуда\s+приказ|сколько\s+лет\s+(?:там|у\s+них)|(?:а\s+)?с\s+каких\s+пор)"
                      r"\s*[.!?… ]*$",re.I)
_NEUTRAL = re.compile(r"^(?:(?:а|и|ну)\s+)*(?:ясно|понятно|понял\w*|ладно|угу|дальше|а\s+дальше|"
                      r"серь[её]зно|верно|вот\s+как|допустим|не\s+убедили|хорошо|да|нет)"
                      r"\s*[.!?… ]*$",re.I)
_INFER_FOLLOWUP = re.compile(r"^(?:(?:а|и|ну|так)\s+)*(?:что|почему|зачем|когда|как|разве)\b"
                             r"[^.!?…;]{0,42}\b(?:они|их|им|них|эт\w*\s+"
                             r"(?:фракци\w*|организаци\w*|служб\w*|люди))\b",re.I)
_GROUP_FACT = re.compile(
    r"^(?:(?:а|и|так|ну)\s+)*(?:(?:кто\s+такие|что\s+такое|что\s+за\s+организаци\w*)\b|"
    r"(?:расскаж\w*|опиш\w*)\s+(?:(?:кратко|мне|нам)\s+)?(?:истори\w*|про|об?)\b|"
    r"(?:что|чем)\b[^.!?…;]{0,52}\b(?:дела\w*|сдела\w*|занима\w*|натвор\w*|хот\w*|планиру\w*)\b|"
    r"(?:почему|зачем|когда|как)\b[^.!?…;]{0,66}\b(?:дела\w*|сдела\w*|репресс\w*|"
    r"приш\w*\s+к\s+власт\w*|основан\w*|появил\w*|созда\w*)\b|"
    r"кто\b[^.!?…;]{0,46}\b(?:руковод\w*|возглавля\w*|команду\w*)\b)",re.I)
_ACTION_WORDS = (r"(?:забра\w*|задержа\w*|выгна\w*|закры\w*|откры\w*|опечата\w*|"
                 r"отобра\w*|перекры\w*|потребова\w*|приказа\w*|спрята\w*|вытащи\w*|"
                 r"переименова\w*|основа\w*|созда\w*|появи\w*|приш\w*\s+к\s+власт\w*)")
_ACTION_REPORTED = re.compile(r"\b" + _ACTION_WORDS + r"\b", re.I)
_ACTION_HEAD = (
    r"(?i:(?:^|[.!?;:]\s*)(?:(?:а|ну|нет|поправка)\s*[,.:]?\s+)?"
    r"(?:(?:как|почему|зачем|когда)\s+)?)")
_ACTION_TAIL = (r"(?i:\s+(?:(?:не|уже|снова|вчера|тогда|сейчас|якобы|действительно|ранее)\s+){0,3}"
                + _ACTION_WORDS + r"\b)")
_NAMED_ACTION = re.compile(_ACTION_HEAD + _NAME + _ACTION_TAIL)
_PRONOUN_ACTION = re.compile(r"\bони" + _ACTION_TAIL, re.I)
_ATTRIBUTED = re.compile(r"\b(?:по\s+вашим\s+словам|вы\s+(?:сказали|сообщили|утверждали)|"
                         r"из\s+ваших\s+слов|по\s+вашему\s+описанию)\b", re.I)
_UNSURE = re.compile(r"\b(?:кажется|допустим|может быть|наверное|похоже|возможно|если)\b",re.I)
_CONDITIONAL = re.compile(r"\b(?:если|когда)\b", re.I)
_INTERESTS = re.compile(
    r"\b(?:выгод\w*|не\s+на\s+руку|не\s+по\s+нраву|"
    r"не\s+(?:нрав\w*|устраива\w*|располага\w*)|не\s+в\s+(?:(?:их|его|е[её])\s+)?пользу|"
    r"соврать|солгать|исход\w*|вывод\w*)\b", re.I)
_OWN_ACTION = re.compile(
    r"\b(?:что|как)\s+(?:тогда\s+)?(?:(?:ты|вы)\s+)?(?:(?:сам[аи]?|тогда|бы)\s+)?"
    r"(?:делае(?:шь|те)|сделае(?:шь|те)|поступи(?:шь|те)|поступил\w*|буде(?:шь|те)\s+делать)\b", re.I)

_ACTOR_ASSERTION = re.compile(
    r"\b(?:я|мы)\s*(?:[,—–-]\s*)?(?:(?:не|никогда|всегда|давно|уже|раньше|пока|просто|"
    r"поначалу|тогда|теперь|был[аи]?|есть|больше|всё|все|даже|лишь|с\s+тех\s+пор)\s+){0,7}"
    r"(?:(?:инструмент|марионетк\w*|пешк\w*)\b|(?:(?:их|е[её]|его)\s+)"+_PART+r"\b|"
    +_PART+r"\s+(?:(?:их|е[её]|его|этой)\s+)?"+_ORG+r"\b|"
    r"на\s+(?:(?:их|е[её]|его|чьей)\s+)?сторон\w*\b|"
    r"(?:служил\w*|служу|служим|состоял\w*|состою|состоим|"
    r"подчиняюсь|подчинял\w*|присоедин\w*|вступил\w*|завербовал\w*|вышел\s+из|"
    r"стал[аи]?\s+частью|членом|покинул\w*)\b|"
    r"действу\w*\s+по\s+(?:их|е[её]|его|чьему)\s+приказ\w*\b|"
    r"(?:исполня\w*|выполня\w*)\s+(?:их|е[её]|его)\s+(?:приказ\w*|задани\w*)\b)",re.I)
_CLAIMED_ORG = re.compile(
    r"\b(?:(?:наше|наша|наши|моя|мои|мо[её])\s+(?:" + _GROUP_KIND + r"|начальств\w*|"
    r"ведомств\w*|руководств\w*|командир\w*|куратор\w*)|"
    r"(?:мне|нам)\s+(?:приказал\w*|плат\w*|прислал\w*\s+приказ)|"
    r"(?:они\s+)?(?:меня|нас)\s+(?:нанял\w*|завербова\w*|посла\w*|использу\w*))\b", re.I)
_POSSESSIVE_NAME = re.compile(
    r"(?i:\b(?:у\s+нас\s+(?:в|из)|наше|наша|наши|моя|мои|мо[её])\s+)" + _NAME)
_BARE_ACTOR_LINK = re.compile(
    r"(?i:^\s*(?:(?:а|да|нет)[, ]+\s*)?(?:я|мы)\s+(?:не\s+)?"
    r"(?:(?:быв\w*|был\w*|были|всегда|теперь|раньше|давно)\s+){0,3}(?:из|в|с|за)\s+)"
    + _NAME)
_BARE_BIO = re.compile(
    r"^\s*(?:(?:не|никогда|раньше|всегда|давно|тогда|теперь)\s+){0,4}"
    r"(?:служу|служим|служил[аи]?|состою|состоим|состоял[аи]?|"
    r"подчиняюсь|подчиняемся|подчинял(?:ся|ась|ись)|вступил[аи]?|"
    r"присоединил(?:ся|ась|ись)|работа\w*\s+(?:на|у)|"
    r"исполня\w*\s+(?:их|е[её]|его)\s+приказ\w*)\b", re.I)
_BIO_AUTHORITY_VERBS = r"(?:плат\w*|приказа\w*|наня\w*|завербова\w*|использу\w*)"
_PRONOUN_BIO = re.compile(
    r"\b(?:они|их\s+люди)\s+(?:не\s+)?(?:(?:мне|нам|меня|нас)\s+(?:не\s+)?" + _BIO_AUTHORITY_VERBS +
    r"|" + _BIO_AUTHORITY_VERBS + r"\s+(?:мне|нам|меня|нас))\b", re.I)
_FIRSTHAND_SECRET = re.compile(
    r"(?:\b(?:я|мы)\b[^.!?]{0,24}\b|^\s*)(?:знаю|знаем|видел\w*|слышал\w*)\b[^.!?]{0,45}"
    r"\b(?:тел[ао]?|труп\w*|захоронени\w*)\b", re.I)
_UNSUPPORTED_CORPSES = re.compile(
    r"\b(?:тел[ао]?|труп\w*|захоронени\w*)\s+(?:(?:были|было)\s+)?(?:спрятан\w*|зарыт\w*|"
    r"леж\w*|найден\w*|вывезен\w*)\b", re.I)

@dataclass(frozen=True)
class Reference:
    label: str
    author: str = "user"


def _reference_label(match):
    groups = match.groupdict()
    raw = next(value for value in groups.values() if value is not None)
    label = " ".join(raw.split())
    if not (2 <= len(label) <= 36) or (not groups.get("quoted") and label.casefold() in _NAME_NOISE):
        return None
    return label[:1].upper() + label[1:]


def references(line: str) -> tuple[Reference, ...]:
    """Extract bounded user-written labels from grammatical slots, not facts."""
    found = []
    for rule in (_TYPED, _DEFINITION, _RELATION_TARGET, _NAME_INTRO, _ABOUT_LABEL, _NAMED_ACTION,
                 _TIE_QUERY, _TASK_TARGET):
        if rule is _TASK_TARGET and not _TASK_TERMS.search(line):
            continue
        for match in rule.finditer(line):
            if label := _reference_label(match):
                found.append((match.start(), label))
    deduplicated = {}
    for _, label in sorted(found):
        deduplicated.setdefault(label.casefold(), label)
    return tuple(Reference(label) for label in deduplicated.values())

def intent(line: str) -> str | None:
    """Protect either polarity of a supposed link. Scene questions aren't bio."""
    for clause in re.split(r"[.!?;…]+",line):
        clause=clause.strip()
        refs=references(clause)
        explicit=bool(_SECOND.search(clause) or _SECOND_VERB.search(clause))
        related=bool(refs or _THEM.search(clause) or _ORG_WORD.search(clause))
        if _TIE_PRONOUN.search(clause) or any(_reference_label(m) for m in _TIE_QUERY.finditer(clause)):
            return "connection"
        if _TASK_TERMS.search(clause) and _PERSONAL_TASK.search(clause) and (
            _TASK_PRONOUN.search(clause) or any(_reference_label(m) for m in _TASK_TARGET.finditer(clause))
        ):
            return "assignment"
        if _TOOL.search(clause) and related and (_TOOL_SLOT.search(clause) or explicit):
            return "tool"
        if _JOIN.search(clause) and _JOIN_TARGET.search(clause):
            if explicit or (not _FIRST.search(clause) and _OPEN_JOIN.search(clause)
                            and re.search(r"\b(?:к ним|в их|вступи\w*|завербова\w*)\b",clause,re.I)):
                return "origin"
        if explicit and (_PERSONAL_AUTHORITY.search(clause) or
                         (related and (_SIDES.search(clause) or _LOYALTY.search(clause) or
                                      (refs and _RELATION_TARGET.search(clause))))):
            return "origin" if _WHEN.search(clause) else "allegiance"
        # Elliptical yet plainly personal; don't treat "каково Бюро" as this.
        if related and re.search(r"\b(?:ты|вы)\s+(?:(?:точно|тоже|вс[её]-таки)\s+)?(из|в|за)\b",clause,re.I) and refs:
            return "allegiance"
        if _OPEN_JOIN.search(clause) and related and re.search(r"\b(?:уш[её]л\w*|ушли|покинул\w*)\b",clause,re.I):
            if explicit or _THEM.search(clause) and not _FIRST.search(clause):
                return "origin"
    if _ONLY_WHICH.fullmatch(line.strip()): return "label"
    if _ELLIPSIS.fullmatch(line.strip()): return "ellipsis"
    return None


def _nearby(line: str, pairs: Sequence[tuple[str,str]]) -> tuple[Reference,...]:
    def qualified(text):
        found=references(text)
        if len(found)>1:
            chosen=re.search(r"\bне\b[^.!?…;]{1,80},\s*а\s+([^.!?…;]+)",text,re.I)
            if chosen and (corrected:=references(chosen[1])): return corrected
            first=re.split(r",\s*а\s+не\s+",text,maxsplit=1,flags=re.I)
            if len(first)>1 and (corrected:=references(first[0])): return corrected
        return found

    now=qualified(line)
    if now: return now
    # A new unnamed conversation about an unrelated subject closes the chain.
    # No scan through the assistant history or unbounded lookup of past labels.
    for user,_ in reversed(pairs[-5:]):
        if visible_dialogue.intent(user):
            continue
        found=qualified(user)
        if intent(user) or _NEUTRAL.fullmatch(user):
            if found: return found
            continue
        # A noun in a neutral *lore* question can establish a referent,
        # but "I saw it written on a door" is evidence about the door, not this link.
        if found and (_TOPIC_SHIFT.search(user) or _ABOUT_LABEL.search(user) or
                      _DEFINITION.search(user) or _TYPED.search(user) or re.match(
            r"^(?:а\s+)?(?:кто\s+такие|что\s+такое|расскаж\w*\s+о)\b",user,re.I)):
            return found
        if found and "?" not in user and _ACTION_REPORTED.search(user) and not _UNSURE.search(user):
            return found
        break
    return ()


def reply(line: str, pairs: Sequence[tuple[str,str]]) -> str | None:
    kind=intent(line)
    if kind is None:
        if character_voice.wants_example(line) and _recent_pressure(pairs):
            return ("Допустим, один говорит, что свет погас до лифта, другой - что после. "
                    "Я сверю отметки времени. Голос погромче часы не поправит.")
        if _party_pressure(line, pairs):
            return ("Чужая выгода не меняет того, что было. "
                    "Если две записи расходятся, сперва сверю время, а не должности.")
        return _group_fact_reply(line,pairs)
    found=_nearby(line,pairs)
    if kind in {"label","ellipsis"} and not found:
        if kind=="label": return "В этой части разговора вы не назвали организацию."
        return None  # "чей приказ?" can instead be about a scene action.
    if len(found)>1:
        return "Вы назвали несколько сторон. Ни к одной меня не приписывайте без оснований."
    label="«"+found[0].label+"»" if found else None
    if kind=="connection":
        return ("Вы назвали "+label+". Пока нас связывает только ваш вопрос." if label
                else "Я ещё не говорил, что нас что-то связывает. Из вопроса это не следует.")
    if kind=="assignment":
        return "Поручений от " + (label or "них") + " я не называл. Должность мне пока не сочиняйте."
    if kind=="label":
        return "Вы назвали "+label+". Это название из разговора, а не ответ о моей службе."
    if kind=="origin":
        if label and _WHICH.search(line):
            return "Название, которое вы дали, — "+label+". Вступление — ваша версия. Биографию к ней не припишу."
        if label:
            return "Вы всё ещё про "+label+". Вступление ничем не подтверждено. Личное дело за меня не заполняйте."
        return "Я не говорил, что вступал в организацию. Дату для чужой версии не придумаю."
    if kind=="tool":
        return (("Вы про "+label+". ") if label else "")+"«Инструмент» — ваша формулировка, не моя должность."
    if kind=="ellipsis":
        return "Вы имеете в виду "+label+". Что приказ пришёл оттуда, я не говорил."
    if label:
        return "Вы назвали "+label+". Этого мало, чтобы зачислить меня к ним. Подпись за меня не ставьте."
    return "Кому я подчиняюсь, я вам не говорил. Не заполняйте эту строку за меня."


def _party_pressure(line, pairs):
    """A hypothetical about the actor's reaction, not new evidence of a link."""
    if not (_CONDITIONAL.search(line) and _OWN_ACTION.search(line) and _INTERESTS.search(line)):
        return False
    found = _nearby(line, pairs)
    return len(found) == 1 and bool(
        _THEM.search(line) or re.search(r"\b" + re.escape(found[0].label) + r"\b", line, re.I)
    )


def _recent_pressure(pairs):
    for i in range(len(pairs) - 1, max(-1, len(pairs) - 4), -1):
        user = pairs[i][0]
        if not _NEUTRAL.fullmatch(user):
            return _party_pressure(user, pairs[:i])
    return False


def user_reference(line: str, pairs: Sequence[tuple[str,str]]) -> Reference | None:
    """Current user-sourced reference, never an entity from a world catalog."""
    if not (references(line) or intent(line) or _INFER_FOLLOWUP.search(line)):
        return None
    found = _nearby(line, pairs)
    return found[0] if len(found) == 1 else None

def _group_fact_reply(line, pairs):
    if not _GROUP_FACT.search(line) or not (ref := user_reference(line, pairs)):
        return None
    name = ref.label
    for user, _ in reversed(pairs[-5:]):
        prior = _nearby(user, ())
        if (prior and prior == (ref,) and "?" not in user
                and not _UNSURE.search(user) and _ACTION_REPORTED.search(user)):
            clipped = user[:126] + "…" if len(user) > 126 else user.rstrip(".!… ")
            return ("Про «" + name + "» у нас есть ваши слова: «" + clipped
                    + "». Больше из них выжать не получится.")
        if visible_dialogue.intent(user) or _NEUTRAL.fullmatch(user):
            continue
        if (intent(user) or (prior and (_NAME_INTRO.search(user) or _DEFINITION.search(user)
                                        or _ABOUT_LABEL.search(user) or _TYPED.search(user)))):
            if prior and prior != (ref,):
                break
            continue
        break  # An unrelated or retracted episode ends these claims.
    if _NAME_INTRO.fullmatch(line) or _TYPED.search(line) and re.search(r"\bчто\s+такое\b", line, re.I):
        return "Вы назвали «" + name + "». Одно название ничего не устанавливает."
    return ("Вы про «" + name + "». Их действий я не подтверждал. "
            "Из одного названия показаний не сошьёшь.")


def asserts_unapproved_bio(line: str) -> bool:
    if (_ACTOR_ASSERTION.search(line) or _CLAIMED_ORG.search(line)
            or _PRONOUN_BIO.search(line) or _POSSESSIVE_NAME.search(line)):
        return True
    for clause in re.split(r"[.!?;…]+", line):
        if _BARE_BIO.search(clause) or _BARE_ACTOR_LINK.search(clause):
            return True
        if _FIRSTHAND_SECRET.search(clause):
            return True
        # Unknown parties and events are not given a history by the model.
        # Attributed claims or uncertainty can remain as conversation.
        if not (_ATTRIBUTED.search(clause) or _UNSURE.search(clause)):
            named_action = any(
                " ".join((m["quoted"] or m["proper"]).split()).casefold() not in _NAME_NOISE
                for m in _NAMED_ACTION.finditer(clause)
            )
            if named_action or _PRONOUN_ACTION.search(clause) or _UNSUPPORTED_CORPSES.search(clause):
                return True
    return False
