"""Offline admission gate for decision-authority traces, not a gameplay controller."""
from __future__ import annotations

import argparse
import json
from pathlib import Path


FORBIDDEN_CONTEXT = {
    "choices", "preferred", "candidate_actions", "ranked_actions", "recommended_plan",
    "hidden_player_pose", "mission_private", "other_brain_state",
}
EVENTS = {"request", "reply", "invalidate", "step_started"}


def _keys(value):
    if isinstance(value, dict):
        for key, child in value.items():
            yield key
            yield from _keys(child)
    elif isinstance(value, list):
        for child in value:
            yield from _keys(child)


def _handle(value):
    return isinstance(value, str) and bool(value.strip())


def _step(value):
    return (isinstance(value, dict) and set(value) == {"op", "target", "args"}
            and _handle(value["op"])
            and (value["target"] is None or _handle(value["target"]))
            and isinstance(value["args"], dict))


def audit(rows: list[dict], source: str = "live") -> dict:
    """Match independently observed step starts to unchanged replies for the same agent."""
    if source not in {"live", "fixture"}:
        raise ValueError("expected source must be live or fixture")
    latest, requests, active = {}, {}, {}
    started, errors = [], []
    for i, row in enumerate(rows, 1):
        def reject(message):
            errors.append(f"{i}: {message}")

        if not isinstance(row, dict) or not isinstance(row.get("event"), str) or row["event"] not in EVENTS:
            reject("unknown trace event")
            continue
        event, agent, key = row["event"], row.get("agent"), row.get("request_id")
        if not _handle(agent):
            reject("missing agent")
            continue
        if event == "invalidate":
            latest.pop(agent, None)
            active.pop(agent, None)
            continue
        if not _handle(key):
            reject("missing request id")
            continue
        if event == "request":
            context = row.get("context")
            if key in requests or not isinstance(context, dict):
                reject("duplicate request or invalid context")
                continue
            leaked = sorted(FORBIDDEN_CONTEXT.intersection(_keys(context)))
            if leaked:
                reject(f"forbidden model context fields: {', '.join(leaked)}")
                continue
            facts = context.get("facts")
            if (not isinstance(facts, list)
                    or not all(isinstance(fact, dict) and _handle(fact.get("id")) for fact in facts)):
                reject("invalid observation facts")
                continue
            latest[agent] = key
            requests[key] = (agent, {fact["id"] for fact in facts})
        elif event == "reply":
            plan, causes = row.get("steps"), row.get("causes")
            if latest.get(agent) != key:
                reject("stale reply or wrong agent")
                continue
            if row.get("source") != source or (agent in active and active[agent][0] == key):
                reject("wrong decision source or duplicate reply")
                continue
            if not isinstance(plan, list) or not 1 <= len(plan) <= 6 or not all(map(_step, plan)):
                reject("invalid plan")
                continue
            if (not isinstance(causes, list) or not causes
                    or not all(_handle(cause) and cause in requests[key][1] for cause in causes)):
                reject("plan cites an observation unavailable to the agent")
                continue
            active[agent] = (key, plan, 0)
        else:
            if agent not in active or active[agent][0] != key:
                reject("strategic step without current authorized plan")
                continue
            _, plan, index = active[agent]
            if index >= len(plan) or row.get("step") != plan[index]:
                reject("executor changed or reordered a planned step")
                continue
            started.append((agent, row["step"]))
            active[agent] = (key, plan, index + 1)
    return {"ok": not errors, "errors": errors, "started": started}


def audit_pair(left: list[dict], right: list[dict], *, experiment: str, source: str = "fixture") -> dict:
    """Replay a model substitution or test redaction under an unobserved world change."""
    a, b = audit(left, source), audit(right, source)
    errors = [*a["errors"], *b["errors"]]

    def inputs(rows):
        return [(row["agent"], row["context"]) for row in rows if row["event"] == "request"]

    if experiment not in {"model_substitution", "hidden_change"}:
        raise ValueError(f"unknown experiment: {experiment}")
    if not errors:
        if not inputs(left) or inputs(left) != inputs(right):
            errors.append("model inputs must be nonempty and identical in the replay pair")
        if not a["started"] or not b["started"]:
            errors.append("both sides must execute a strategic step")
        elif experiment == "model_substitution" and a["started"] == b["started"]:
            errors.append("changing the model plan did not change physical intents")
    return {"ok": not errors, "errors": errors}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("trace", type=Path, help="JSON array of decision and executor events")
    parser.add_argument("--source", choices=("live", "fixture"), default="live")
    args = parser.parse_args()
    try:
        rows = json.loads(args.trace.read_text(encoding="utf-8"))
        if not isinstance(rows, list) or not rows:
            raise ValueError("trace must be a nonempty JSON array")
        result = audit(rows, args.source)
    except (OSError, ValueError) as exc:
        parser.exit(2, f"{exc}\n")
    print(json.dumps(result, ensure_ascii=False))
    return int(not result["ok"])


if __name__ == "__main__":
    raise SystemExit(main())
