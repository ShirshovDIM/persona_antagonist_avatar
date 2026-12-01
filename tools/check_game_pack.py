"""Build a source-only PCK in a clean checkout, then play five offline episodes from the pack itself."""
import argparse
import json
from pathlib import Path
import re
import subprocess
import tempfile

PROJECT = Path(__file__).resolve().parents[1] / "godot_demo"
CASES = {"record", "witness", "relay", "capture", "trail"}


def godot(exe, cwd, *args, timeout=150):
    result = subprocess.run([str(exe), "--headless", *map(str, args)], cwd=cwd, stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, encoding="utf-8", errors="replace", timeout=timeout)
    errors = re.findall(r"(?im)^\s*(?:SCRIPT ERROR|ERROR|FATAL):.*$", result.stdout)
    if result.returncode or errors:
        raise RuntimeError(f"Godot exited {result.returncode}: " + "\n".join(errors[:6] or result.stdout.splitlines()[-6:]))
    return result.stdout


def build(exe, output):
    if not exe.is_file() or output.suffix != ".pck" or output.exists() or output.is_relative_to(PROJECT.parent):
        raise ValueError("Use the console Godot executable and a NEW .pck path outside the checkout.")
    if (PROJECT / "art_local").exists():
        raise ValueError("Use a clean, source-only clone. Never build the public pack from the private art installation.")
    version = godot(exe, PROJECT, "--version").strip()
    if not version.startswith("4.6.1."):
        raise ValueError("Use the tested Godot 4.6.1 release, got " + version)
    output.parent.mkdir(parents=True, exist_ok=True)
    godot(exe, PROJECT, "--path", PROJECT, "--editor", "--import")
    godot(exe, PROJECT, "--path", PROJECT, "--export-pack", "Public logic", output)
    if not output.is_file() or not output.stat().st_size:
        raise RuntimeError("Empty pack")
    # No project.godot in cwd. A run against the source directory could hide missing pack resources.
    with tempfile.TemporaryDirectory() as empty:
        log = godot(exe, empty, "--main-pack", output, "--fixed-fps", "60", "--", "--smoke", "--seed=1703")
    records = [json.loads(line[6:]) for line in log.splitlines() if line.startswith("SMOKE ")]
    if len(records) != 1:
        raise RuntimeError("No unique final smoke receipt")
    report = records[0]
    episodes = report["episodes"]
    if not (report["ok"] is True and report["seed"] == 1703 and not report["cloud_roles"] and
            len(episodes) == len(CASES) and {ep["case"] for ep in episodes} == CASES and
            all(ep["valid"] is True and ep["winner"] in {"player", "antagonist"} for ep in episodes)):
        raise RuntimeError("One or more packed missions did not complete offline")
    print(f"{version}: public pack {output.stat().st_size} bytes; played {len(episodes)} offline missions from PCK.")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--godot", required=True, type=Path)
    p.add_argument("--out", required=True, type=Path)
    args = p.parse_args()
    build(args.godot.resolve(), args.out.resolve())
