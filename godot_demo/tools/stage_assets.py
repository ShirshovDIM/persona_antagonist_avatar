"""Stage the private, allowlisted False Bottom art for the Godot demo."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
if __package__:
    from .modular_cast import verify_selections
else:
    from modular_cast import verify_selections

DEMO = Path(__file__).resolve().parents[1]
MANIFEST = DEMO / "art_manifest.json"
TARGET = DEMO / "art_local"


def digest(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def plan(root: Path) -> list[tuple[Path, Path, str]]:
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    if manifest.get("schema") != 1 or not isinstance(manifest.get("assets"), list):
        raise ValueError("Unknown asset manifest")
    if TARGET.resolve() != TARGET:
        raise ValueError("art_local may not point outside its demo directory")
    entries = []
    seen = set()
    for item in manifest["assets"]:
        name = item["target"]
        expected = item["sha256"]
        if not re.fullmatch(r"[a-z0-9_]+\.(?:glb|png|ogg|tres)", name) or name in seen:
            raise ValueError(f"Invalid staged asset name: {name}")
        if not re.fullmatch("[0-9a-f]{64}", expected):
            raise ValueError(f"Invalid asset digest: {name}")
        source_relative = Path(item["source"])
        source = (root / source_relative).resolve()
        destination = TARGET / name
        if source_relative.is_absolute() or not source.is_relative_to(root):
            raise ValueError(f"Asset path escapes source root: {name}")
        if source_relative.suffix.lower() != destination.suffix or destination.resolve() != destination:
            raise ValueError(f"Invalid source or target for {name}")
        if not source.is_file():
            raise ValueError(f"Missing source: {source_relative.as_posix()}")
        if digest(source) != expected:
            raise ValueError(f"Source changed: {source_relative.as_posix()}")
        entries.append((source, destination, expected))
        seen.add(name)
    return entries


def stage(entries: list[tuple[Path, Path, str]], *, check: bool) -> tuple[int, int]:
    copied = 0
    verified = 0
    if not check:
        TARGET.mkdir(exist_ok=True)
    for source, destination, expected in entries:
        if destination.is_file() and digest(destination) == expected:
            verified += 1
            continue
        if check:
            raise ValueError(f"Asset not staged or changed: {destination.name}")
        with tempfile.NamedTemporaryFile(dir=TARGET, prefix=".stage_", suffix=".tmp", delete=False) as stream:
            with source.open("rb") as origin:
                shutil.copyfileobj(origin, stream)
            staged = Path(stream.name)
        if digest(staged) != expected:
            raise ValueError(f"Source changed while copying: {destination.name}")
        os.replace(staged, destination)
        copied += 1
    return copied, verified


def _import_present(target: Path) -> bool:
    if target.suffix == ".tres":
        return target.is_file()
    sidecar = target.with_suffix(target.suffix + ".import")
    if not sidecar.is_file():
        return False
    paths = re.findall(r'^path(?:\.[\w.]+)?="res://(\.godot/imported/[^"\n]+)"',
                       sidecar.read_text(encoding="utf-8"), re.MULTILINE)
    return bool(paths) and all((DEMO / p).is_file() for p in paths)


def prepare_game(root: Path, godot: Path) -> None:
    entries = json.loads(MANIFEST.read_text(encoding="utf-8"))["assets"]
    targets = [TARGET / e["target"] for e in entries]
    if not any(t.is_file() for t in targets) and not (root / entries[0]["source"]).is_file():
        if os.environ.get("FB_ART_ROOT"):
            raise ValueError("No False Bottom source art under FB_ART_ROOT")
        print("Source-only blockout: no private rigs or gait clips found.")
        return
    exact = all(t.is_file() and digest(t) == e["sha256"] for t, e in zip(targets, entries))
    if not exact:
        stage(plan(root), check=False)
    targets.extend(verify_selections(root, check=False))
    if not exact or not all(_import_present(t) for t in targets):
        if not godot.is_file():
            raise ValueError("Godot executable not found for asset import")
        print("Importing the original rigs and art for this Godot installation...", flush=True)
        result = subprocess.run([str(godot), "--headless", "--path", str(DEMO), "--editor", "--import"], check=False)
        if result.returncode or not all(_import_present(t) for t in targets):
            raise ValueError("Incomplete Godot import. Open project.godot in Godot 4.6 and wait for import.")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-root", type=Path, help="False Bottom workspace, e.g. D:/dev")
    parser.add_argument("--prepare-game", type=Path, metavar="GODOT_EXE", help="Stage/import when needed before interactive play")
    parser.add_argument("--check", action="store_true", help="Verify the staged files without writing")
    args = parser.parse_args()
    try:
        if args.prepare_game:
            root = args.source_root or Path(os.environ.get("FB_ART_ROOT") or DEMO.parents[2])
            prepare_game(root.resolve(), args.prepare_game.resolve())
            return
        if not args.source_root:
            parser.error("--source-root is required for staging or --check")
        root = args.source_root.resolve()
        copied, verified = stage(plan(root), check=args.check)
        count = len(verify_selections(root, check=args.check))
    except (ValueError, OSError, subprocess.SubprocessError) as error:
        parser.exit(1, f"Asset staging: {error}\n")
    print(f"Local assets: {copied} copied, {verified} already exact; {count} verified modular character assemblies.")


if __name__ == "__main__":
    main()
