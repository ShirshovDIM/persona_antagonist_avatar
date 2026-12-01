"""Rehearse one Russian Telegram line locally with a project-owned synthetic actor.

This is NOT a Telegram transport or a SpeechKit text filter. The screen line and
reference transcript stay in normal Russian. Only the Base model gets a respelling.
"""
import argparse
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from avatar.qwen_lines import prepare


def render(model, prompt, take, *, control=False):
    # No 'instruct' on Base. The prompt is an audio exemplar, NOT a spoken tag.
    return model.generate_voice_clone(
        text=take.display if control else take.spoken, language="Russian",
        voice_clone_prompt=prompt, non_streaming_mode=True, max_new_tokens=192,
    )


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--model-dir", required=True, type=Path)
    ap.add_argument("--reference-wav", required=True, type=Path, help="Our own synthetic actor")
    ap.add_argument("--reference-text", required=True, help="What the reference actually says")
    ap.add_argument("--text", required=True)
    ap.add_argument("--out", required=True, type=Path, help="New directory")
    ap.add_argument("--with-control", action="store_true", help="Original spelling, same seed and voice")
    ap.add_argument("--seed", type=int, default=91)
    args = ap.parse_args()
    take = prepare(args.text)
    if not args.model_dir.is_dir() or not args.reference_wav.is_file() or args.out.exists():
        ap.error("Provide local weights, a reference WAV and a new output directory.")

    import json
    import numpy as np
    import soundfile as sf
    import torch
    from qwen_tts import Qwen3TTSModel

    src, rate = sf.read(args.reference_wav, dtype="float32")
    if src.ndim != 1 or not 1 < len(src)/rate <= 30 or not np.all(np.isfinite(src)):
        ap.error("Use one clean mono reference (1–30 s).")
    torch.set_num_threads(4)
    gpu = torch.cuda.is_available()
    model = Qwen3TTSModel.from_pretrained(
        str(args.model_dir), device_map="cuda:0" if gpu else "cpu",
        dtype=torch.bfloat16 if gpu else torch.float32, attn_implementation="sdpa",
        local_files_only=True,
    )
    prompt = model.create_voice_clone_prompt(ref_audio=(src, rate), ref_text=args.reference_text)
    args.out.mkdir(parents=True, exist_ok=False)
    meta = {"display": take.display, "tts_input": take.spoken, "seed": args.seed, "takes": {}}
    for name in (("hints", "control") if args.with_control else ("hints",)):
        torch.manual_seed(args.seed)
        waves, sr = render(model, prompt, take, control=name == "control")
        y = np.asarray(waves[0], dtype=np.float32).reshape(-1)
        if not np.isfinite(y).all() or not 0.25 < len(y)/sr < 24:
            raise RuntimeError("Invalid rehearsal audio; nothing to send.")
        with (args.out/(name+".wav")).open("xb") as f:
            sf.write(f, y, sr, format="WAV", subtype="PCM_16")
        meta["takes"][name] = round(len(y)/sr, 3)
    with (args.out/"input.json").open("x", encoding="utf8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2)
    print(meta["takes"])


if __name__ == "__main__":
    main()
