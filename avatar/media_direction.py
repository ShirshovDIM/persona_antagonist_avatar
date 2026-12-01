"""Choose the delivery format, not the content, for one private session.

The caller gives this selector the answer that would otherwise be sent as
text. A media selection is a reservation, not a promise: a failed service
attempt can safely fall back to that same answer as text.
"""
from __future__ import annotations

from collections import deque
import random
import re
import time
from typing import Callable, Literal, Protocol


Output = Literal["text", "voice", "circle"]
COOLDOWN_SECONDS = 90.0
WINDOW_SECONDS = 3600.0
AUTO_MEDIA_PER_HOUR = 4
AUTO_CIRCLES_PER_HOUR = 1
FIRST_MEDIA_PROBABILITY = .47
FIRST_CIRCLE_PROBABILITY = .11
MEDIA_PROBABILITY = .23
CIRCLE_PROBABILITY = .05
_MAX_VOICE_LENGTH = 235
_MAX_CIRCLE_LENGTH = 170


class _Guarded(Protocol):
    guard: str | None


_TEXT_REQUEST = re.compile(
    r"^\s*/text(?:@[A-Za-z0-9_]+)?(?:\s|$)|"
    r"\b(?:напиш(?:и|ите)|ответь(?:те)?|отвечай(?:те)?|можно(?:\s+ответ)?|"
    r"давай(?:те)?|предпочитаю)\s*,?\s+"
    r"(?:(?:мне|лучше|только|пожалуйста|это|дальше)\s*,?\s+){0,4}(?:текстом|письменно)\b|"
    r"\b(?:только|лучше)\s+(?:текст(?:ом)?|письменно)\b|"
    r"\bбез\s+(?:голосов(?:ых|ого|ых\s+сообщений)|кружк(?:ов|а)|озвучки|аудио)\b|"
    r"\bне\s+(?:шли(?:те)?|присылай(?:те)?|отправляй(?:те)?|надо|хочу)\s+"
    r"(?:мне\s+)?(?:голосов\w*|кружк\w*|аудио|видео)\b",
    re.IGNORECASE,
)
_STOP = re.compile(
    r"^\s*(?:/stop(?:@[A-Za-z0-9_]+)?(?:\s.*)?|"
    r"(?:пожалуйста,?\s+)?(?:стоп|хватит|прекрат(?:и|ите)|перестан(?:ь|ьте)|"
    r"оставь(?:те)?\s+меня\s+в\s+покое|не\s+отвечай(?:те)?(?:\s+мне)?))"
    r"\s*(?:пожалуйста)?[.!?…\s]*$",
    re.IGNORECASE,
)
_REFERENCE_QUESTION = re.compile(
    r"\b(?:какая\s+(?:сегодня\s+)?дата|какое\s+(?:сегодня\s+)?число|"
    r"какой\s+(?:(?:сегодня|сейчас)\s+)?(?:день\s+недели|месяц|год)|"
    r"какой\s+(?:сегодня|сейчас)\s+день|который\s+час|сколько\s+(?:сейчас\s+)?времени|"
    r"во\s+сколько|в\s+каком\s+году|дат[уаеи]\s+(?:рождения|выхода|публикации|релиза)|"
    r"перечисл(?:и|ите)|список|таблиц[ауе]|характеристик[аи]|справк[ауе]|"
    r"ссылк[ауи]|источник(?:и|ов)?|точн(?:ая|ую|ые|ое)\s+(?:дату?|число|значени\w*)|"
    r"(?:назов(?:и|ите)|привед(?:и|ите)|дай(?:те)?)\s+(?:(?:несколько|две|два|три|четыре|пять|"
    r"один|[0-9]+)\s+)?факт(?:а|ов|ы)?|(?:какие|каковы|известны)\s+(?:проверенные\s+)?факты|"
    r"что\s+известно\s+(?:наверняка|точно))\b",
    re.IGNORECASE,
)
_EXACT_ANSWER = re.compile(
    r"(?:https?://|www\.|[\r\n]|\x60|"
    r"(?<!\d)\d{1,2}[./-]\d{1,2}[./-]\d{2,4}(?!\d)|(?<!\d)\d{1,2}:\d{2}(?!\d)|"
    r"\b\d{1,2}\s+(?:января|февраля|марта|апреля|мая|июня|июля|августа|"
    r"сентября|октября|ноября|декабря)\b|\b(?:18|19|20|21)\d{2}\s+г(?:од\w*|\.)|"
    r"\b\d+(?:[,.]\d+)?\s?%)",
    re.IGNORECASE,
)
_SHORT_SOCIAL = re.compile(
    r"^(?:привет(?:ствую)?|здравствуй(?:те)?|добрый\s+(?:день|вечер)|доброе\s+утро|"
    r"спасибо(?:\s+большое)?|пожалуйста|понятно|согласен|согласна|хорошо|ок(?:ей)?|"
    r"да|нет|пока|до\s+свидания|что\s+ещ[её])[.!?…\s]*$",
    re.IGNORECASE,
)
_WORD = re.compile(r"[^\W\d_]{2,}", re.UNICODE)
_MANUAL = {"say": "voice", "voice": "voice", "circle": "circle"}


def wants_text(line: str) -> bool:
    """Recognize a delivery request, without inferring an emotional state."""
    return bool(_TEXT_REQUEST.search(line))


def _eligible(line: str, answer: str) -> bool:
    if (not line or line.startswith("/") or _SHORT_SOCIAL.fullmatch(line)
            or _REFERENCE_QUESTION.search(line) or _EXACT_ANSWER.search(answer)):
        return False
    if not 24 <= len(answer) <= _MAX_VOICE_LENGTH or len(_WORD.findall(answer)) < 4:
        return False
    words = len(_WORD.findall(line))
    return words >= 3 or (words >= 2 and "?" in line)


class MediaDirection:
    """In-memory picker for exactly one private conversation.

    State is bounded at four automatic attempts and one automatic video
    attempt over a rolling hour. Explicit media uses its own caller's
    limits, but resets the automatic cooldown. The picker holds no chat
    identifiers, incoming text, or answer history.
    """

    def __init__(self, *, clock: Callable[[], float] = time.monotonic,
                 rng: Callable[[], float] = random.random):
        self._clock = clock
        self._rng = rng
        self._auto_media: deque[float] = deque()
        self._auto_circles: deque[float] = deque()
        self.reset()

    def reset(self) -> None:
        self._auto_media.clear()
        self._auto_circles.clear()
        self._first_checked = False
        self._previous_media = False
        self._last_media_at: float | None = None

    def note_manual(self, output: str) -> None:
        """Reserve cooldown for explicit media routed outside choose()."""
        if output in _MANUAL:
            self._reserve(self._clock())

    def _reserve(self, now: float) -> None:
        self._last_media_at = now
        self._previous_media = True

    def _text(self) -> Output:
        self._previous_media = False
        return "text"

    def reserve_egg(self, *, enabled=True):
        """An authored visual beat is not random, but shares the normal automatic budgets."""
        now=self._clock()
        for q in (self._auto_media,self._auto_circles):
            while q and now-q[0]>=WINDOW_SECONDS:q.popleft()
        if (not enabled or self._previous_media or len(self._auto_circles)>=AUTO_CIRCLES_PER_HOUR
                or len(self._auto_media)>=AUTO_MEDIA_PER_HOUR
                or self._last_media_at is not None and now-self._last_media_at<COOLDOWN_SECONDS):
            self._text()
            return False
        self._auto_media.append(now);self._auto_circles.append(now);self._reserve(now)
        return True

    def choose(self, line: str, answer: str, choice: _Guarded | str | None = None, *,
               requested: str | None = None, kind: str = "dialogue",
               enabled: bool = True) -> Output:
        """Select text, voice or circle. Result always uses the supplied answer.

        choice may be the acting director's Choice or an explicit format.
        requested, when given, overrides a format passed as choice.
        enabled disables automatic media only, not explicit requests.
        """
        line, answer = line.strip(), answer.strip()
        request = requested if requested is not None else choice if isinstance(choice, str) else "auto"
        request = request.strip().lower()
        guard = getattr(choice, "guard", None)
        if (request == "text" or wants_text(line) or guard or not answer or _STOP.fullmatch(line)
                or kind not in {"dialogue", "info", "reference"}):
            return self._text()
        if request in _MANUAL:
            self.note_manual(request)
            return _MANUAL[request]
        if (request != "auto" or not enabled or kind != "dialogue" or self._previous_media
                or not _eligible(line, answer)):
            return self._text()

        now = self._clock()
        for queue in (self._auto_media, self._auto_circles):
            while queue and now - queue[0] >= WINDOW_SECONDS:
                queue.popleft()
        if (len(self._auto_media) >= AUTO_MEDIA_PER_HOUR or
                (self._last_media_at is not None and now - self._last_media_at < COOLDOWN_SECONDS)):
            return self._text()

        first = not self._first_checked
        self._first_checked = True
        roll = self._rng()
        threshold = FIRST_MEDIA_PROBABILITY if first else MEDIA_PROBABILITY
        circle_threshold = FIRST_CIRCLE_PROBABILITY if first else CIRCLE_PROBABILITY
        if not 0.0 <= roll < threshold:
            return self._text()
        output: Output = "voice"
        if (roll < circle_threshold and len(answer) <= _MAX_CIRCLE_LENGTH
                and len(self._auto_circles) < AUTO_CIRCLES_PER_HOUR):
            output = "circle"
            self._auto_circles.append(now)
        self._auto_media.append(now)
        self._reserve(now)
        return output
