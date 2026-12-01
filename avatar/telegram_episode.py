"""One Telegram-native rehearsal. Player callbacks are not actor observations."""
from contextlib import suppress
from dataclasses import dataclass, field
import hmac
import re
import secrets
import time


PANEL_READY = "Щиток. Цепь разомкнута. Лампа не горит."
PANEL_CONTACT = "Щиток. Контакт щёлкнул. Лампа ещё не горит."
PANEL_COMPLETE = "Щиток. Сначала щелчок контакта, затем загорелась лампа."
ACTION = "Замкнуть цепь"
CONTACT, LAMP = "panel.contact", "panel.lamp"
LAMP_DELAY = 0.92
BUTTON_SECONDS = 5 * 60
REPLAY_SECONDS = 45
_BUTTON = re.compile(r"fb-panel:[A-Za-z0-9_-]{22}")
_DEFINITE_UPLOAD_FAILURES = {"Telegram HTTP 400.", "Telegram HTTP 403.", "Telegram HTTP 413."}


class PanelObserver:
    """Changes mode strictly after a contact followed by a lamp signal."""
    def __init__(self):
        self.mode = "cold"
        self.signals = {}

    def observe(self, signal, stamp):
        if signal not in (CONTACT, LAMP) or signal in self.signals:
            return False
        self.signals[signal] = stamp
        if signal == LAMP and CONTACT in self.signals and self.signals[CONTACT] < stamp:
            self.mode = "proof"
            return True
        return False


@dataclass(frozen=True)
class _Button:
    mid: int
    expires: float
    data: str = field(repr=False)


class PanelEpisode:
    """RAM-only state for the owner of one private Telegram session."""
    def __init__(self, api, stage, error, *, clock=time.monotonic, sleep=time.sleep, actor_take=None):
        self._api, self._stage, self._error = api, stage, error
        self._clock, self._sleep = clock, sleep
        self._actor_take = actor_take
        self.clear()

    def clear(self):
        self._button = None
        self._next_start = float("-inf")

    def _text(self, uid, line, **extra):
        return self._api.call("sendMessage", {"chat_id": uid, "text": line, **extra})

    def _take(self, uid, mode):
        try:
            if self._actor_take is None:
                self._api.upload("sendVideoNote", "video_note", self._stage.stocks[mode], "video/mp4", {"chat_id": uid})
            else:
                self._actor_take(uid,mode)
            return
        except OSError:
            pass
        except self._error as exc:
            if str(exc) not in _DEFINITE_UPLOAD_FAILURES:
                return  # Do not duplicate an upload after an ambiguous network failure.
        self._text(uid, self._stage.lines[mode]["text"])

    def _display(self, uid, mid, line):
        with suppress(self._error, OSError):
            self._api.call("editMessageText", {"chat_id": uid, "message_id": mid, "text": line,
                           "reply_markup": {"inline_keyboard": []}}, timeout=5)

    def _ack(self, qid, text=None):
        result = {"callback_query_id": qid}
        if text:
            result["text"] = text
        with suppress(self._error, OSError):
            self._api.call("answerCallbackQuery", result, timeout=4)

    def start(self, owner):
        now = self._clock()
        if self._button and now < self._button.expires:
            self._text(owner, "Щиток уже перед вами. Замкните цепь.")
            return False
        if now < self._next_start:
            self._text(owner, "Дайте щитку немного остыть. Потом снова /episode.")
            return False
        self._button = None
        self._next_start = now + REPLAY_SECONDS
        self._take(owner, "cold")
        data = "fb-panel:" + secrets.token_urlsafe(16)
        panel = self._text(owner, PANEL_READY, reply_markup={
            "inline_keyboard": [[{"text": ACTION, "callback_data": data}]],
        })
        if not isinstance(panel, dict) or type(mid := panel.get("message_id")) is not int or mid <= 0:
            return False
        self._button = _Button(mid, self._clock() + BUTTON_SECONDS, data)
        return True

    def callback(self, owner, query):
        if type(owner) is not int or owner <= 0 or not isinstance(query, dict):
            return False
        sender, origin, qid, data = (query.get(k) for k in ("from", "message", "id", "data"))
        if (not isinstance(sender, dict) or sender.get("is_bot") is not False
                or type(sender.get("id")) is not int or sender["id"] != owner
                or not isinstance(origin, dict) or not isinstance(qid, str) or not 1 <= len(qid) <= 128
                or not isinstance(data, str) or not _BUTTON.fullmatch(data)):
            return False
        chat, mid = origin.get("chat"), origin.get("message_id")
        if (not isinstance(chat, dict) or chat.get("type") != "private"
                or type(chat.get("id")) is not int or chat["id"] != owner or type(mid) is not int or mid <= 0):
            return False
        button = self._button
        if (button is None or self._clock() >= button.expires or mid != button.mid
                or not hmac.compare_digest(data, button.data)):
            self._ack(qid, "Кнопка больше не действует. Для новой сцены — /episode.")
            return False

        self._button = None   # Consume before any network or media I/O.
        self._ack(qid)
        actor = PanelObserver()
        contact_at = self._clock()
        actor.observe(CONTACT, contact_at)
        self._display(owner, mid, PANEL_CONTACT)
        remaining = contact_at + LAMP_DELAY - self._clock()
        if remaining > 0:
            self._sleep(remaining)
        if not actor.observe(LAMP, self._clock()):
            return False
        self._display(owner, mid, PANEL_COMPLETE)
        self._take(owner, actor.mode)
        return True
