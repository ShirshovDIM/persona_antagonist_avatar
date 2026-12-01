"""Offline v3 muted-mouth overlay: stock lookup and a from-audio note renderer."""
from __future__ import annotations

import argparse
from contextlib import contextmanager
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parent
DEFAULT_V3 = ROOT.parent.parent / "antagonist-b-performance-v3"
NAMES = {"cold": "01-wait.mp4", "irony": "02-lift.mp4", "proof": "03-proof.mp4"}
BLENDER_WINDOWS = r"C:\Program Files (x86)\Steam\steamapps\common\Blender\blender.exe"


class PerformanceError(RuntimeError):
    """Render failure or missing local input/dependency."""


def stock_paths(v3_root) -> dict[str, Path]:
    """Paths to local baked takes independent of the chosen v3 dependency path."""
    configured = os.getenv("ANTAGONIST_STOCK_DIR")
    directory = Path(configured).expanduser() if configured else ROOT/"stock"
    return {mode: (directory/name).resolve() for mode, name in NAMES.items()}


def _ref(source: Path | None = None) -> Path:
    if source is not None:
        candidate = source.parent.parent
        if source.parent.name == "source" and (candidate / "src" / "prepare_take.py").is_file():
            return candidate
    return Path(os.environ.get("ANTAGONIST_V3_DIR") or DEFAULT_V3).resolve()


def _ffmpeg():
    return os.environ.get("FFMPEG_BIN") or shutil.which("ffmpeg") or "ffmpeg"


def _blender():
    return os.environ.get("BLENDER_BIN") or shutil.which("blender") or BLENDER_WINDOWS


def _environment(**extra):
    result = {name: value for name, value in os.environ.items()
              if name.upper() not in {"TELEGRAM_BOT_TOKEN", "SPEECHKIT_API_KEY", "OPENAI_API_KEY"}}
    result.update(PYTHONIOENCODING="utf-8", PYTHONDONTWRITEBYTECODE="1", **extra)
    return result


@contextmanager
def _gpu_slot(timeout=900.):
    """Serialize this overlay's Blender jobs across caller processes."""
    # Live circles are normal use, not project build outputs. Keep the single
    # Blender lock shared by operator processes and outside the source tree.
    d = Path(os.getenv("LOCALAPPDATA") or tempfile.gettempdir())/"PersonaAntagonistAvatar"/"renderer"
    d.mkdir(exist_ok=True,parents=True)
    with (d / ".gpu.lock").open("a+b") as lock:
        if lock.seek(0, 2) == 0:
            lock.write(b"\0")
            lock.flush()
        lock.seek(0)
        if os.name == "nt":
            import msvcrt
            acquire = lambda: msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
            release = lambda: msvcrt.locking(lock.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl
            acquire = lambda: fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            release = lambda: fcntl.flock(lock, fcntl.LOCK_UN)
        expiry = time.monotonic() + timeout
        while True:
            try:
                acquire()
                break
            except OSError:
                if time.monotonic() >= expiry:
                    raise PerformanceError("Timed out waiting for the local Blender worker.") from None
                time.sleep(.3)
        try:
            yield
        finally:
            lock.seek(0)
            release()


def _args(kind, mode, v3, source, out, resolution, samples, timing=None):
    args = [_blender(), "-t", "4", "-b", "--factory-startup", "--offline-mode",
            "--disable-autoexec", str(source), "--python-exit-code", "8",
            "--python", str(ROOT / "scene_job.py"), "--", "--kind", kind,
            "--mode", mode, "--v3", str(v3), "--output", str(out),
            "--resolution", str(resolution), "--samples", str(samples)]
    if timing is not None:
        args.extend(("--timing", str(timing)))
    return args


def _check(run, domain, **kw):
    try:
        subprocess.run(run, check=True, **kw)
    except OSError:
        raise PerformanceError(f"{domain} executable is missing or failed to launch.") from None
    except subprocess.TimeoutExpired:
        raise PerformanceError(f"{domain} timed out.") from None
    except subprocess.CalledProcessError as exc:
        raise PerformanceError(f"{domain} failed (exit {exc.returncode}).") from None


def _mux(picture, audio, output, *, copy_audio):
    options = ["-c:a", "copy"] if copy_audio else ["-c:a", "aac", "-b:a", "144k", "-ar", "48000", "-ac", "1"]
    _check([_ffmpeg(), "-v", "error", "-nostdin", "-n", "-i", str(picture), "-i", str(audio),
            "-map", "0:v:0", "-map", "1:a:0", "-map_metadata", "-1", "-c:v", "copy",
            *options, "-movflags", "+faststart", "-shortest", str(output)], "FFmpeg mux", timeout=120)


def _publish(temp, output):
    output.parent.mkdir(parents=True, exist_ok=True)
    try:
        with temp.open("rb") as src, output.open("xb") as dst:
            shutil.copyfileobj(src, dst)
    except FileExistsError:
        raise PerformanceError("Refusing to overwrite the output file.") from None


def video_note(audio, output, *, mode="cold", source=None, resolution=384, samples=6, v3_root=None):
    """Analyze local audio and render a new acted take with tuned mask deformation."""
    if mode not in NAMES:
        raise PerformanceError("Unknown dramatic mode.")
    if not (isinstance(resolution, int) and 64 <= resolution <= 1024 and resolution % 2 == 0
            and isinstance(samples, int) and 1 <= samples <= 64):
        raise PerformanceError("Unsupported picture size or samples.")
    audio, output = Path(audio).resolve(), Path(output).resolve()
    selected = source or os.environ.get("ANTAGONIST_SOURCE_BLEND")
    v3 = Path(v3_root).resolve() if v3_root is not None else _ref(Path(selected).resolve() if selected else None)
    source = Path(selected or v3 / "source" / "Antagonist_B.blend").resolve()
    if output.suffix.lower() != ".mp4" or output.exists() or output.is_relative_to(v3):
        raise PerformanceError("Use an unassigned .mp4 outside the v3 source.")
    if not audio.is_file() or not source.is_file() or not (v3 / "src" / "prepare_take.py").is_file():
        raise PerformanceError("Missing local speech, original blend, or v3 source scripts.")
    try:
        with tempfile.TemporaryDirectory(prefix="fb-muted-mouth-") as folder:
            job = Path(folder)
            env = _environment(ANTAGONIST_TAKE_DIR=str(job))
            _check([sys.executable, "-B", str(v3 / "src" / "prepare_take.py"), mode, "--voice", str(audio)],
                   "Speech preparation", timeout=160, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            interim = job / "picture.mp4"
            cue = job / "timing" / f"{mode}.json"
            with _gpu_slot():
                _check(_args("dynamic", mode, v3, source, interim, resolution, samples, cue),
                       "Blender muted-mouth render", timeout=900, env=env,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            temp = job / "note.mp4"
            _mux(interim, job / "audio" / f"{mode}-mix.wav", temp, copy_audio=False)
            _publish(temp, output)
    except OSError:
        raise PerformanceError("Could not open local render workspace or output.") from None
    return output


class _BoundRenderer:
    PerformanceError = PerformanceError

    def __init__(self, v3_root):
        self._root = Path(v3_root).resolve()

    def video_note(self, audio, output, *, mode="cold", source=None, resolution=384, samples=6):
        return video_note(audio, output, mode=mode, source=source, resolution=resolution,
                          samples=samples, v3_root=self._root)


def make_renderer(v3_root):
    """Bind the adapter slot expected by Stage to its chosen read-only v3 installation."""
    return _BoundRenderer(v3_root)


def bake_stock(v3_root, modes, *, samples=6):
    """Build side-by-side replacements only; reuse the exact original AAC packets."""
    v3 = Path(v3_root).resolve()
    for mode in modes:
        target = stock_paths(v3)[mode]
        if target.exists():
            raise PerformanceError(f"Review or move existing {target.name} before rebaking.")
        original = v3 / "media" / NAMES[mode]
        blend = v3 / "edits" / f"Antagonist_B_{mode}.blend"
        if not original.is_file() or not blend.is_file():
            raise PerformanceError(f"Missing v3 stock audio or packed {mode} scene.")
        work = ROOT / "work"
        work.mkdir(exist_ok=True)
        print(f"{mode}: rendering new 512 px picture", flush=True)
        with tempfile.TemporaryDirectory(prefix=f"stock-{mode}-", dir=work) as job:
            picture = Path(job) / "picture.mp4"
            with (work / f"{mode}.log").open("wb") as log, _gpu_slot():
                _check(_args("stock", mode, v3, blend, picture, 512, samples), "Blender stock render",
                       timeout=950, env=_environment(), stdout=log, stderr=subprocess.STDOUT)
            temp = Path(job) / "stock.mp4"
            _mux(picture, original, temp, copy_audio=True)
            _publish(temp, target)
        print(target, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    stock = sub.add_parser("stock")
    stock.add_argument("mode", choices=(*NAMES, "all"))
    stock.add_argument("--v3", type=Path, default=_ref())
    stock.add_argument("--samples", type=int, default=6)
    dynamic = sub.add_parser("reply")
    dynamic.add_argument("mode", choices=tuple(NAMES))
    dynamic.add_argument("audio", type=Path)
    dynamic.add_argument("output", type=Path)
    dynamic.add_argument("--size", type=int, default=384)
    dynamic.add_argument("--samples", type=int, default=6)
    args = parser.parse_args()
    try:
        if args.action == "stock":
            bake_stock(args.v3, tuple(NAMES) if args.mode == "all" else (args.mode,), samples=args.samples)
        else:
            video_note(args.audio, args.output, mode=args.mode, resolution=args.size, samples=args.samples)
    except PerformanceError as exc:
        parser.exit(1, str(exc) + "\n")
