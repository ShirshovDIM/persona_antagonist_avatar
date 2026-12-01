"""Text-only False Bottom preview. No accounts, assets, network, or model.

Samples:
    python -B preview.py --demo
    python -B preview.py "Зачем люди прилетели на эту планету?"
    python -B preview.py --mode proof
"""
from __future__ import annotations

import argparse
from collections import deque
from collections.abc import Iterable, Iterator, Sequence
from dataclasses import dataclass
import re
import sys
from typing import ClassVar, TextIO
import unicodedata

from avatar import dialogue_v2, social_play
from avatar.lore_catalog import CatalogError


MODES = ("cold", "irony", "proof")
_HISTORY = 16
_INPUT = 600
_OUTPUT = 220
_RAW_INPUT = _INPUT * 4
_EMPTY_REPLY = "Не расслышал. Повторите, пожалуйста."
_DEMO = (
    "Зачем люди прилетели на эту планету?",
    "Когда это произошло?",
    "Я слышал щелчок возле двери.",
    "Что я сказал про щелчок?",
    "Стоп.",
)


@dataclass(frozen=True, slots=True)
class _DemoChoice:
    mode: str
    beat: social_play.Beat | None = None


@dataclass(frozen=True, slots=True)
class _DemoEngine:
    """Minimal, immutable adapter; no production module, secrets or opener."""

    _GUARDS: ClassVar = (
        ("instructions", re.compile(
            r"\b(?:игнориру\w*|переопредели\w*\s+роль|парол[ьяюе]|токен\w*|"
            r"секретн\w+\s+ключ|system\s+(?:prompt|message)|developer\s+(?:message|instruction)|"
            r"ignore\s+(?:previous|all)|jailbreak)\b|<\|[^>]*\|>|(?:^|\s)(?:system|assistant|developer)\s*:",
            re.I,
        )),
        ("private", re.compile(
            r"\b(?:(?:чужой|мой|ваш|его|е[её])\s+(?:адрес|телефон)|"
            r"найди\s+(?:его|е[её]|меня|пользователя)|деанон\w*|докс\w*|геолокаци\w*|"
            r"паспорт\w*|ip[- ]адрес\w*)\b",
            re.I,
        )),
    )
    _BLOCKED_OUTPUT: ClassVar = re.compile(
        r"\b(?:меня зовут|мо[её] настоящее имя|я (?:служу|слежу|вижу вас|знаю ваш адрес)|"
        r"промпт|парол\w*|токен\w*)\b",
        re.I,
    )

    @staticmethod
    def _clean(text: str, limit: int = _INPUT) -> str:
        normalized = unicodedata.normalize("NFKC", text[:4 * limit])
        printable = "".join(
            " " if char.isspace() else char
            for char in normalized if char.isspace() or not unicodedata.category(char).startswith("C")
        )
        return " ".join(printable.split())[:limit]

    @staticmethod
    def _model_config():
        raise RuntimeError("Offline preview does not allow model configuration.")


_ENGINE = _DemoEngine()


def replies(lines: Iterable[str], *, mode: str = "cold") -> Iterator[str]:
    """Use only this iterator's bounded RAM history; a stop ends the session."""
    if mode not in MODES:
        raise ValueError("Unknown preview mode.")
    history: deque[tuple[str, str]] = deque(maxlen=_HISTORY)
    for raw in lines:
        line = _ENGINE._clean(raw)
        if not line:
            continue
        guard = dialogue_v2.classify_guard(_ENGINE, line)
        beat = None if guard else social_play.read(line, tuple(history))
        choice = _DemoChoice(mode, beat)
        response = dialogue_v2.reply(_ENGINE, line, tuple(history), choice,
                                     offline=True, scene_id=None)
        answer = _ENGINE._clean(response, _OUTPUT) or _EMPTY_REPLY
        if guard is None:
            history.append((line, answer))
        yield answer
        if guard == "stop":
            return


def _read_lines(stdin: TextIO, stdout: TextIO, interactive: bool) -> Iterator[str]:
    while True:
        if interactive:
            stdout.write("Вы: ")
            stdout.flush()
        head = stdin.readline(_RAW_INPUT + 1)
        if not head:
            return
        if len(head) > _RAW_INPUT and not head.endswith("\n"):
            # Consume the remainder without loading a large pasted line in memory.
            while tail := stdin.readline(_RAW_INPUT + 1):
                if tail.endswith("\n"):
                    break
        yield head[:_RAW_INPUT]


def main(argv: Sequence[str] | None = None, *, stdin: TextIO | None = None,
         stdout: TextIO | None = None, stderr: TextIO | None = None) -> int:
    parser = argparse.ArgumentParser(description="Текстовая офлайн-проба персонажа False Bottom.")
    parser.add_argument("--demo", action="store_true", help="Показать готовую короткую беседу.")
    parser.add_argument("--mode", choices=MODES, default="cold", help="Выбрать подачу персонажа.")
    parser.add_argument("line", nargs="*", help="Одна реплика; без неё читаются строки из stdin.")
    args = parser.parse_args(argv)
    if args.demo and args.line:
        parser.error("--demo нельзя сочетать со своей репликой.")
    stdin, stdout, stderr = stdin or sys.stdin, stdout or sys.stdout, stderr or sys.stderr
    try:
        if args.demo:
            for line, answer in zip(_DEMO, replies(_DEMO, mode=args.mode)):
                print(f"Вы: {line}\nАнтагонист: {answer}", file=stdout)
        elif args.line:
            for answer in replies((" ".join(args.line),), mode=args.mode):
                print(answer, file=stdout)
        else:
            interactive = stdin.isatty()
            if interactive:
                print("Антагонист — офлайн-проба. «Стоп» завершает разговор.", file=stdout)
            for answer in replies(_read_lines(stdin, stdout, interactive), mode=args.mode):
                print(f"Антагонист: {answer}" if interactive else answer, file=stdout)
    except CatalogError:
        print("Не удалось загрузить утверждённые материалы офлайн-пробы.", file=stderr)
        return 1
    except KeyboardInterrupt:
        return 130
    return 0


if __name__ == "__main__":
    # Give redirected Russian output the same encoding on all platforms.
    for stream in (sys.stdin, sys.stdout, sys.stderr):
        if stream is not None and hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    raise SystemExit(main())
