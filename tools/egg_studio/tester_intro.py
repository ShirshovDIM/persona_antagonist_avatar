"""Compatibility entry point. The public teaser is the independent lift film, not a group video note.

Usage: tester_intro.py FRESH_LIFT_FRAMES THREE_NEW_VOICE_TAKES NEW_OUTPUT.mp4
To render the source frames see docs/testers/README.md. The old portrait/note inputs are not accepted.
"""
from pathlib import Path
import runpy


if __name__ == "__main__":
    runpy.run_path(str(Path(__file__).resolve().parents[1] / "lift_intro" / "finish.py"), run_name="__main__")
