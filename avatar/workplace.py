"""Trusted, operator-edited declarations. No chat content or secrets go here."""
from dataclasses import dataclass
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
MODES = ("cold", "irony", "proof")
# A card can restrict this adapter; it cannot give it arbitrary new tools.
POLICY = {
    "telegram": ("shift", "thread-ram", {"reply", "voice", "circle"}),
    "studio": ("craft", "none", {"stock", "render"}),
}


def read_card(path):
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"Invalid card: {path.name}")
    return data


@dataclass(frozen=True)
class Room:
    id: str
    session: str
    default_style: str
    capabilities: frozenset

    def require(self, *capabilities):
        if not set(capabilities) <= self.capabilities:
            raise ValueError(f"{self.id}: capability not permitted")


@dataclass(frozen=True)
class Workplace:
    core: str
    styles: dict
    rooms: dict
    voice: dict

    @classmethod
    def load(cls, root=ROOT):
        directory = root/"personas"/"antagonist"
        actor = read_card(directory/"persona.yaml")
        # Only these local assets may supply the role; never load a path from a message.
        if actor.get("id") != "antagonist" or actor.get("core") != "CORE.md":
            raise ValueError("Invalid Antagonist card or core")
        if actor.get("voice") != {"provider":"yandex-speechkit","name":"kirill","role":"strict"}:
            raise ValueError("This edition is bound to the approved kirill/strict performance")
        core = (directory/"CORE.md").read_text(encoding="utf-8").strip()
        styles = actor.get("styles")
        if not 50 <= len(core) <= 3200 or not isinstance(styles,dict) or set(styles) != set(MODES):
            raise ValueError("Incomplete core or styles")
        if not all(isinstance(v,str) and 0 < len(v.strip()) <= 320 for v in styles.values()):
            raise ValueError("Invalid direction")
        rooms = {}
        for name,(mode,memory,ceiling) in POLICY.items():
            card = read_card(root/"workspaces"/name/"workspace.yaml")
            caps = card.get("capabilities")
            if not (card.get("id") == name and card.get("occupant") == actor["id"]
                    and card.get("post") in actor["posts"] and card.get("mode") == mode
                    and card.get("memory") == memory and card.get("default_style") in MODES
                    and isinstance(caps,list) and bool(caps) and set(caps) <= ceiling):
                raise ValueError(f"Invalid or overprivileged workspace: {name}")
            session=card.get("session")
            if not isinstance(session,str) or not session.strip() or session in {r.session for r in rooms.values()}:
                raise ValueError("Workspaces must declare distinct nonempty session names")
            rooms[name] = Room(name,session,card["default_style"],frozenset(caps))
        return cls(core,styles,rooms,actor["voice"])
