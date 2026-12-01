"""Summarize the frozen Godot factorial. The results never alter the game or seed selection."""

from __future__ import annotations

import argparse
from collections import Counter
import hashlib
import itertools
import json
from pathlib import Path
import statistics


PROFILES = ("cold", "irony", "proof")
MISSIONS = ("record", "witness", "relay")
EXTENDED_MISSIONS = MISSIONS + ("capture", "trail")
EXTENDED_FROM = 5
POLICIES = ("direct", "adaptive", "careful")
FIRST_HOLDOUT = (18211, 27361, 48809, 60077)
DEV_SEEDS = (1703, 3917)
COUNTS = ("antagonist", "player", "draw", "timeout")
BATCHES = ("development", "eval", "confirm", "final-all")


def evaluation_seeds(version: int) -> tuple[int, ...]:
    if version < 1:
        raise ValueError("Evaluation version must be positive")
    prefix = FIRST_HOLDOUT if version == 1 else ()
    steps = range(1, (6 if version == 1 else 10) + 1)
    seeds = prefix + tuple(
        int.from_bytes(hashlib.sha256(f"false-bottom/confirm-v{version}/{i}".encode()).digest()[:4], "big") & 0x7fffffff
        for i in steps
    )
    if len(set(seeds)) != 10 or set(seeds).intersection(DEV_SEEDS):
        raise ValueError("Unexpected seed collision; log this version without running it")
    return seeds


def counts(rows) -> dict:
    to = Counter(row["status"] for row in rows)
    n = sum(to.values())
    return {"trials": n, **{key: to[key] for key in COUNTS},
            "antagonist_rate": to["antagonist"] / n if n else None}


def cell(row: dict) -> tuple:
    return row["seed"], row["profile"], row["mission"], row["policy"]


def unrecovered(row: dict) -> list[str]:
    return [role for role, data in row.get("motion_completion", {}).items() if data["unrecovered_stuck"]]


def has_player_win(row: dict) -> bool:
    return (
        row["status"] == "player" and not row["integrity"] and not unrecovered(row)
        and bool(row["physical_uses"])
        and sum(e["kind"] == "outcome" and e.get("winner") == "player" for e in row["observed"]) == 1
    )


def gate(rows: list[dict], seeds: tuple[int, ...], missions: tuple[str, ...] = MISSIONS) -> dict:
    """Balance, physical availability, and completion are independent gates."""
    total = counts(rows)
    profiles = {p: counts(row for row in rows if row["profile"] == p) for p in PROFILES}
    player_pairs = {p: {m: sum(has_player_win(r) for r in rows if r["profile"] == p and r["mission"] == m)
                      for m in missions} for p in PROFILES}
    player_seeds = {s: sum(has_player_win(r) for r in rows if r["seed"] == s) for s in seeds}
    timeouts = [{"cell": cell(r), "reason": r["reason"]} for r in rows if r["status"] == "timeout"]
    stuck = [{"cell": cell(r), "roles": unrecovered(r), "motion": r["motion_completion"]}
             for r in rows if unrecovered(r)]
    unchecked_motion = sum(set(r.get("motion_completion", {})) != {"player", "antagonist"} for r in rows)
    colliders_absent = sum(not r.get("native_city_physics", False) for r in rows)
    threshold_min = (3 * total["trials"] + 9) // 10
    threshold_max = total["trials"] // 2
    profile_balance = all(p["trials"] > 0 and p["antagonist"] * 10 >= 3 * p["trials"] for p in profiles.values())
    total_balance = total["trials"] > 0 and threshold_min <= total["antagonist"] <= threshold_max
    player_access = all(n > 0 for pairs in player_pairs.values() for n in pairs.values()) and all(player_seeds.values())
    complete_motion = not (timeouts or stuck or unchecked_motion)
    pursuit = None
    if "capture" in missions:
        pursuit = {
            "authentic_catches": _pursuit_wins(rows, "capture", "player_caught", "caught", "observer_caught_verified"),
            "authentic_filings": _pursuit_wins(rows, "trail", "trail_filed", "filed", "observer_filing_verified"),
            "routes_escaped": sum(r["mission"] == "capture" and r["reason"] == "player_escaped" and has_player_win(r) for r in rows),
            "stamps_delivered": sum(r["mission"] == "trail" and r["reason"] == "trail_delivered" and has_player_win(r) for r in rows),
        }
    pursuit_ok = pursuit is None or all(pursuit.values())
    return {"min_b": threshold_min, "max_b": threshold_max, "total_balance": total_balance,
            "profile_balance": profile_balance, "player_access": player_access, "completion_ok": complete_motion,
            "timeouts": timeouts, "unrecovered_stuck": stuck, "unchecked_motion_trials": unchecked_motion,
            "native_city_ok": colliders_absent == 0, "non_native_city_trials": colliders_absent,
            "player_wins_by_pair": player_pairs, "player_wins_by_seed": player_seeds,
            "pursuit": pursuit, "pursuit_ok": pursuit_ok,
            "passes": total_balance and profile_balance and player_access and complete_motion and colliders_absent == 0 and pursuit_ok}


def _pursuit_wins(rows: list[dict], mission: str, reason: str, event: str, proof: str) -> int:
    return sum(r["mission"] == mission and r["status"] == "antagonist" and r["reason"] == reason and not r["integrity"]
               and any(e["kind"] == "pursuit" and e.get("event") == event and e.get(proof) is True for e in r["observed"])
               for r in rows)


def summarize(path_list: list[Path], required_batch: str, version: int = 1) -> dict:
    trials = []
    seen = set()
    mode = None
    fingerprints: set[str] = set()
    missions = EXTENDED_MISSIONS if version >= EXTENDED_FROM else MISSIONS
    for path in path_list:
        report = json.loads(path.read_text(encoding="utf-8"))
        source = report["batch"]
        allowed_reports = {"development", "eval"} if required_batch == "final-all" else {
            "development" if required_batch == "development" else "eval"}
        if report["kind"] != "contest-preregistration-1" or source not in allowed_reports:
            raise ValueError(f"Wrong protocol/batch: {path}")
        if source == "eval" and report.get("eval_version") != version:
            raise ValueError(f"Wrong evaluation version: {path}")
        if version >= EXTENDED_FROM and (report.get("eval_version") != version or tuple(report.get("missions", ())) != missions):
            raise ValueError(f"Extended report must use its own frozen version and all five missions: {path}")
        if mode is not None and report["mode"] != mode:
            raise ValueError("Live and offline cannot be mixed")
        mode = report["mode"]
        fingerprints.add(report.get("fingerprint", ""))
        legal_source = DEV_SEEDS if source == "development" else evaluation_seeds(version)
        if any(s not in legal_source for s in report["seeds"]):
            raise ValueError(f"Seed from an unrelated run: {path}")
        for row in report["trials"]:
            key = cell(row)
            if key in seen:
                raise ValueError(f"Duplicate trial: {key}")
            if row["mode"] != mode or row["status"] not in COUNTS or row["seed"] not in report["seeds"]:
                raise ValueError(f"Wrong trial mode/seed/outcome: {key}")
            seen.add(key)
            trials.append(row)

    evaluation = evaluation_seeds(version)
    legal_seeds = {"development": DEV_SEEDS, "eval": evaluation[:4], "confirm": evaluation,
                   "final-all": DEV_SEEDS + evaluation}[required_batch]
    allowed = set(itertools.product(legal_seeds, PROFILES, missions, POLICIES))
    if seen - allowed:
        raise ValueError(f"Unregistered combinations: {sorted(seen - allowed)}")
    if not trials:
        raise ValueError("No trials")
    if len(fingerprints) != 1:
        raise ValueError("Reports are not from the same gameplay and harness version")
    fingerprint = next(iter(fingerprints))
    complete = not (allowed - seen)
    acceptance = required_batch != "development"
    if acceptance and len(fingerprint) != 64:
        raise ValueError("Acceptance requires a frozen same-version source fingerprint")
    if acceptance and (mode != "offline" or not complete):
        raise ValueError(f"Acceptance requires the full offline factorial; missing {len(allowed - seen)}")

    evidence_failures = [{"cell": cell(r), "errors": r["integrity"]} for r in trials if r["integrity"]]
    observed_seeds = tuple(s for s in legal_seeds if any(t["seed"] == s for t in trials))
    gates = gate(trials, observed_seeds, missions)
    primary = None
    if required_batch in {"confirm", "final-all"}:
        first = [r for r in trials if r["seed"] in evaluation[:4]]
        primary = {"total": counts(first), "gates": gate(first, evaluation[:4], missions)}
    extra_confirmation = gate([r for r in trials if r["seed"] in evaluation], evaluation, missions) if required_batch == "final-all" else None

    # Expanded game cannot make up for a failed original three-mission corpus.
    legacy = {}
    if version >= EXTENDED_FROM:
        legacy_rows = [r for r in trials if r["mission"] in MISSIONS]
        legacy["this_batch"] = {"total": counts(legacy_rows), "gates": gate(legacy_rows, observed_seeds)}
        if required_batch in {"confirm", "final-all"}:
            legacy_first = [r for r in legacy_rows if r["seed"] in evaluation[:4]]
            legacy["primary"] = {"total": counts(legacy_first), "gates": gate(legacy_first, evaluation[:4])}
        if required_batch == "final-all":
            legacy_holdout = [r for r in legacy_rows if r["seed"] in evaluation]
            legacy["ten_maps"] = {"total": counts(legacy_holdout), "gates": gate(legacy_holdout, evaluation)}
    threshold = (acceptance and complete and not evidence_failures and gates["passes"]
                 and (primary is None or primary["gates"]["passes"])
                 and (extra_confirmation is None or extra_confirmation["passes"])
                 and all(part["gates"]["passes"] for part in legacy.values()))

    proactive = actual_work = effective_counter = 0
    for row in trials:
        first_use = min((e["frame"] for e in row["physical_uses"]), default=row["frames"] + 1)
        proactive += any(e["physics_frame"] < first_use and (
            e["kind"] == "ant_plan" or e["kind"] == "pursuit" and e.get("event") == "plan") for e in row["observed"])
        actual_work += any(e["kind"] == "ant_work" or e.get("observer_caught_verified") or e.get("observer_filing_verified")
                           for e in row["observed"])
        effective_counter += any(
            e["kind"] == "objection" and any(
                p["kind"] == "ant_plan" and p["stage"] == e["stage"]
                and p["target"] != e["target"] and 0 <= p["physics_frame"] - e["physics_frame"] <= 30
                for p in row["observed"][i + 1:]
            ) for i, e in enumerate(row["observed"])
        )
    return {
        "batch": required_batch, "mode": mode, "complete": complete, "eval_version": version if acceptance else None,
        "fingerprint": fingerprint or None,
        "eligible": acceptance and complete and not evidence_failures and gates["native_city_ok"],
        "meets_threshold": threshold, "total": counts(trials), "gates": gates, "primary": primary, "legacy": legacy,
        "ten_map_gate": extra_confirmation,
        "profiles": {key: counts(row for row in trials if row["profile"] == key) for key in PROFILES},
        "missions": {key: counts(row for row in trials if row["mission"] == key) for key in missions},
        "policies": {key: counts(row for row in trials if row["policy"] == key) for key in POLICIES},
        "seeds": {key: counts(row for row in trials if row["seed"] == key) for key in observed_seeds},
        "outcome_reasons": dict(Counter(row["reason"] for row in trials)),
        "integrity_failures": evidence_failures,
        "player_motion_median_m": statistics.median(row["player_meters"] for row in trials),
        "proactive_trials": proactive, "trials_with_ant_work": actual_work,
        "witnessed_irony_receipts": sum(
            event["kind"] == "ant_work" and bool(event.get("observer_audience"))
            and event["observer_audience_age"] <= 0.42
            for row in trials for event in row["observed"]
        ) if fingerprint else None,
        "two_phase_receipts": sum(
            not row["integrity"] and event["kind"] == "ant_work"
            and len(event.get("observer_operation_phases", [])) == 2
            and all(event["observer_operation_phases"])
            for row in trials for event in row["observed"]
        ),
        "cold_verified_seals": sum(
            not row["integrity"] and row["profile"] == "cold" and event["kind"] == "ant_work"
            and event["stage"] == 1 and bool(event.get("numbered_stub"))
            for row in trials for event in row["observed"]
        ),
        "proof_verified_comparisons": sum(
            not row["integrity"] and row["profile"] == "proof" and event["kind"] == "ant_work"
            and event["stage"] == 1 and bool(event.get("source_mark")) and event["target"] != event["source_mark"]
            for row in trials for event in row["observed"]
        ),
        "player_independent_submissions": sum(has_player_win(row) and row["reason"] == "original_countersigned" for row in trials),
        "numbered_tag_observations": sum(
            not row["integrity"] and event.get("observer_numbered_verified") is True
            for row in trials for event in row["observed"]
        ),
        "numbered_tag_captures": sum(
            not row["integrity"] and event.get("observer_caught_verified") is True and "observer_numbered_frame" in event
            for row in trials for event in row["observed"]
        ),
        "trials_with_player_choice": sum(bool(row["offered_alternative"]) for row in trials),
        "trials_with_counter_input": sum(row["counter_attempts"] > 0 for row in trials),
        "trials_with_accepted_counter": sum(any(e["kind"] == "objection" for e in row["observed"]) for row in trials),
        "trials_with_effective_counter": effective_counter,
        "trials_with_physical_replan": sum(row["replans"] > 0 for row in trials),
    }


def as_markdown(result: dict) -> str:
    batch = {"development": "Отладочная батарея", "eval": "Независимая приёмка, первые 4 карты",
             "confirm": "Выверка после фиксации, 10 карт", "final-all": "Сводка финальной сборки (development + выверка)"}[result["batch"]]
    state = lambda passed: "да" if passed else "нет"
    text = [
        f"# {batch} · физический исход миссий",
        "",
        f"Режим: **{result['mode']}**. Протокол: [contest-trial-protocol.md](../docs/contest-trial-protocol.md).",
        "",
        "| Срез | N | B | Игрок | Ничья | Таймаут | Доля B |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    for label, row in [
        ("Итого", result["total"]),
        *((f"Профиль: {key}", row) for key, row in result["profiles"].items()),
        *((f"Миссия: {key}", row) for key, row in result["missions"].items()),
        *((f"Политика: {key}", row) for key, row in result["policies"].items()),
        *((f"Карта: {key}", row) for key, row in result["seeds"].items()),
    ]:
        fraction = "—" if row["antagonist_rate"] is None else f"{row['antagonist_rate']:.1%}"
        text.append("| " + " | ".join([label, str(row["trials"]), *[str(row[key]) for key in COUNTS], fraction]) + " |")
    gate_data = result["gates"]
    text.extend([
        "", "### Независимые проверки", "",
        f"- Общий диапазон {gate_data['min_b']}–{gate_data['max_b']} побед B: **{state(gate_data['total_balance'])}**; "
        f"не менее 30% B в каждом профиле: **{state(gate_data['profile_balance'])}**.",
        "- Физические победы игрока (" + " / ".join(result["missions"]) + "): "
        + "; ".join(f"{p} {' / '.join(str(n) for n in pairs.values())}" for p, pairs in gate_data["player_wins_by_pair"].items()) + ".",
        "- Физические победы игрока по картам: "
        + "; ".join(f"{s}: {n}" for s, n in gate_data["player_wins_by_seed"].items()) + ".",
        f"- Каждая пара профиль × миссия и каждая карта проходимы: **{state(gate_data['player_access'])}**.",
        f"- Таймауты: **{len(gate_data['timeouts'])}**; незавершённые застревания тела: **{len(gate_data['unrecovered_stuck'])}**; "
        f"без наблюдения движения: {gate_data['unchecked_motion_trials']}; без полного города/коллизий: {gate_data['non_native_city_trials']}.",
        f"- Медиана фактического пути игрока: {result['player_motion_median_m']:.1f} м.",
        f"- План B до первого E: {result['proactive_trials']}; достигнутые физические действия B: {result['trials_with_ant_work']}.",
        f"- Варианты выбора: {result['trials_with_player_choice']}, F нажимался: {result['trials_with_counter_input']}, "
        f"возражение принято: {result['trials_with_accepted_counter']}, сменило адрес: {result['trials_with_effective_counter']}, "
        f"перепланирование игрока при помехе: {result['trials_with_physical_replan']}.",
        f"- Пробы с нарушенной целостностью: **{len(result['integrity_failures'])}**. Они остаются в знаменателе.",
    ])
    for item in gate_data["timeouts"]:
        text.append(f"  - Таймаут: {item['cell']} — {item['reason']}.")
    for item in gate_data["unrecovered_stuck"]:
        text.append(f"  - Не вышел из застревания: {item['cell']} — {', '.join(item['roles'])}.")
    if result["fingerprint"]:
        text.append(f"- Отпечаток кода/движка: `{result['fingerprint']}`.")
        text.append(f"- Действия Саркастика с независимо подтверждённым слушателем: {result['witnessed_irony_receipts']}.")
    if result["two_phase_receipts"]:
        text.append(f"- Две фазовые отметки и физическое присутствие доказаны для {result['two_phase_receipts']} действий B; "
                    f"опечатываний с физически полученным первым корешком: {result['cold_verified_seals']}.")
    if result["proof_verified_comparisons"]:
        text.append(f"- Независимые физические сверки с первой отметкой и другим вторым адресом: {result['proof_verified_comparisons']}.")
    if result["player_independent_submissions"]:
        text.append(f"- Подлинники, которые игрок физически внёс по независимому второму адресу: {result['player_independent_submissions']}.")
    if gate_data["pursuit"] is not None:
        cases = gate_data["pursuit"]
        text.append(f"- Новые дела: {cases['authentic_catches']} подтверждённых поимок, {cases['routes_escaped']} побегов игрока, "
                    f"{cases['authentic_filings']} предъявлений увиденного штампа Антагонистом, {cases['stamps_delivered']} доставок игроком.")
    if result["numbered_tag_observations"]:
        text.append(f"- Саркастик лично увидел пронумерованную метку после реального КПП в {result['numbered_tag_observations']} пробах; "
                    f"после этого физически поймал игрока в {result['numbered_tag_captures']}.")
    if result["primary"] is not None:
        first = result["primary"]
        text.append(f"- Первые {first['total']['trials']} игр того же среза: B {first['total']['antagonist']}/{first['total']['trials']}; "
                    f"их собственный гейт соблюдён: **{state(first['gates']['passes'])}**.")
    if result.get("legacy"):
        text.extend(["", "### Старые три дела отдельно", ""])
        for name, part in result["legacy"].items():
            label = {"this_batch": "Текущий срез", "primary": "Первые 4 карты", "ten_maps": "Все 10 независимых карт"}[name]
            data = part["total"]
            text.append(f"- {label}: B {data['antagonist']}/{data['trials']}, игрок {data['player']}, "
                        f"ничьи {data['draw']}, таймауты {data['timeout']}; полный гейт **{state(part['gates']['passes'])}**.")
    if result["batch"] == "development":
        text.append("- Development-исходы не входят в зачётный корпус.")
    else:
        text.append(f"- Выверка v{result['eval_version']}, итог приёмки: **{state(result['meets_threshold'])}**.")
    return "\n".join(text) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reports", nargs="*", type=Path)
    parser.add_argument("--batch", choices=BATCHES)
    parser.add_argument("--eval-version", type=int, default=1)
    parser.add_argument("--print-seeds", action="store_true")
    parser.add_argument("--json", type=Path)
    parser.add_argument("--md", type=Path)
    args = parser.parse_args()
    try:
        if args.print_seeds:
            print(" ".join(map(str, evaluation_seeds(args.eval_version))))
            return
        if not args.batch or not args.reports:
            parser.error("Choose a batch and pass its report files")
        result = summarize(args.reports, args.batch, args.eval_version)
    except (ValueError, OSError, KeyError, TypeError) as error:
        parser.exit(2, f"Contest summary: {error}\n")
    out = as_markdown(result)
    if args.json:
        args.json.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if args.md:
        args.md.write_text(out, encoding="utf-8")
    print(out, end="")


if __name__ == "__main__":
    main()
