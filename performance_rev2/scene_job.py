"""Isolated Blender entry point for muted mouth stock, comparison and replies."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

import bpy
import numpy as np
from mathutils import Vector

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
from muted import ANCHORED, GAINS, tune


def coords(block):
    xyz = np.empty(len(block.data) * 3, dtype="f")
    block.data.foreach_get("co", xyz)
    return xyz.reshape(-1, 3).astype("d")


def frame_delta(keys, written, names):
    return sum(written[name] * keys[name].value for name in names)


def metrics(orig, changed, basis):
    x, y, z = basis.T
    mouth = (np.abs(x) <= .039) & (y < -.12) & (1.591 < z) & (z < 1.637)
    jaw = (np.abs(x) <= .048) & (y < -.102) & (1.575 < z) & (z < 1.615)
    def take(d):
        return {"width_mm": round(1e3 * max(0., np.max(d[mouth, 0]) - np.min(d[mouth, 0])), 4),
                "forward_mm": round(1e3 * max(0., -np.min(d[mouth, 1])), 4),
                "jaw_down_mm": round(1e3 * max(0., -np.min(d[jaw, 2])), 4),
                "total_mm": round(1e3 * np.max(np.linalg.norm(d[mouth], axis=1)), 4)}
    return {"old": take(orig), "new": take(changed)}


def peaks(scene, keys):
    def gather(frame):
        scene.frame_set(frame)
        return {"round": keys["AF_Round"].value, "width": keys["AF_Spread"].value,
                "jaw": keys["AF_Jaw"].value}
    all_values = {i: gather(i) for i in range(scene.frame_start, scene.frame_end + 1)}
    return {name: max(all_values, key=lambda f: all_values[f][name]) for name in ("round", "width", "jaw")}


def clean_data(scene, args):
    if args.kind == "dynamic":
        sys.path.insert(0, str(args.v3 / "src"))
        # Only imported in the Blender process; the model module is not part
        # of the caller's module namespace.
        import body
        import face
        import sets
        t = json.loads(args.timing.read_text(encoding="utf-8"))
        fps, frames = t["fps"], t["frames"]
        cue = t["cue_seconds"]
        sets.stage(scene, args.mode, frames, fps, cue, args.resolution, args.samples)
        body.animate(scene, args.mode, frames, fps, t["tracks"], cue)
        from hand_score import animate_live
        animate_live(scene, args.mode, t)
        face.animate(scene, args.mode, frames, fps, t["tracks"], cue)
    scene.render.resolution_x = scene.render.resolution_y = args.resolution
    scene.render.resolution_percentage = 100
    if hasattr(scene, "eevee"):
        scene.eevee.taa_render_samples = args.samples
    scene.render.use_sequencer = False
    return scene.objects["HeadUV"]


def still(scene, frame, output):
    scene.frame_set(frame)
    scene.render.image_settings.media_type = "IMAGE"
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGB"
    scene.render.filepath = str(output)
    bpy.ops.render.render(write_still=True)


def comparison(scene, args, mask):
    args.output.mkdir(parents=True, exist_ok=True)
    shape = mask.data.shape_keys
    keys = shape.key_blocks
    all_names = [key.name for key in keys if key != shape.reference_key]
    before = coords(shape.reference_key)
    old = {name: coords(keys[name]) - before for name in all_names}
    eye_names = [name for name in all_names if name not in GAINS]
    chosen = peaks(scene, keys)
    # Same frame, camera, body, materials, render seed and framing on both sides.
    # The production render is also 512 x 512, no display crop at this step.
    scene.eevee.taa_render_samples = max(16, args.samples)
    view = chosen["round"]
    still(scene, view, args.output / f"{args.mode}-old.png")
    old_frames = {}
    for label, frame in chosen.items():
        scene.frame_set(frame)
        old_frames[label] = frame_delta(keys, old, list(GAINS))
    controls = tune(mask, args.mode)
    assert np.array_equal(coords(shape.reference_key), before)
    assert all(np.array_equal(coords(keys[n]) - before, old[n]) for n in eye_names)
    after = {name: coords(keys[name]) - before for name in [*GAINS, ANCHORED]}
    frames = {}
    for label, frame in chosen.items():
        scene.frame_set(frame)
        actual = frame_delta(keys, after, [*GAINS, ANCHORED])
        frames[label] = {"frame": frame, **metrics(old_frames[label], actual, before)}
    scene.frame_set(scene.frame_start)
    rest = frame_delta(keys, after, [*GAINS, ANCHORED]) - frame_delta(keys, old, list(GAINS))
    rest_difference = float(1e3 * np.max(np.linalg.norm(rest, axis=1)))
    assert rest_difference < .01, rest_difference
    assert frames["width"]["new"]["width_mm"] < frames["width"]["old"]["width_mm"] * .55
    assert frames["round"]["new"]["forward_mm"] < frames["round"]["old"]["forward_mm"] * .55
    assert frames["jaw"]["new"]["jaw_down_mm"] < frames["jaw"]["old"]["jaw_down_mm"] * .55
    print(args.mode, "frames", frames, "rest_difference_mm", rest_difference, flush=True)
    still(scene, view, args.output / f"{args.mode}-new.png")
    report = {"mode": args.mode, "controls": controls, "peaks": frames,
              "neutral_delta_max_mm": rest_difference, "eye_shape_deltas_unchanged": True,
              "comparison_frame": view}
    (args.output / f"{args.mode}.json").write_text(json.dumps(report, indent=2), encoding="utf-8")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--kind", choices=("stock", "comparison", "dynamic"), required=True)
    p.add_argument("--mode", choices=("cold", "irony", "proof"), required=True)
    p.add_argument("--v3", type=Path, required=True)
    p.add_argument("--timing", type=Path)
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--resolution", type=int, required=True)
    p.add_argument("--samples", type=int, required=True)
    args = p.parse_args(sys.argv[sys.argv.index("--") + 1:])
    scene = bpy.context.scene
    mask = clean_data(scene, args)
    if args.kind == "comparison":
        comparison(scene, args, mask)
        return
    report = tune(mask, args.mode)
    print("Muted-mouth channel maxima", report, flush=True)
    scene.render.image_settings.media_type = "VIDEO"
    scene.render.ffmpeg.format = "MPEG4"
    scene.render.ffmpeg.codec = "H264"
    scene.render.ffmpeg.constant_rate_factor = "HIGH"
    scene.render.ffmpeg.ffmpeg_preset = "GOOD"
    scene.render.ffmpeg.audio_codec = "NONE"
    scene.render.filepath = str(args.output)
    bpy.ops.render.render(animation=True)


if __name__ == "__main__":
    main()
