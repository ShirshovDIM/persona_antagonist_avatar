"""Opt-in listening pack. Telegram messages select a label, never a path or a TTS."""
from pathlib import Path


FILES = {"": "blind.ogg", "A": "A.ogg", "B": "B.ogg", "C": "C.ogg", "0": "current.ogg"}
HELP = "Пробы голоса: /voices — три дубля подряд, /voices A, B или C — один дубль, /voices 0 — прежний голос."


class VoiceSamples:
    def __init__(self, directory):
        self.directory = Path(directory).resolve(strict=True)
        if not self.directory.is_dir():
            raise ValueError("Expected a directory of prepared Telegram voice samples.")
        for label in FILES:
            self.file(label)

    def file(self, label):
        path = self.directory / FILES[label]
        # A malformed or accidentally linked pack must never cause upload of a different file.
        if path.is_symlink() or not path.is_file() or not 64 < path.stat().st_size <= 2_000_000:
            raise ValueError("Missing or invalid Telegram voice sample.")
        with path.open("rb") as stream:
            head = stream.read(96)
        if not head.startswith(b"OggS") or b"OpusHead" not in head:
            raise ValueError("Expected Ogg/Opus voice samples.")
        return path

    def send(self, api, dest, label):
        label = label.strip().upper()
        if label not in FILES:
            return api.call("sendMessage", {**dest, "text": HELP})
        try:
            sample = self.file(label)
        except (OSError, ValueError):
            return api.call("sendMessage", {**dest, "text": "Этот дубль сейчас недоступен."})
        caption = ("A → B → C. Одна реплика, три голоса. /voices 0 — нынешний."
                   if not label else ("Нынешний голос." if label == "0" else "Дубль " + label))
        return api.upload("sendVoice", "voice", sample, "audio/ogg", {**dest, "caption": caption})
