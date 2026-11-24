"""SpeechKit v3 cadence hints for the actor; the screen line remains untouched."""
from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
import re
import unicodedata

_MAX_TEXT_CHARS = 250
_SPEEDS = {"cold": .98, "irony": 1.02, "proof": .99}
# In v3 the text field itself interprets TTS markup (including a stress +).
# Reject delimiters instead of stripping potentially meaningful spoken words.
_MARKUP_DELIMITERS = frozenset("[]<>*+&")
_LEAD_ACK = re.compile(
    r"^(?P<ack>Да|Ага|Ясно|Хорошо|Понял(?:а|и)?|Понимаю|Слышу|"
    r"Я понял(?:а)?|Понял вас)\. (?P<next>[А-ЯЁа-яё][А-ЯЁа-яё-]*)",
    re.IGNORECASE,
)
# Preserve proper names and acronym casing; only join recognizably ordinary
# sentence starters or a continuation already written in lowercase.
_JOIN_STARTERS = frozenset((
    "вот", "вы", "давайте", "дальше", "дело", "если", "здесь", "значит", "и",
    "мне", "мы", "надо", "они", "он", "она", "посмотрим", "потом",
    "продолжим", "речь", "сейчас", "сначала", "так", "там", "теперь", "тогда",
    "тут", "ты", "уточню", "хочу", "что", "это", "я",
))


class VoiceDeliveryError(RuntimeError):
    """Safe error for planning or when no provider error type is supplied."""


@dataclass(frozen=True, slots=True)
class VoicePlan:
    text: str
    speed: float

    def payload(self) -> dict:
        return {
            "text": self.text,
            "hints": [{"voice": "kirill"}, {"role": "strict"}, {"speed": self.speed}],
            "outputAudioSpec": {"containerAudio": {"containerAudioType": "MP3"}},
        }


def _join_ack(line):
    m = _LEAD_ACK.match(line)
    if m is None:
        return line
    word = m["next"]
    if (len(word) > 1 and word.isupper()) or (
        m.end() < len(line) and (line[m.end()].isalnum() or line[m.end()] == "_")
    ):
        return line
    if not (word.islower() or word.casefold() in _JOIN_STARTERS):
        return line
    return f"{m['ack']}, {word[0].lower()}{word[1:]}{line[m.end():]}"


def plan(text: str, *, mode: str = "cold") -> VoicePlan:
    """Plan one speakable plain-text utterance, without provider calls or writes."""
    if not isinstance(mode, str) or mode not in _SPEEDS:
        raise VoiceDeliveryError("Unknown acting mode for voice delivery.")
    if not isinstance(text, str) or len(text) > 4_096:
        raise VoiceDeliveryError("Voice delivery needs 1–250 speakable characters.")
    # Flatten visual layout for reading; content, quoted punctuation, and
    # lexical forms are preserved. Compatibility normalization is detection
    # only, not the text sent to the provider.
    line = " ".join(text.split())
    if not 1 <= len(line) <= _MAX_TEXT_CHARS or not any(ch.isalnum() for ch in line):
        raise VoiceDeliveryError("Voice delivery needs 1–250 speakable characters.")
    if (any(unicodedata.category(ch).startswith("C") for ch in line)
            or _MARKUP_DELIMITERS.intersection(unicodedata.normalize("NFKC", line))):
        raise VoiceDeliveryError("Voice delivery only accepts plain text, not speech markup.")
    return VoicePlan(_join_ack(line), _SPEEDS[mode])


def _production_error(transport, message):
    cls = getattr(transport, "SpeechKitError", VoiceDeliveryError)
    if not isinstance(cls, type) or not issubclass(cls, Exception):
        cls = VoiceDeliveryError
    return cls(message)


def synthesize(transport, key: str, text: str, destination, *, mode: str = "cold") -> None:
    """Submit one bounded request using the given key, then write the returned MP3."""
    try:
        speech = plan(text, mode=mode)
    except VoiceDeliveryError as exc:
        message = str(exc)
    else:
        message = None
    if message is not None:
        raise _production_error(transport, message) from None

    if (not isinstance(key, str) or not 1 <= len(key) <= 512 or not key.isascii()
            or not key.isprintable() or any(ch.isspace() for ch in key)):
        raise _production_error(transport, "The SpeechKit key is not available or has invalid format.") from None
    try:
        output = Path(destination)
    except (TypeError, ValueError):
        output = None
    if output is None or "\0" in str(output):
        raise _production_error(transport, "The speech output path is invalid.") from None

    body = json.dumps(speech.payload(), ensure_ascii=False).encode("utf-8")
    try:
        audio = transport._request_audio(body, key)
    except Exception:
        audio = None
    # Don't keep the underlying exception chained: transport errors can
    # contain headers, response content, or the local path in their context.
    if not isinstance(audio, bytes) or not audio:
        raise _production_error(transport, "SpeechKit synthesis failed; no audio was produced.") from None
    try:
        transport._write_mp3(output, audio)
    except Exception:
        pass
    else:
        return
    raise _production_error(transport, "Could not save the generated speech.") from None
