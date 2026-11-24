"""Release media sanity check; read-only and safe to run repeatedly."""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess

from overlay import DEFAULT_V3, NAMES, ROOT, stock_paths


def cmd(binary, *args):
    path = os.environ.get(binary.upper() + "_BIN") or shutil.which(binary) or binary
    return subprocess.run([path, *map(str, args)], check=True, capture_output=True).stdout


def probe(path):
    found = json.loads(cmd("ffprobe", "-v", "error", "-show_streams", "-of", "json", path))
    return found["streams"]


def stream_hash(clip, stream):
    return cmd("ffmpeg", "-nostdin", "-v", "error", "-i", clip, "-map", f"0:{stream}:0",
               "-c", "copy", "-f", "hash", "-hash", "sha256", "-").decode("ascii").strip()


def audit_stock(mode, new, v3):
    old = v3 / "media" / NAMES[mode]
    video, audio = probe(new)
    assert (video["codec_name"], video["pix_fmt"], video["width"], video["height"], video["r_frame_rate"]) == (
        "h264", "yuv420p", 512, 512, "24/1"), mode
    assert (audio["codec_name"], audio["sample_rate"], audio["channels"]) == ("aac", "48000", 1), mode
    assert video["nb_frames"] == probe(old)[0]["nb_frames"], mode
    assert stream_hash(old, "a") == stream_hash(new, "a"), f"{mode} audio changed"
    assert stream_hash(old, "v") != stream_hash(new, "v"), f"{mode} old picture reused"
    cmd("ffmpeg", "-nostdin", "-v", "error", "-xerror", "-i", new, "-f", "null", "-")
    print(mode, "512x512", video["nb_frames"], video["duration"], "s; same source AAC, new picture")


def audit_dynamic(path):
    video, audio = probe(path)
    assert video["codec_name"] == "h264" and video["width"] == video["height"], path
    assert audio["codec_name"] == "aac" and audio["sample_rate"] == "48000", path
    assert abs(float(video["duration"]) - float(audio["duration"])) < .05, path
    cmd("ffmpeg", "-nostdin", "-v", "error", "-xerror", "-i", path, "-f", "null", "-")
    print("dynamic", video["width"], video["nb_frames"], video["duration"], "s; H.264 + AAC fully decoded")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--v3", type=Path, default=DEFAULT_V3)
    p.add_argument("--dynamic", type=Path)
    p.add_argument("--stock", choices=(*NAMES, "all"), default="all")
    args = p.parse_args()
    if args.dynamic:
        audit_dynamic(args.dynamic)
    else:
        paths = stock_paths(args.v3)
        for mode in NAMES if args.stock == "all" else (args.stock,):
            audit_stock(mode, paths[mode], args.v3)
