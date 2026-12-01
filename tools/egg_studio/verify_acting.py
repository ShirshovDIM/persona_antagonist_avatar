"""Quality gate for the rendered v2, not a claim about the audience's reaction."""
import argparse
import hashlib
import json
from pathlib import Path
from cues import FRAMES

def verify(work,old):
    media=json.loads((work/"verified-notes.json").read_text(encoding="utf8"))
    result={}
    for shot,frames in FRAMES.items():
        folder=work/"frames"/shot
        samples=json.loads((folder/"contacts.json").read_text())
        joints=json.loads((folder/"joints.json").read_text())
        required={"tea":{"L","R"},"wait":{"L","R"},"senior":{"L"},"director":{"L"}}[shot]
        assert {s["side"] for s in samples}==required and len(samples)>=5
        worst=max(s["error_mm"] for s in samples)
        # This is the distance between a measured patch of skinned fingertips
        # and the authored prop anchor during a full hold, not a collision simulation.
        assert worst<=3.,(shot,"contact",worst)
        step=max(s["max_elbow_step_deg"] for s in joints.values())
        bend=max(s["max_wrist_bend_deg"] for s in joints.values())
        assert step<=20 and bend<=12,(shot,step,bend)
        assert media[shot]["frames"]==frames and media[shot]["decoded"]
        result[shot]={"full_hold_samples":len(samples),"worst_pad_anchor_mm":worst,
                      "peak_elbow_step_deg_at_24fps":step,"peak_local_wrist_bend_deg":bend}
    for name in ("tea","minute","senior","wait"):
        paths=[p/"audio"/(name+".wav") for p in (work,old)]
        assert hashlib.sha256(paths[0].read_bytes()).digest()==hashlib.sha256(paths[1].read_bytes()).digest()
    (work/"acting-check.json").write_text(json.dumps(result,indent=2),encoding="utf8")
    return result

if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("work",type=Path);p.add_argument("previous_work",type=Path)
    a=p.parse_args();print(json.dumps(verify(a.work,a.previous_work),indent=2))
