"""A short-lived view of the caller's own conversation. No storage or I/O."""

from dataclasses import dataclass
import re

from .turn_order import hypothetical


_KEEP = 16
_YEAR = re.compile(r"\b(?:18|19|20|21)\d{2}\b")
_DATE_FORM = re.compile(
    r"\b(?:в|годом|датирован\w*)\s+(?:18|19|20|21)\d{2}\b|"
    r"\b(?:18|19|20|21)\d{2}(?:[-–]м)?\s+год\w*\b|"
    r"^(?:(?:нет|поправка)[,: ]+)?(?:18|19|20|21)\d{2}[.!… ]*$", re.I)
_CORRECTION = re.compile(
    r"^(?:нет[,.: ]|поправка\b|уточнение\b|исправлюсь\b|поправлюсь\b|на самом деле\b|"
    r"я (?:ошибся|ошиблась|перепутал|перепутала)\b)|\bне\b[^.!?]{0,65},\s*а\b", re.I)
_OBSERVE = re.compile(r"\b(?:видел\w*|слышал\w*|заметил\w*|прочитал\w*|наш[её]л|нашла)\b", re.I)
_HYPOTHESIS = re.compile(r"\b(?:кажется|может быть|наверное|похоже|возможно|подозреваю|предполагаю|версия)\b", re.I)
_BEGIN = re.compile(r"\b(?:сначала|сперва|вначале|первым|первой|раньше всего)\b", re.I)
_LATER = re.compile(r"\b(?:потом|затем|следом|далее|после этого|через\s+(?:\w+[- ]?){0,3}(?:минут\w*|секунд\w*|час\w*))\b", re.I)
_ORDER = re.compile(r"\b(?:раньше|позже|первым|первой|сначала|сперва|порядок|последовательност\w*|хронологи\w*)\b", re.I)
_SPEAKER = re.compile(r"\bкто\s+(?:это\s+)?(?:сказал\w*|сообщил\w*|говорил\w*|назвал\w*|упомянул\w*|рассказал\w*)\b", re.I)
_REPORTED = re.compile(
    r"^(?:по словам\s+)?(жилец|сосед(?:ка)?|охранник|прохожий|дежурный|диспетчер|свидетель|"
    r"рабочий|механик|водитель|оператор)\s+(?:сказал[аи]?|сообщил[аи]?|говорил[аи]?|услышал[аи]?|предположил[аи]?)\b",
    re.I,
)
_ASSISTANT_ATTRIBUTION = re.compile(r"\b(?:вы\s+(?:сказали|говорили|упомянули|назвали|видели|слышали)|по вашим словам|по вашему (?:описанию|рассказу))\b", re.I)
_YEAR_ASK = re.compile(
    r"\b(?:какой|который|в каком|что за)\s+год\w*\b|^(?:а\s+)?год[?!… .]*$|"
    r"^(?:а\s+)?когда\s+(?:это было|это случилось|это произошло)[?!… .]*$", re.I)
_YEAR_NOISE = frozenset((
    "год", "года", "году", "годом", "годов", "годах", "дату", "дата", "точна", "время",
    "каком", "котор", "какой", "назва", "указы", "отмеч", "было", "был", "сама", "само",
    "произ", "случи", "вспом", "попра", "уточн", "исправ", "давно", "точно", "после",
    "снача", "сперв", "потом", "затем", "раньш", "позже", "через", "минут", "секун",
    "внима", "након", "ранее", "назыв", "итоге",
))
_LOOKBACK = re.compile(
    r"\b(?:что\s+(?:именно\s+)?(?:я|вы|ты|мы)\s+(?:сказал\w*|говорил\w*|назвал\w*|упомянул\w*|видел\w*|слышал\w*|"
    r"уже\s+знаем|установил\w*)|что\s+(?:изменилось|поправил\w*|исправил\w*)|"
    r"вспомни(?:те)?|напомни(?:те)?|подведи(?:те)? итог|поправк\w*|что\s+мы\s+(?:знаем|обсудили))\b", re.I)
_FOCUS = re.compile(r"\b[а-яё]{3,}\b", re.I)
_SKIP = frozenset((
    "что", "кто", "как", "когда", "зачем", "какое", "какой", "который", "раньше",
    "итоге", "сказал", "сказали", "говорил", "говорили", "это", "был", "была",
    "были", "помнишь", "именно", "почему", "проверь", "назвал", "расскажи",
    "видели", "слышали", "установили", "произошло", "только", "поправили", "вспомни", "вспомните",
    "напомни", "напомните", "докажите", "обоснуйте", "докажи", "пожалуйста",
))
_STEMS = ("двер", "свет", "ламп", "лифт", "щелч", "щёлк", "шаг",
          "удар", "проход", "створк", "кнопк", "таблич", "мест", "журна")


def _words(line):
    words = (w.casefold() for w in _FOCUS.findall(line))
    return {next((stem for stem in _STEMS if w.startswith(stem)), w[:5])
            for w in words if w not in _SKIP}


_PREDICATES = tuple(re.compile(rx, re.I) for rx in (
    r"откры\w*", r"закры\w*", r"замен\w*", r"приеха\w*", r"прибы\w*", r"щелкну\w*|щёлкну\w*",
    r"пога\w*", r"загоре\w*", r"отключ\w*", r"включ\w*", r"нажа\w*", r"слыш\w*", r"виде\w*",
))


def _assertion_status(line, pattern):
    found = False
    for match in pattern.finditer(line):
        found = True
        prev = line[max(0, match.start() - 32):match.start()]
        if re.search(r"\bне\s+(?:(?:был[оиа]?|смог(?:ла)?|успел[аи]?)\s+)?$", prev, re.I):
            return False
    return True if found else None


def _sentence(line, limit=132):
    line = line.strip(" \t.!?…;")
    if len(line) <= limit:
        return line
    return line[:limit+1].rsplit(" ", 1)[0]+ "…"


def _quote(line, limit=128):
    return "«" + _sentence(line, limit).replace("«", "‹").replace("»", "›") + "»"


def _date_scope(line):
    return _words(line) - _YEAR_NOISE


def _date_actions(line):
    return {i for i, pattern in enumerate(_PREDICATES) if _assertion_status(line, pattern) is True}


def _date_record(line):
    # In "не в A, а в B" the source of truth is B. A pure retraction
    # records None so an earlier now-denied year cannot reappear.
    years = set()
    qualified = r"\b(?:не(?:\s+(?:в|под|ранее|позднее|после|до|этот)){0,3}|до|после|примерно(?:\s+в)?)\s*$"
    for hit in _YEAR.finditer(line):
        lead = line[max(0, hit.start()-28):hit.start()]
        if not re.search(qualified, lead, re.I):
            years.add(hit.group())
    # Multiple distinct positive dates in one clause are ambiguous offline.
    return years.pop() if len(years) == 1 else None

@dataclass(frozen=True)
class Utterance:
    speaker: str
    text: str

    @property
    def evidence(self):
        """Interpret just the provenance of a turn, not its truth."""
        if self.speaker=="actor":
            return "character_line"
        explicit=re.match(r"^(?:(?:нет|так)\s*[,.: -]+\s*)?(?:поправ\w*|уточн\w*|исправл\w*|точнее|"
                          r"я\s+(?:ошиб\w*|перепут\w*))\b",self.text,re.I)
        if (explicit or (_CORRECTION.search(self.text) and _YEAR.search(self.text))) and "?" not in self.text:
            return "correction"
        if _HYPOTHESIS.search(self.text):
            return "hypothesis"
        if _REPORTED.match(self.text) or re.search(r"\b(?:по\s+словам|мне\s+(?:рассказали|сказали)|говорят,\s+что)\b",self.text,re.I):
            return "reported"
        if "?" in self.text:
            return "question"
        if _OBSERVE.search(self.text):
            return "claimed_observation"
        return "statement"


@dataclass(frozen=True)
class Memory:
    pairs: tuple[tuple[str, str], ...]

    @classmethod
    def bounded(cls, history, clean, usable):
        pairs = []
        for user, actor in history[-_KEEP:]:
            user, actor = clean(user, 600), clean(actor, 220)
            # Drop blocked user utterances together with their reply to avoid
            # smuggling direct identifiers/unsafe instructions into the context.
            if user and usable(user):
                pairs.append((user, actor))
        return cls(tuple(pairs))

    def lines(self):
        return tuple(Utterance(speaker, line) for user, actor in self.pairs
                     for speaker, line in (("user", user), ("actor", actor)) if line)

    def latest_year(self, question):
        """Recall only an explicitly stated year in the right event scope."""
        dated_clause, *rest = re.split(r"\s+и\s+(?=(?:что|кто|как|почему)\b)", question, maxsplit=1, flags=re.I)
        requested = _date_scope(dated_clause)
        # A compound question may ask what year *I said* and, independently,
        # what happened first. A dated event is not required for quoted speech.
        about_what_was_said = (not requested and bool(rest) and
                               re.search(r"\bя\s+(?:(?:в итоге|тогда|потом|сначала)\s+)?"
                                         r"(?:назвал\w*|сказал\w*|упомянул\w*|указал\w*)\b", dated_clause,re.I))
        actions = _date_actions(dated_clause)
        if not requested and rest:
            requested = _date_scope(rest[0]) & set(_STEMS)
            actions = set()  # The second question identifies the episode, not the date predicate.
        topical = requested & set(_STEMS)
        rows = []
        context = (set(), set())
        for line, _ in self.pairs:
            if "?" in line or _HYPOTHESIS.search(line):
                continue
            scope = _date_scope(line)
            verbs = _date_actions(line)
            if _DATE_FORM.search(line):
                if not scope:
                    scope, verbs = rows[-1][1:3] if _CORRECTION.search(line) and rows else context
                rows.append((_date_record(line), scope, verbs))
            elif scope and not _CORRECTION.search(line):
                context = (scope, verbs)
        for year, scope, verbs in reversed(rows):
            if requested:
                if topical and not topical <= scope:
                    continue
                if not topical and not requested & scope:
                    continue
                if actions and not actions <= verbs:
                    continue  # Two events can involve the same object.
            return year
        if about_what_was_said and rows:
            return rows[-1][0]
        return None

    def explicit_order(self, question):
        # Never infer event chronology from the order of messages. The caller
        # must have used an order marker or described one event relative to another.
        asked = _words(question) & set(_STEMS)
        start = None
        for user, _ in reversed(self.pairs):
            if "?" in user or _HYPOTHESIS.search(user):
                continue
            if asked and not (asked & _words(user)):
                continue
            begin, later = _BEGIN.search(user), _LATER.search(user)
            applicable = (not asked or asked <= _words(user))
            if applicable and ((begin and later and begin.start() != later.start()) or
                               re.search(r"\b(?:до того как|после того как|раньше чем|позже чем)\b", user, re.I)):
                return _quote(user)
            if _CORRECTION.search(user) and asked:
                return None  # A later partial correction can invalidate the old sequence.
            if begin:
                start = (user, start[1] if start else None)
                if start[1] and (not asked or asked <= _words(start[0] + " " + start[1])):
                    return _quote(start[0], 51) + ", затем " + _quote(start[1], 51)
            elif later and start is None:
                start = (None, user)
        return None

    def lookup(self, question, speaker=None, *, current_state=False):
        wanted = _words(question)
        topics = wanted & set(_STEMS)
        candidates = []
        predicates = [(p, value) for p in _PREDICATES if (value := _assertion_status(question, p)) is not None]
        last_user_scope = set()
        for i, item in enumerate(self.lines()):
            words = _words(item.text)
            if item.speaker == "user" and "?" not in item.text:
                explicit = words & set(_STEMS)
                if explicit:
                    last_user_scope = explicit
                elif _CORRECTION.search(item.text):
                    words |= last_user_scope  # "Нет, была закрыта" can refer to the previous door.
            if (speaker and item.speaker != speaker) or "?" in item.text:
                continue
            if not current_state and any(_assertion_status(item.text, p) is not value for p, value in predicates):
                continue
            if item.speaker == "actor" and _ASSISTANT_ATTRIBUTION.search(item.text):
                continue
            if topics and not topics <= words:
                continue
            overlap = len(wanted & words)
            if not overlap and wanted:
                continue
            rank = (i, overlap) if current_state else (overlap, i)
            candidates.append((rank, item))
        return max(candidates, key=lambda v: v[0])[1] if candidates else None

    def recalled(self, text):
        """Return grounded explicit recall; leave open chat to dialogue generation."""
        year_query = bool(_YEAR_ASK.search(text))
        order_query = bool(not _SPEAKER.search(text) and not hypothetical(text) and _ORDER.search(text)
                           and ("?" in text or "что " in text.casefold()))
        pieces = []
        if year_query:
            year = self.latest_year(text)
            pieces.append(f"Вы в итоге назвали {year} год." if year else "Точной даты этого события не знаю.")
        if order_query:
            order = self.explicit_order(text)
            pieces.append(f"По вашему рассказу: {order}." if order else "Порядок событий из сказанного пока не следует.")
        if pieces:
            return " ".join(pieces)
        if _SPEAKER.search(text):
            who = self.lookup(text)
            if who is None:
                return "В этом разговоре такого утверждения не было."
            reported = _REPORTED.match(who.text) if who.speaker == "user" else None
            if reported:
                return f"По вашим словам, это сказал {reported.group(1).lower()}. Я это не подтверждал."
            return ("Это сказали вы: " if who.speaker == "user" else "Это сказал я: ") + _quote(who.text) + "."
        if _LOOKBACK.search(text):
            speaker = ("actor" if re.search(r"\b(?:вы|ты)\s+(?:сказал\w*|говорил\w*|назвал\w*)\b", text, re.I)
                       else "user")
            corrections = [u for u, _ in self.pairs if _CORRECTION.search(u)]
            if corrections and re.search(r"\b(?:исправил\w*|поправ\w*|изменилось)\b", text, re.I):
                return "Последняя поправка: " + _quote(corrections[-1]) + "."
            item = self.lookup(text, speaker, current_state=True)
            if item:
                head = "Вы сказали: " if item.speaker == "user" else "Я сказал: "
                return head + _quote(item.text) + "."
            return "В этом разговоре я такой детали не нахожу."
        return None

    def prior_for(self, text):
        """Most recent related user statement, including negative/corrected ones."""
        return self.lookup(text, "user", current_state=True)
