"""One-shot, local decision model for the playable Godot experiment. No server."""
from __future__ import annotations

import base64
import json
import os
from pathlib import Path
import random
import subprocess
import sys
from tempfile import TemporaryDirectory
import time

try:
    from .lfm3_probe import parse_stdout, timings
except ImportError:
    from lfm3_probe import parse_stdout, timings


DEFAULT_EXE = Path(r"D:\local-ai\false-bottom-lfm3\b12774-vulkan\llama-completion.exe")
DEFAULT_MODEL = Path(r"D:\local-ai\false-bottom-qwen35\Qwen3.5-4B-Q4_K_M.gguf")
ANT = """Plan B's actions in a fictional district. Catch the active courier by contact.
There is no round clock; waiting alone cannot win. Use the public facts and your own observations.
Write up to five steps. A regular plan needs a useful next action if nobody appears during a watch.
Look at recent_steps: watch_complete and no sight means the post was checked and empty.
If a route was blocked, reconsider it; if a search was empty, choose whether another site is useful.
Choose sites and order yourself. A recent alarm or witness is evidence, not a command.
go reaches a site; watch goes there and scans once. here is current position; last is last known sighting.
To chase a visible carrier you may include pursue/carrier/sight. After losing sight, investigate with
go or watch at last or another known site. Do not use pursue for a place or after losing sight.
when: always can start now; sight can interrupt on visible active carrier; lost follows an actual sighting.
Example shape, unrelated district: {"goal":"search adjacent streets","steps":[
{"op":"watch","at":"bridge","when":"always"},{"op":"go","at":"gate","when":"always"},
{"op":"pursue","at":"carrier","when":"sight"}]}"""
CROWD = """You plan the reaction of ordinary residents in a fictional Godot district. Only the people
in witnesses actually noticed the event. Select who does what (one or two distinct people).
watch means pause and look; yield means move aside; leave means go away; ignore keeps the routine;
report means a short whisper about this event to B, and only a resident with can_report=true can do it.
Not everyone must react. Use personality and local context. Give different people different reactions
when appropriate. You don't know B's plan or the courier's private state. Return a short goal and steps
with op and by (exact witness ID)."""


def schema_for(packet: dict) -> dict:
    def step(fields):
        return {"type": "object", "additionalProperties": False, "required": list(fields), "properties": fields}

    if packet["role"] == "B":
        items = {"oneOf": [
            step({"op": {"enum": ["go", "watch"]}, "at": {"enum": ["here", "last", *packet["sites"]]},
                  "when": {"enum": ["always", "sight", "lost"]}}),
            step({"op": {"const": "pursue"}, "at": {"const": "carrier"}, "when": {"const": "sight"}}),
        ]}
        maximum = 5
    else:
        items = step({"op": {"enum": ["watch", "yield", "leave", "ignore", "report"]},
                      "by": {"enum": [w["id"] for w in packet["witnesses"]]}})
        maximum = 2
    return {"type": "object", "additionalProperties": False, "required": ["goal", "steps"], "properties": {
        "goal": {"type": "string", "maxLength": 42},
        "steps": {"type": "array", "minItems": 1, "maxItems": maximum, "items": items},
    }}


def model_plan(packet: dict, model: Path, exe: Path) -> dict:
    seed = random.SystemRandom().randrange(1, 2**31)
    instructions = ANT if packet["role"] == "B" else CROWD
    snapshot = json.dumps(packet, ensure_ascii=False, separators=(",", ":"))
    prompt = (f"<|im_start|>system\n{instructions}<|im_end|>\n<|im_start|>user\n"
              f"{snapshot}<|im_end|>\n<|im_start|>assistant\n<think>\n\n</think>\n\n")
    with TemporaryDirectory() as folder:
        text, schema = Path(folder, "input.txt"), Path(folder, "schema.json")
        text.write_text(prompt, encoding="utf-8")
        schema.write_text(json.dumps(schema_for(packet)), encoding="utf-8")
        args = [str(exe), "-m", str(model), "--offline", "--device",
                os.environ.get("FB_DECISION_DEVICE", "Vulkan0"), "-ngl", "all", "-c", "1536",
                "--no-conversation", "--no-display-prompt", "--perf", "--file", str(text),
                "--json-schema-file", str(schema), "--seed", str(seed), "--temp", "0.55",
                "--top-p", "0.92", "--repeat-penalty", "1", "-n", "180"]
        start = time.perf_counter()
        try:
            result = subprocess.run(args, capture_output=True, encoding="utf-8", errors="replace",
                                    timeout=28, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            if result.returncode:
                return {"error": "inference failed", "exit": result.returncode}
            plan = parse_stdout(result.stdout)
            if not isinstance(plan, dict):
                return {"error": "plan was not an object"}
            return {"plan": plan, "seed": seed, "wall_ms": round((time.perf_counter() - start) * 1000),
                    **timings(result.stderr)}
        except (OSError, ValueError, subprocess.TimeoutExpired) as exc:
            return {"error": type(exc).__name__}


if __name__ == "__main__":
    try:
        scene = json.loads(base64.b64decode(sys.argv[1], validate=True))
        model = Path(os.environ.get("FB_DECISION_MODEL", str(DEFAULT_MODEL))).resolve()
        exe = Path(os.environ.get("FB_DECISION_EXE", str(DEFAULT_EXE))).resolve()
        result = model_plan(scene, model, exe) if model.is_file() and exe.is_file() else {"error": "missing model/exe"}
    except (TypeError, ValueError, KeyError, IndexError) as exc:
        result = {"error": "worker input: " + type(exc).__name__}
    print(json.dumps(result, ensure_ascii=True))
