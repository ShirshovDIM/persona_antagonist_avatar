"""Game v2: strategic alternatives, never free-form commands or an outcome from an LLM."""
import json
from pathlib import Path

MAPS = json.loads((Path(__file__).resolve().parents[1] / "profile_maps.json").read_text(encoding="utf-8"))
FIELDS = set("version role profile mission stage event zone near_count sprinting seen choices preferred".split())
PLACES = ("cabinet", "panel", "bypass", "exit")
ZONES = ("entry", "avenue", "court", "service", "exit")
CLASSIC = ("record", "witness", "relay")
CASES = (*CLASSIC, "capture", "trail")
ANT_EVENTS = ("initiative", "cycle", "stage_done", "objection", "no_audience", "witnessed_use", "route_blocked")
CHANNELS = {
    "capture": {"tagged": ("pause",), "checkpoint": ("part", "pause")},
    "trail": {"tagged": ("pause",), "imprint": ("pause",)},
    "record": {"clue": ("pause",), "panel": ("part", "pause"), "bypass": ("part", "pause"), "signal": ("pause",),
               "ant_present": ("pause", "part")},
    "witness": {"clue": ("cluster", "pause"), "signal": ("cluster", "pause"), "panel": ("pause", "part"),
                "bypass": ("part",), "ant_present": ("pause", "disperse")},
    "relay": {"clue": ("pause",), "signal": ("cluster", "part", "pause"), "panel": ("cluster", "part"),
              "bypass": ("cluster", "part"), "ant_present": ("pause", "part")},
}


def valid(s: dict) -> bool:
    actor = s.get("role") == "antagonist"
    if (s.keys() != (FIELDS | {"last_public_use", "travel"} if actor else FIELDS)
            or type(s["version"]) is not int or s["version"] != 2
            or type(s["stage"]) is not int or not 0 <= s["stage"] <= 1 or s["mission"] not in CASES
            or type(s["near_count"]) is not int or not 0 <= s["near_count"] <= 12 or s["zone"] not in ZONES
            or type(s["seen"]) is not bool or type(s["sprinting"]) is not bool
            or not all(isinstance(s[key], str) for key in ("event", "profile", "role", "preferred"))
            or type(s["choices"]) is not list or not 1 <= len(s["choices"]) <= 3
            or not all(type(x) is str for x in s["choices"]) or len(set(s["choices"])) != len(s["choices"])
            or s["preferred"] not in s["choices"]):
        return False
    if actor:
        if (s["mission"] not in CLASSIC or s["profile"] not in MAPS["profiles"] or s["event"] not in ANT_EVENTS
                or s["last_public_use"] not in ("none", *PLACES) or type(s["travel"]) is not dict
                or s["travel"].keys() != set(s["choices"])
                or any(v not in ("here", "short", "long") for v in s["travel"].values())):
            return False
        allowed = MAPS["profiles"][s["profile"]]["stages"][s["stage"]]["choices"]
    else:
        if s["role"] != "crowd" or s["profile"] != "public" or s["seen"] or s["stage"] != 0:
            return False
        allowed = (CHANNELS[s["mission"]] | {"sprinting": ("part", "disperse"), "near_crowd": ("pause",)}).get(s["event"], ())
    return all(x in allowed for x in s["choices"])


def describe(s: dict) -> tuple[str, dict]:
    visible = {k: v for k, v in s.items() if k not in ("role", "version", "choices")}
    if s["role"] == "crowd":
        for key in ("stage", "profile", "seen"):
            visible.pop(key, None)
        return ("Руководишь реакцией прохожих, которые действительно видят городское событие. "
                "pause — прислушаться, part — освободить проход, cluster — подойти для передачи наблюдения, "
                "disperse — отойти. Делай выбор по делу, ближайшим людям и их занятию, а не по замыслу соперника. "), visible
    profile = MAPS["profiles"][s["profile"]]
    stage = profile["stages"][s["stage"]]
    sites = dict(zip(stage["choices"], profile["sites"][s["mission"]][s["stage"]]))
    labels = {"cabinet": "мастерская", "panel": "площадь", "bypass": "двор", "exit": "диспетчерская"}
    moves = "; ".join(f"{a}: {MAPS['actions'][a]['label']}, {labels[sites[a]]}" for a in s["choices"])
    return (f"Ты выбираешь стратегический ход B в вымышленном районе. Цель: {profile['goal']} "
            f"Сейчас — {stage['name']}. Выбери маршрут, который скорее даст действительный результат. "
            f"Доступные операции: {moves}. При no_audience нужен другой слушатель; при objection старый адрес недоступен. "
            "travel — относительная длина маршрута; last_public_use — только лично замеченное действие. "
            "preferred — местная оценка, не приказ. Решение не выдаёт победу: операция должна быть выполнена в мире. "), visible



PURSUIT_MOVES = {
    "watch_market":"наблюдать за публичной площадью", "watch_yard":"наблюдать за двором",
    "patrol_entry":"проверить вход", "patrol_dispatch":"обойти диспетчерскую",
    "check_alarm":"проверить адрес публичного сигнала", "follow_contact":"продолжить движение по наблюдению",
    "hold_view":"оставаться на точке наблюдения", "check_last":"проверить последнее лично замеченное место",
    "file_workshop":"предъявить полученный оттиск в мастерской", "file_dispatch":"предъявить полученный оттиск диспетчеру",
}
P_STATES = ("patrol","watch","pursuit","tail","lost","search","file","done")
P_EVENTS = ("initiative","alarm","contact","lost","search_cycle","filing")
P_FIELDS = set("version role profile mission state event zone near_count seen choices preferred".split())


def valid_pursuit(s: dict) -> bool:
    if (s.keys() != P_FIELDS or type(s["version"]) is not int or s["version"] != 3 or s["role"] != "antagonist"
            or type(s["profile"]) is not str or s["profile"] not in MAPS["profiles"] or s["mission"] not in ("capture","trail")
            or s["state"] not in P_STATES or s["event"] not in P_EVENTS or s["zone"] not in ZONES
            or type(s["near_count"]) is not int or not 0 <= s["near_count"] <= 12 or type(s["seen"]) is not bool):
        return False
    moves = s["choices"]
    if not isinstance(moves,list) or not 1 <= len(moves) <= len(PURSUIT_MOVES) or not all(
        type(m) is str and m in PURSUIT_MOVES for m in moves
    ) or len(moves) != len(set(moves)) or s["preferred"] not in moves:
        return False
    filing = [m.startswith("file_") for m in moves]
    return (not any(filing)) or (all(filing) and s["mission"] == "trail" and s["state"] == "file")


def describe_pursuit(s: dict) -> tuple[str, dict]:
    goal = ("коснуться видимого игрового персонажа, который несёт активную метку" if s["mission"]=="capture" else
            "лично увидеть, где персонаж поставил оттиск, и предъявить верную отметку в другом месте")
    meanings = "; ".join(f"{m}: {PURSUIT_MOVES[m]}" for m in s["choices"])
    return (f"Ты ставишь задачу персонажу B в вымышленном квартале Godot. Цель: {goal}. "
            f"Допустимые операции этого состояния: {meanings}. Если контакт потерян, используй только известное наблюдение. "
            "Не выдумывай адрес или факт поимки. Наблюдение, потеря, физическое касание и исход проверяет движок. "), {
                k:v for k,v in s.items() if k not in ("role","version","choices")
            }
