"""Private art is not needed to test the fitted-rig staging rules."""
import hashlib
import json
from pathlib import Path
import struct
import tempfile
import unittest
from unittest.mock import patch

from godot_demo.tools import modular_cast as cast


def fitted(path: Path, *, wrong_rest=False, rig="GAME21", external=False, correctives=True):
    spec = cast._spec()
    entry = dict(next(e for e in spec["looks"] if e["file"] == "look_b.glb"))
    identity = struct.pack("<16f", *(1 if i % 5 == 0 else 0 for i in range(16)))
    poses = identity * 21
    payload = (b"\0" if not wrong_rest else b"X") + poses[1:]
    spec["inverse_bind_matrices_sha256"] = hashlib.sha256(poses).hexdigest()
    g = {
        "asset": {"version": "2.0", "extras": {"game21_assembly": {
            "rig": rig, "modules": entry["modules"], "character_fit_v6": {"selection": entry["modules"]},
            "runtime": True, "uniform_scale_baked": 1.0, "reference_height_m": spec["reference_height_m"],
            "scaled_reference_height_m": spec["reference_height_m"]}}},
        "scenes": [{"nodes": [0]}], "skins": [{"joints": list(range(21)), "inverseBindMatrices": 0}],
        "nodes": [{"name": j} for j in cast.JOINTS] + [{"mesh": 0, "skin": 0}],
        "animations": [{"name": name, "channels": [{"target": {"path": "weights" if correctives else "rotation"}}]}
                       for name in sorted(cast.CLIPS)],
        "buffers": [{"byteLength": len(payload)}],
        "bufferViews": [{"buffer": 0, "byteLength": len(poses)}],
        "accessors": [{"bufferView": 0, "count": 21, "type": "MAT4", "componentType": 5126}],
        "images": [{"uri": "missing.png"} if external else {"bufferView": 0}],
    }
    header = json.dumps(g).encode("utf-8")
    header += b" " * (-len(header) % 4)
    path.write_bytes(struct.pack("<4sIII4s", b"glTF", 2, 28 + len(header) + len(payload), len(header), b"JSON")
                     + header + struct.pack("<I4s", len(payload), b"BIN\0") + payload)
    entry["sha256"] = cast.digest(path)
    return spec, entry


class FittedCastTest(unittest.TestCase):
    def test_one_game21_skeleton_scale_and_correctives(self):
        with tempfile.TemporaryDirectory() as work:
            p = Path(work) / "sample.glb"
            spec, entry = fitted(p)
            cast._verify_model(p, spec, entry)
            for changed in (dict(wrong_rest=True), dict(rig="BANK53"), dict(external=True), dict(correctives=False)):
                with self.subTest(changed=changed):
                    spec, entry = fitted(p, **changed)
                    with self.assertRaises(ValueError):
                        cast._verify_model(p, spec, entry)

    def test_publish_idempotent_and_does_not_replace_an_existing_wrong_look(self):
        with tempfile.TemporaryDirectory() as work:
            source = Path(work) / "standalone.glb"
            target = Path(work) / "look_b.glb"
            spec, entry = fitted(source)
            cast._publish(source, target, spec, entry)
            cast._publish(source, target, spec, entry)
            self.assertEqual(cast.digest(target), entry["sha256"])
            target.write_bytes(b"another asset")
            with self.assertRaises(ValueError):
                cast._publish(source, target, spec, entry)
            self.assertEqual(target.read_bytes(), b"another asset")

    def test_legacy_staging_or_empty_install_does_not_satisfy_fit_receipts(self):
        with tempfile.TemporaryDirectory() as work:
            root = Path(work).resolve()
            old = root / "art_local" / "modular_cast"
            old.mkdir(parents=True)
            (old / "look_b.glb").write_bytes(b"legacy")
            selected = root / "art_local" / "fit_v6"
            with patch.object(cast, "TARGET", selected):
                with self.assertRaises(ValueError):
                    cast.verify_selections(root, check=True)
                with self.assertRaisesRegex(ValueError, "exact GAME21"):
                    cast.verify_selections(root, check=False)
                self.assertFalse(selected.exists())

    def test_manifest_keeps_the_named_source_and_five_looks(self):
        spec = cast._spec()
        self.assertEqual(spec["source"], cast.SOURCE)
        self.assertEqual([e["file"] for e in spec["looks"] if "release_file" in e], ["look_b.glb"])
        self.assertEqual({e["family"] for e in spec["looks"]}, {"GAME21"})
        self.assertEqual(len({e["sha256"] for e in spec["looks"]}), 5)


if __name__ == "__main__":
    unittest.main()
