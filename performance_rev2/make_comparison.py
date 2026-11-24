"""Compose matching old/new crops with FFmpeg; no source-image edits."""
import json
import os
from pathlib import Path
import shutil
import subprocess

base = Path(__file__).resolve().parent
root = base / "comparison"
font = base / "work" / "ab-font.ttf"
if not font.exists():
    shutil.copyfile(Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts" / "segoeui.ttf", font)
ff = os.environ.get("FFMPEG_BIN") or shutil.which("ffmpeg") or "ffmpeg"
cmd = [ff, "-v", "error", "-y", "-nostdin", "-filter_complex_threads", "1"]
filters = []
captions = {}
idx = 0
for mode in ("cold", "irony", "proof"):
    record = json.loads((root / f"{mode}.json").read_text(encoding="utf-8"))
    captions[mode] = record["comparison_frame"]
    for stage in ("old", "new"):
        cmd.extend(("-i", f"{mode}-{stage}.png"))
        filters.append(f"[{idx}:v]crop=332:182:90:39,scale=500:274,setsar=1[v{idx}]")
        idx += 1
filters.append("".join(f"[v{i}]" for i in range(idx))
               + "xstack=inputs=6:layout=0_0|522_0|0_292|522_292|0_584|522_584:fill=0x182224"
               + ",pad=1064:976:20:77:color=0x182224[stack]")
def label(body, x, y, size, stroke=0):
    return (f"drawtext=fontfile=../work/ab-font.ttf:text={body}:x={x}:y={y}"
            f":fontsize={size}:fontcolor=0xdce3de:borderw={stroke}:bordercolor=0x182224")
labels = [label("ANTAGONIST B   /   SAME-FRAME MOUTH AUDITION",20,14,23),
          label("v3   /   original",20,53,15), label("REV2   /   quieter knit",542,53,15)]
for i, (mode, frame) in enumerate(captions.items()):
    labels.append(label(f"{mode.upper()}   /   FRAME {frame}",29,324+292*i,15,2))
filters.append("[stack]" + ",".join(labels) + "[out]")
subprocess.run([*cmd, "-filter_complex", ";".join(filters), "-map", "[out]", "-frames:v", "1",
                "-threads", "1", "-q:v", "2", "-update", "1", "same-frame-ab.jpg"],
               cwd=root, check=True)
