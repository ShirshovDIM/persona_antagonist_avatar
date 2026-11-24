"""Paid, synthetic-only scene probes. Does not initialize a Telegram client."""
import time

from .dialogue_v2 import _infer, infer_flash
from .director import Choice
from .memory_v2 import Memory
from .speech_style import delivery
from .telegram_room import Binding
from .v3 import Stage
from .workplace import Workplace
from .yandex_flash import FlashError, FlashProvider


CASES = (
    ("Холодный ответ", "cold",
     (("Шаги в коридоре стихли. Дверь при этом не двигалась.", "Я понял."),),
     "Как это объяснить?"),
    ("Сухая ирония", "irony",
     (("В журнале две страницы без подписей.", "Две страницы. Принял."),),
     "Какая образцовая отчётность. Что думаешь?"),
    ("Поправка к показаниям", "proof",
     (("Сначала закрылась створка, потом погасло табло.", "Я записал порядок."),
      ("Поправка: табло погасло раньше створки.", "Записал поправку.")),
     "Что из этого следует, а что мы только додумываем?"),
)


def run_probe(v3, config, *, compare_local=False):
    binding = Binding(Workplace.load(), Stage(v3))
    flash = FlashProvider(config)
    passed = True
    input_tokens = output_tokens = usage_count = 0
    for label, style, history, line in CASES:
        engine = binding.engines[style]
        memory, choice = Memory(history), Choice(style, "синтетическая проба")
        print(f"\n{label}: {line}", flush=True)
        started = time.monotonic()
        try:
            answer = infer_flash(engine, flash, line, memory, choice, binding.catalog)
        except FlashError as exc:
            print(f"Flash: {exc}", flush=True)
            if str(exc) != "flash-answer-rejected":
                return 1  # Do not spend more attempts on a broken API or configuration.
            passed = False
        else:
            print(f"Flash ({time.monotonic()-started:.2f} c): {delivery(answer)}", flush=True)
        if (usage := flash.last_usage) is not None:
            input_tokens += usage.input_tokens
            output_tokens += usage.output_tokens
            usage_count += 1
        if compare_local:
            try:
                cfg = engine._model_config()
                if cfg is None:
                    raise engine.PersonaError
                started = time.monotonic()
                local = _infer(engine, cfg, line, memory, choice, binding.catalog)
                print(f"Локальная ({time.monotonic()-started:.2f} c): {delivery(local)}", flush=True)
            except engine.PersonaError:
                print("Локальная: недоступна или ответ не прошёл проверку.", flush=True)
    if usage_count == len(CASES):
        print(f"Токены Flash, вход/выход: {input_tokens}/{output_tokens}", flush=True)
    return 0 if passed else 1
