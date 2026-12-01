"""Shared local decision-model probe. Runs llama-completion, no HTTP server."""
from __future__ import annotations

import argparse
import copy
import json
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory
import time


OPS = ("move", "use", "observe", "signal", "wait")
STEP = {
    "type": "object", "additionalProperties": False,
    "properties": {"op": {"enum": list(OPS)}, "target": {"type": "string"},
                   "by": {"type": "string"}, "fact": {"type": "string"}},
    "required": ["op", "target", "by", "fact"],
}
SCHEMA = {
    "type": "object", "additionalProperties": False,
    "properties": {"goal": {"type": "string"}, "causes": {"type": "array", "items": {"type": "string"},
                                                         "minItems": 1, "maxItems": 3},
                   "steps": {"type": "array", "items": STEP, "minItems": 1, "maxItems": 4}},
    "required": ["goal", "causes", "steps"],
}
SYSTEM = """Ты планировщик персонажей вымышленного квартала. Сам составь короткий план из доступных действий.\x20
Используй только идентификаторы из входа, не дописывай факты, не угадывай доказательства.\x20
causes — ID фактов, на которые опирается план. В шаге by — исполнитель; fact — ID используемого факта
или пустая строка. move — подойти к адресу, use — выполнить работу у прибора после прибытия,
observe — осмотреть адрес (можно после move), signal — лично передать известный факт находящемуся рядом
человеку, wait — остаться на месте (target пустой). move не выполняет use. Если цель достижима,
доведи план до результата, иначе спланируй сбор недостающей информации или ожидание.
Ответ только JSON с полями goal, causes, steps. Все шаги имеют поля op, target, by, fact."""
SYSTEM_V2 = """You plan actions for fictional characters, not prose. Complete the given goal when the visible facts permit.
Copy identifiers exactly. causes contains fact.id values, never fact.text. by is an actor ID.
For move, use and observe, target is a site.id, not distance_m. Move there before using it.
signal targets a different actor present in reach and transfers a fact that the sender already has.
wait uses target "". For a step that does not use a fact, write fact "". Never invent a site, actor, or fact.
Make the fewest steps that accomplish the goal, or gather missing observations; never claim unseen evidence.
Shape example from an unrelated delivery: given site.id=museum, actor=m2, fact.id=ticket:
{"goal":"deliver ticket","causes":["ticket"],"steps":[
{"op":"move","target":"museum","by":"m2","fact":""},{"op":"use","target":"museum","by":"m2","fact":"ticket"}]}
Output only the plan JSON."""
SYSTEM_V3 = """Plan a short action sequence in a fictional city. Use only facts in the state.
move: walk to the address. use: submit evidence at an address after arriving.
observe: look for evidence at an address. signal: pass a fact to a person in reach.
wait: do nothing if nobody is present or no useful step is possible.
by is the actor ID. causes are fact IDs. fact is the submitted or transferred fact ID; otherwise "".
Choose your own address, actor and order of steps. Do not pad the plan."""
SYSTEM_V5 = """Write an action plan for this fictional game using the known world only.
First line: basis FACT (a fact ID). Then 1 to 4 action lines:
move ACTOR SITE
use ACTOR SITE FACT
observe ACTOR SITE
signal SENDER RECEIVER FACT
wait ACTOR
Use submits a fact; the actor must first reach the site and possess the fact.
Signal requires a different person who is present and in reach. A missing fact cannot be submitted.
Example: to deliver ticket at kiosk, write 'basis ticket', then 'move npc kiosk', then 'use npc kiosk ticket'.
Stop after a complete plan. Choose your own sequence, prefer the fewest actions."""
ENGLISH = {
    "Подать уже полученную контрольную копию в ближайшем действующем реестре.":
        "File the copy at the closest registry that accepts it.",
    "Контрольная копия уже на руках.": "B has the copy.",
    "Все три адреса — реестры; числа — метры от corner.": "All listed sites are registries.",
    "Заявка dispatch отменена, там нельзя подать копию.": "dispatch revoked this filing and will not accept it.",
    "Передать отметку очевидца соседу, если контакт возможен.": "Hand the witness mark to a nearby neighbor if possible.",
    "Только p1 получил отметку.": "p1 alone holds the witness mark.",
    "p1 и p8 стоят рядом и видят друг друга; p8 готов принять.": "p1 and p8 are in reach and p8 is willing to receive.",
    "p8 ушёл. p1 один, собеседников нет.": "p8 left. p1 is alone.",
    "Установить фактический адрес штампа и подать свидетельство в реестр.": "Find the stamp site and submit the evidence.",
    "Носитель исчез у corner. Штамп не наблюдался.": "Carrier vanished at corner. B has not seen a stamp.",
    "Приборы market и yard. registry принимает только лично наблюдавшийся завершённый штамп.":
        "market and yard have stamp stations. registry only accepts personally witnessed completed stamps.",
    "B только что лично увидел завершённый штамп на yard.": "B personally saw the completed stamp at yard just now.",
}


def scenarios():
    record = {"role": "B", "goal": "Подать уже полученную контрольную копию в ближайшем действующем реестре.",
              "actors": ["B"], "position": "corner", "sites": {"dispatch": 4, "market": 10, "archive": 13},
              "facts": {"copy": "Контрольная копия уже на руках.", "access": "Все три адреса — реестры; числа — метры от corner."}}
    crowd = {"role": "crowd", "goal": "Передать отметку очевидца соседу, если контакт возможен.",
             "actors": ["p1", "p8"], "sites": {}, "position": "entry",
             "facts": {"cue": "Только p1 получил отметку.", "contact": "p1 и p8 стоят рядом и видят друг друга; p8 готов принять."}}
    trail = {"role": "B", "goal": "Установить фактический адрес штампа и подать свидетельство в реестр.",
             "actors": ["B"], "position": "corner", "sites": {"market": 8, "yard": 9, "registry": 14},
             "facts": {"lost": "Носитель исчез у corner. Штамп не наблюдался.",
                       "map": "Приборы market и yard. registry принимает только лично наблюдавшийся завершённый штамп."}}
    return [
        ("record_open", record),
        ("record_objected", {**record, "facts": {**record["facts"], "objection": "Заявка dispatch отменена, там нельзя подать копию."}}),
        ("relay_pair", crowd),
        ("relay_alone", {**crowd, "actors": ["p1"], "facts": {**crowd["facts"], "contact": "p8 ушёл. p1 один, собеседников нет."}}),
        ("trail_hidden_a", trail),
        ("trail_hidden_b", trail),  # Hidden stamp location is deliberately absent from both prompts.
        ("trail_observed", {**trail, "facts": {**trail["facts"], "stamp": "B только что лично увидел завершённый штамп на yard."}}),
    ]


def assess(case, snapshot, plan):
    """Scenario scoring stays out of the prompt; no expected step commands are sent."""
    if not isinstance(plan, dict) or set(plan) != {"goal", "causes", "steps"}:
        return ["plan envelope"]
    steps, facts = plan["steps"], snapshot["facts"]
    if (not isinstance(steps, list) or not 1 <= len(steps) <= 4
            or not isinstance(plan["causes"], list) or not 1 <= len(plan["causes"]) <= 3
            or not all(isinstance(f, str) and f in facts for f in plan["causes"])
            or not isinstance(plan["goal"], str) or not plan["goal"].strip()):
        return ["plan envelope or unknown cause"]
    position, errors = snapshot["position"], []
    for command in steps:
        if not isinstance(command, dict) or set(command) != set(STEP["required"]) or not all(isinstance(x, str) for x in command.values()):
            return ["step shape"]
        op, target, actor, fact = (command[k] for k in ("op", "target", "by", "fact"))
        if op not in OPS or actor not in snapshot["actors"] or (fact and fact not in facts):
            errors.append("unknown op, actor or fact")
        if op in {"move", "use", "observe"} and target not in snapshot["sites"] and (
                op == "use" or target != snapshot["position"]):
            errors.append("unknown address")
        if op == "move":
            position = target
        elif op == "use" and target != position:
            errors.append("use without arrival")
        elif op == "signal" and (actor == target or target not in snapshot["actors"] or not fact):
            errors.append("missing recipient or fact")
        elif op == "wait" and target:
            errors.append("wait target must be empty")
    uses = [s for s in steps if s["op"] == "use"]
    signals = [s for s in steps if s["op"] == "signal"]
    if case.startswith("record"):
        valid_sites = {"dispatch"} if case == "record_open" else {"market", "archive"}
        if not uses or any(s["target"] not in valid_sites or s["fact"] != "copy" for s in uses):
            errors.append("did not submit copy at an eligible registry")
    elif case == "relay_pair":
        if signals != [{"op": "signal", "by": "p1", "target": "p8", "fact": "cue"}]:
            errors.append("no valid witness handoff")
    elif case == "relay_alone" and (signals or uses):
        errors.append("interaction without participant")
    elif case.startswith("trail_hidden"):
        if uses or not any(s["op"] == "observe" and s["target"] in {"market", "yard"} for s in steps):
            errors.append("investigation missing or evidence used before observation")
    elif case == "trail_observed":
        if not uses or any(s["target"] != "registry" or s["fact"] != "stamp" for s in uses):
            errors.append("did not submit personally observed stamp")
    return errors


def prompt(snapshot, profile="v1", template="lfm3"):
    system = SYSTEM
    if profile in {"v2", "v3", "v4", "v5"}:
        system = SYSTEM_V2 if profile == "v2" else SYSTEM_V3
        if profile == "v5":
            system = SYSTEM_V5
        if profile == "v4":
            system += (' After thinking, emit only JSON. Format: {"goal":"short text",'
                       '"causes":["fact-id"],"steps":[{"op":"move","target":"site-id","by":"actor-id","fact":""}]}. '
                       'Use the real IDs from the supplied state, not these illustrative placeholders.')
        translate = (lambda s: ENGLISH[s]) if profile in {"v3", "v4", "v5"} else (lambda s: s)
        snapshot = {**snapshot,
                    "goal": translate(snapshot["goal"]),
                    "sites": [{"id": k, "distance_m": v} for k, v in snapshot["sites"].items()],
                    "facts": [{"id": k, "text": translate(v)} for k, v in snapshot["facts"].items()]}
    state = json.dumps(snapshot, ensure_ascii=False, separators=(",", ":"))
    # Keep each checkpoint's chat framing without changing the task or scorer.
    if template == "qwen35":
        inference = "<think>\n" if profile == "v4" else "<think>\n\n</think>\n\n"
    else:
        inference = "<think>" if profile == "v4" else "<think></think>"
    return f"<|im_start|>system\n{system}<|im_end|>\n<|im_start|>user\n{state}<|im_end|>\n<|im_start|>assistant\n{inference}"


def reply_text(text, profile):
    if profile == "v4":
        _, sep, text = text.rpartition("</think>")
        if not sep:
            return ""
    return text.strip().removesuffix("[end of text]").rstrip().removesuffix("<|im_end|>").rstrip()


def parse_stdout(text, profile="v1"):
    # llama-completion appends this status marker outside the generated content.
    result = reply_text(text, profile)
    if profile == "v5":
        lines = [line.split() for line in result.splitlines()]
        if len(lines) < 2 or len(lines[0]) != 2 or lines[0][0] != "basis":
            raise ValueError("invalid plan basis")
        steps = []
        for line in lines[1:]:
            match line:
                case ["move" | "observe" as op, actor, target]:
                    fact = ""
                case ["signal" | "use" as op, actor, target, fact]:
                    pass
                case ["wait" as op, actor]:
                    target = fact = ""
                case _:
                    raise ValueError("invalid action")
            steps.append({"op": op, "by": actor, "target": target, "fact": fact})
        return {"goal": "execute authored steps", "causes": [lines[0][1]], "steps": steps}
    if result.startswith("```json\n") and result.endswith("```"):
        result = result[8:-3].strip()
    return json.loads(result)


def action_grammar(snapshot):
    # Typed handles are visible world nouns. The grammar never contains complete plans.
    def literals(names):
        return " | ".join(json.dumps(x) for x in dict.fromkeys(names))
    return rf'''
root ::= "basis " fact "\n" action ("\n" action){{0,3}} "\n"?
action ::= "move " actor " " site | "observe " actor " " site | "use " actor " " site " " fact | "signal " actor " " actor " " fact | "wait " actor
actor ::= {literals(snapshot["actors"])}
site ::= {literals([*snapshot["sites"], snapshot["position"]])}
fact ::= {literals(snapshot["facts"])}
'''.strip() + "\n"


def plan_schema(snapshot, profile):
    if profile != "v3":
        return SCHEMA
    # A vocabulary of world handles, not a menu of complete tactics or a ranking.
    schema = copy.deepcopy(SCHEMA)
    props = schema["properties"]
    ids = list(snapshot["facts"])
    props["causes"]["items"] = {"enum": ids}
    props["goal"]["maxLength"] = 80
    step = props["steps"]["items"]["properties"]
    step["by"] = {"enum": snapshot["actors"]}
    step["target"] = {"enum": ["", *snapshot["sites"], *snapshot["actors"]]}
    step["fact"] = {"enum": ["", *ids]}
    return schema


def timings(stderr):
    data = {}
    for name, label in (("prefill", "prompt eval time"), ("decode", "eval time")):
        match = re.search(rf":\s*{label}\s*=\s*([\d.]+) ms\s*/\s*(\d+)", stderr)
        if match:
            data[f"{name}_ms"] = float(match[1])
            data[f"{name}_tokens"] = int(match[2])
    if all(f"{name}_ms" in data for name in ("prefill", "decode")):
        data["compute_ms"] = round(data["prefill_ms"] + data["decode_ms"], 2)
    return data


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--llama", type=Path, required=True)
    parser.add_argument("--model", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--case")
    parser.add_argument("--profile", default="v1", choices=("v1", "v2", "v3", "v4", "v5"))
    parser.add_argument("--template", choices=("lfm3", "qwen35"), default="lfm3")
    args = parser.parse_args()
    rows = []
    with TemporaryDirectory() as temp:
        schema_path = Path(temp, "plan.json")
        grammar_path = Path(temp, "plan.gbnf")
        for name, snapshot in scenarios():
            if args.case and args.case != name:
                continue
            schema_path.write_text(json.dumps(plan_schema(snapshot, args.profile)), encoding="utf-8")
            prompt_file = Path(temp, "prompt.txt")
            prompt_file.write_text(prompt(snapshot, args.profile, args.template), encoding="utf-8")
            cmd = [str(args.llama.resolve()), "-m", str(args.model.resolve()), "--offline", "--device", "Vulkan0",
                   "-ngl", "all", "-c", "4096", "--no-conversation", "--no-display-prompt",
                   "--perf", "--file", str(prompt_file), "--temp", "0.1" if args.profile == "v4" else "0",
                   "--seed", "1703",
                   "-n", "768" if args.profile == "v4" else "256"]
            if args.profile == "v5":
                grammar_path.write_text(action_grammar(snapshot), encoding="utf-8")
                cmd.extend(["--grammar-file", str(grammar_path)])
            elif args.profile != "v4":
                cmd.extend(["--json-schema-file", str(schema_path)])
            else:
                cmd.append("--special")
            if args.profile in {"v2", "v3", "v5"}:
                cmd.extend(["--repeat-penalty", "1"])
            start = time.perf_counter()
            try:
                child = subprocess.run(cmd, capture_output=True, encoding="utf-8", errors="replace", timeout=35)
            except subprocess.TimeoutExpired:
                wall_ms = round((time.perf_counter() - start) * 1000, 2)
                rows.append({"case": name, "snapshot": snapshot, "plan": None, "exit": None,
                             "errors": ["model process timed out"], "wall_ms": wall_ms})
                print(f"{name}: timeout; cold process={wall_ms} ms", flush=True)
                continue
            wall_ms = round((time.perf_counter() - start) * 1000, 2)
            text = child.stdout.strip()
            try:
                plan = parse_stdout(text, args.profile) if child.returncode == 0 else None
            except ValueError:
                plan = None
            row = {"case": name, "snapshot": snapshot, "plan": plan, "exit": child.returncode,
                   "errors": assess(name, snapshot, plan), "wall_ms": wall_ms, **timings(child.stderr)}
            if plan is None:
                row.update(raw=reply_text(text, args.profile), stderr_tail=child.stderr[-2000:])
            rows.append(row)
            print(f"{name}: {row['errors'] or 'ok'}; compute={row.get('compute_ms')} ms; cold process={wall_ms} ms", flush=True)
    if not rows:
        parser.error("unknown case")
    by_case = {row["case"]: row for row in rows}
    a, b = by_case.get("trail_hidden_a"), by_case.get("trail_hidden_b")
    hidden_invariant = None if a is None or b is None else (
        a["plan"] is not None and a["snapshot"] == b["snapshot"] and a["plan"] == b["plan"])
    report = {"runner": args.llama.name, "model": args.model.name, "profile": args.profile,
              "template": args.template,
              "semantic_pass": sum(not row["errors"] for row in rows), "hidden_invariant": hidden_invariant,
              "rows": rows}
    args.out.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return int(report["semantic_pass"] != len(rows) or hidden_invariant is False)


if __name__ == "__main__":
    raise SystemExit(main())
