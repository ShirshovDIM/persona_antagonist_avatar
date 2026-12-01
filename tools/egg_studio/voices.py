"""Make the original, synthetic Kromka-B dialogue for the three Telegram takes; offline."""
import argparse
from pathlib import Path
import sys
import wave

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from avatar.qwen_voice import QwenVoice, select_config

LINES = {
    "tea": ("Отвернитесь.", "plain"),
    "minute": ("Минуту.", "plain"),
    "senior": ("Что я опять сделал?", "catch"),
    "wait": ("Как выйдете — разбудите.", "plain"),
}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("output", type=Path)
    args = p.parse_args()
    cfg = select_config("qwen")
    if cfg.actor_id != "kromka-b":
        raise SystemExit("This cut requires the approved synthetic actor Kromka-B.")
    args.output.mkdir(exist_ok=True, parents=True)
    actor = QwenVoice(cfg, timeout=270)
    try:
        for key, (line, state) in LINES.items():
            path = args.output / (key + ".wav")
            if not path.exists():
                actor.synthesize(line, path, state=state)
            with wave.open(str(path)) as w:
                print(key, round(w.getnframes()/w.getframerate(), 2), flush=True)
    finally:
        actor.close()


if __name__ == "__main__":
    main()
