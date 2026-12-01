"""Stage five compact GAME21 V6 looks. Never open a master for writing or import it into Godot."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import struct
import subprocess
import sys
import tempfile

DEMO = Path(__file__).resolve().parents[1]
RECEIPT = DEMO / "modular_cast.json"
TARGET = DEMO / "art_local" / "fit_v6"
SOURCE = "exports/game21-character-fit-v6/Antagonist_Modular_GAME21_Fit_v6.glb"
ASSEMBLER = "tools/character_fit_v6/assemble_v6.py"
BRUTE_RELEASE = "models/01_brute.glb"
FILENAMES = {"look_b.glb", "runner.glb", "local_crew.glb", "local_henley.glb", "local_field.glb"}
JOINTS = ("Pelvis Spine Chest Neck Head Thigh_R Shin_R Foot_R Toe_R Thigh_L Shin_L Foot_L Toe_L "
          "Clavicle_R UpperArm_R Forearm_R Hand_R Clavicle_L UpperArm_L Forearm_L Hand_L").split()
CLIPS = {"Walk_Loop", "Jog_Loop", "Run_Loop", "Jog_Stop"}
HASH = re.compile("[0-9a-f]{64}")
ISOLATED_ENTRY = (
    "import runpy,sys,pathlib;entry=pathlib.Path(sys.argv.pop(1));"
    "sys.path.insert(0,str(entry.parent));sys.argv[0]=str(entry);runpy.run_path(str(entry),run_name='__main__')"
)


def digest(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _glb(path: Path) -> dict:
    # Read only the JSON chunk, not the 2.49 GB binary payload.
    with path.open("rb") as stream:
        header = stream.read(20)
        if len(header) == 20:
            magic, version, size, length, chunk = struct.unpack("<4sIII4s", header)
            if (magic == b"glTF" and version == 2 and size == path.stat().st_size and chunk == b"JSON"
                    and 0 < length <= min(size - 20, 32 << 20)):
                return json.loads(stream.read(length))
    raise ValueError(f"Invalid or incomplete binary glTF: {path.name}")


def _bind_hash(path: Path, g: dict) -> str:
    skin = g["skins"][0]
    accessor = g["accessors"][skin["inverseBindMatrices"]]
    view = g["bufferViews"][accessor["bufferView"]]
    if ((accessor.get("type"), accessor.get("componentType"), accessor.get("count")) != ("MAT4", 5126, len(JOINTS))
            or view.get("buffer") != 0 or view.get("byteStride", 64) != 64 or "sparse" in accessor):
        raise ValueError(f"Expected the fitted 21×MAT4 float inverse bind matrices: {path.name}")
    with path.open("rb") as stream:
        stream.seek(12)
        json_length = struct.unpack("<I", stream.read(4))[0]
        stream.seek(20 + json_length)
        bin_size, chunk = struct.unpack("<I4s", stream.read(8))
        pos = view.get("byteOffset", 0) + accessor.get("byteOffset", 0)
        size = 64 * len(JOINTS)
        if chunk != b"BIN\x00" or pos < 0 or pos + size > bin_size:
            raise ValueError(f"Missing fitted bind matrix buffer: {path.name}")
        stream.seek(pos, os.SEEK_CUR)
        return hashlib.sha256(stream.read(size)).hexdigest()


def _spec() -> dict:
    spec = json.loads(RECEIPT.read_text(encoding="utf-8"))
    looks = spec["looks"]
    if (spec.get("schema") != 2 or spec.get("source") != SOURCE or spec.get("assembler") != ASSEMBLER
            or spec.get("skin_profile") != "weathered" or spec.get("uniform_scale_baked") != 1.0
            or spec.get("reference_height_m") != 1.8032000064849854
            or not all(HASH.fullmatch(spec.get(k, "")) for k in ("sha256", "release_index_sha256", "inverse_bind_matrices_sha256"))
            or len(looks) != len(FILENAMES) or {e["file"] for e in looks} != FILENAMES):
        raise ValueError("Invalid GAME21 Fit V6 cast manifest")
    for e in looks:
        ids = e["modules"]
        if (e.get("family") != "GAME21" or not HASH.fullmatch(e.get("sha256", ""))
                or not isinstance(ids, list) or not ids or not all(re.fullmatch("[a-zA-Z0-9_]+", i) for i in ids) or len(set(ids)) != len(ids)
                or e.get("release_file") != (BRUTE_RELEASE if e["file"] == "look_b.glb" else None)):
            raise ValueError(f"Invalid fitted cast recipe: {e['file']}")
    return spec


def _verify_model(path: Path, spec: dict, entry: dict) -> None:
    if not path.is_file() or digest(path) != entry["sha256"]:
        raise ValueError(f"Missing or changed GAME21 Fit V6 assembly: {path.name}")
    g = _glb(path)
    assembly = g["asset"].get("extras", {}).get("game21_assembly", {})
    ids = entry["modules"]
    skins = g.get("skins", [])
    clips = {clip["name"]: clip for clip in g.get("animations", [])}
    if (assembly.get("rig") != "GAME21" or assembly.get("modules") != ids
            or assembly.get("character_fit_v6", {}).get("selection") != ids or assembly.get("runtime") is not True
            or assembly.get("uniform_scale_baked") != 1.0 or assembly.get("reference_height_m") != spec["reference_height_m"]
            or assembly.get("scaled_reference_height_m") != spec["reference_height_m"]
            or len(skins) != 1 or [g["nodes"][i]["name"] for i in skins[0]["joints"]] != JOINTS
            or set(clips) != CLIPS or len(g.get("scenes", [])) != 1
            or any("uri" in x for x in g["buffers"]) or any("uri" in x or "bufferView" not in x for x in g["images"])
            or any(node.get("skin") != 0 for node in g["nodes"] if "mesh" in node)):
        raise ValueError(f"Incorrect V6 rig, recipe, scale, textures or clips: {path.name}")
    if _bind_hash(path, g) != spec["inverse_bind_matrices_sha256"]:
        raise ValueError(f"Different rest-space skin binding, not the common fitted GAME21 body: {path.name}")
    if entry["file"] == "look_b.glb" and any(
            not any(c["target"]["path"] == "weights" for c in a["channels"]) for a in clips.values()):
        raise ValueError("The antagonist's authored deformation tracks are missing")


def _release(root: Path, spec: dict, *, building: bool) -> Path:
    master = root / SOURCE
    bank = master.parent
    index = bank / "SHA256SUMS.txt"
    if (master.resolve() != master or not master.is_file() or digest(master) != spec["sha256"]
            or index.resolve() != index or not index.is_file() or digest(index) != spec["release_index_sha256"]):
        raise ValueError("Expected the exact GAME21 Fit V6 master GLB and its official SHA256SUMS.txt under FB_ART_ROOT")
    catalogue = _glb(master)["asset"]["extras"]["modular_library"]
    index_ids = {r["id"] for r in catalogue["index"]}
    if (catalogue["character_fit_v6"]["physical_modules"] != len(index_ids)
            or len(index_ids) != 134 or catalogue["reference_height_m"] != spec["reference_height_m"]
            or any(not set(e["modules"]) <= index_ids for e in spec["looks"])):
        raise ValueError("Recipe or metre scale does not belong to the supplied V6 master")
    hashes = {path: sha for sha, path in (line.split("  ", 1) for line in index.read_text(encoding="utf-8-sig").splitlines())}
    if hashes.get(master.name) != spec["sha256"] or hashes.get(BRUTE_RELEASE) != next(
            e["sha256"] for e in spec["looks"] if e["file"] == "look_b.glb"):
        raise ValueError("Cast receipts are not from the same V6 release")
    if building:
        # The official tool imports helpers from previous *code* revisions; it needs no previous master.
        declared = {k for k in hashes if k.startswith(("tools/", "textures/"))}
        inputs = {f.relative_to(bank).as_posix() for folder in ("tools", "textures") for f in (bank/folder).rglob("*")
                  if f.is_file() and "__pycache__" not in f.parts and f.suffix.lower() != ".pyc"}
        if inputs != declared or ASSEMBLER not in inputs:
            raise ValueError("Incomplete or altered official V6 tools/textures. Restore them from the artist's release.")
        for k in inputs:
            path = bank / k
            if path.resolve() != path or digest(path) != hashes[k]:
                raise ValueError(f"Changed GAME21 Fit V6 assembler input: {k}")
    return master


def _publish(src: Path, dest: Path, spec: dict, entry: dict) -> None:
    # Publish a verified copy, not a hardlink to the artist's original; do not clobber an existing file.
    with tempfile.TemporaryDirectory(dir=dest.parent, prefix=".fit-staging-") as folder:
        draft = Path(folder) / "verified.tmp"
        shutil.copyfile(src, draft)
        _verify_model(draft, spec, entry)
        try:
            if os.name == "nt":
                os.rename(draft, dest)  # no overwrite on Windows
            else:
                os.link(draft, dest)  # atomic create-if-absent, same filesystem
        except FileExistsError:
            _verify_model(dest, spec, entry)


def verify_selections(root: Path, *, check: bool) -> list[Path]:
    spec = _spec()
    if TARGET.resolve() != TARGET:
        raise ValueError("The private Fit V6 cast folder may not point outside the demo")
    needed, paths = [], []
    for e in spec["looks"]:
        out = TARGET / e["file"]
        if out.resolve() != out:
            raise ValueError(f"Refusing linked cast target: {out.name}")
        paths.append(out)
        if out.exists() or check:
            _verify_model(out, spec, e)
        else:
            needed.append((e, out))
    # A warm interactive launch is independent of the source workstation. --check explicitly verifies provenance.
    if not needed and not check:
        return paths
    master = _release(root.resolve(), spec, building=any("release_file" not in e for e, _ in needed))
    if not needed:
        return paths
    TARGET.mkdir(parents=True, exist_ok=True)
    for e, out in needed:
        if e.get("release_file"):
            src = master.parent / e["release_file"]
            if src.resolve() != src:
                raise ValueError("Linked V6 release assembly")
            _publish(src, out, spec, e)
            continue
        with tempfile.TemporaryDirectory(prefix="fit-v6-cast-") as scratch:
            result = Path(scratch) / out.name
            subprocess.run([sys.executable, "-I", "-B", "-X", "utf8", "-c", ISOLATED_ENTRY, str(master.parent / ASSEMBLER),
                            "--library", str(master), "--runtime", "--skin-profile", spec["skin_profile"],
                            "--out", str(result), *e["modules"]], cwd=scratch, check=True)
            _publish(result, out, spec, e)
    return paths
