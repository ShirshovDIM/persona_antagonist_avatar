"""Reduce only the five mouth shape deltas of the original closed-knit rig."""
from __future__ import annotations

from mathutils import Vector

# Lateral expansion, depth, and vertical deformation are independent. A local
# consonant contact reads with vertical knit tension, not a protruding lip.
GAINS = {
    "AF_Jaw":       (.24, .22, .29),
    "AF_Round":     (.26, .20, .52),
    "AF_Spread":    (.24, .43, .46),
    "AF_Press":     (.40, .34, .67),
    "AF_Corner_L":  (.29, .32, .53),
}
REST_CORNER = {"cold": .025, "irony": .08, "proof": .06}
ANCHORED = "AFV2_Neutral_Correction"


def tune(mask, mode):
    """Return a new in-memory facial performance; leave basis/eyes and keys' timing unchanged."""
    keys = mask.data.shape_keys.key_blocks
    basis = mask.data.shape_keys.reference_key
    if keys.get(ANCHORED) is not None:
        raise ValueError("Muted-mouth tuning must be applied to a fresh v3 performance")
    if any(keys.get(name) is None for name in GAINS):
        raise ValueError("Original v3 mouth controls are missing")
    anchor = mask.shape_key_add(name=ANCHORED, from_mix=False)
    anchor.relative_key = basis
    anchor.slider_min, anchor.slider_max = 0.0, 1.0
    steady = {"AF_Press": .12, "AF_Corner_L": REST_CORNER[mode]}
    report = {}
    compensate = [Vector((0., 0., 0.)) for _ in basis.data]
    for name, scale in GAINS.items():
        block = keys[name]
        peak_before = 0.
        peak_after = 0.
        for i, (v, neutral) in enumerate(zip(block.data, basis.data)):
            original = v.co - neutral.co
            delta = Vector(tuple(a * b for a, b in zip(original, scale)))
            v.co = neutral.co + delta
            if name in steady:
                compensate[i] += (original - delta) * steady[name]
            peak_before = max(peak_before, original.length)
            peak_after = max(peak_after, delta.length)
        report[name] = {"before_mm": round(1000 * peak_before, 4),
                        "after_mm": round(1000 * peak_after, 4), "axis_gains": scale}
    for v, neutral, delta in zip(anchor.data, basis.data, compensate):
        v.co = neutral.co + delta
    # With no active vowels/jaw, preserve the original mean press and corner
    # exactly. Keep this as a constant offset, not a second acting track.
    anchor.value = 1.
    mask.data.update()
    return report
