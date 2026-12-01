"""Hand acting score in seconds. Finger order is always thumb, index, middle, ring, little."""
import math

DIGITS=("thumb","index","middle","ring","little")
REST=(.19,.145,.22,.28,.315)
OPEN=(.115,.065,.105,.16,.22)
MUG=(.58,.61,.57,.43,.33)
PINCH=(.535,.60,.39,.34,.40)
POINT=(.35,.055,.48,.52,.48)
CLOTH=(.47,.48,.53,.45,.39)
PALM=(.18,.085,.12,.155,.21)
# Fingertips touch in sequence. The thumb locks after the finger pads; on
# release the thumb lets go first. No independent periodic twitch per finger.
CLOSE=(.094,0,.026,.058,.080)
LETGO=(0,.030,.049,.072,.09)


def smooth(t,a,b):
    u=min(1.,max(0.,(t-a)/(b-a)));return u*u*(3.-2.*u)


def span(t,a,b,c,d):return smooth(t,a,b)*(1.-smooth(t,c,d))


def staged(t,shows):
    values=list(REST)
    for start,duration,pose,reverse in shows:
        for i,delay in enumerate(LETGO if reverse else CLOSE):
            m=smooth(t,start+delay,start+delay+duration)
            values[i]+=(pose[i]-values[i])*m
    return tuple(values)


def take(shot,side,t):
    score={
      ("tea","R"):((-.25,.22,OPEN,True),(.15,.29,MUG,False),(1.30,.31,(.55,.55,.52,.40,.32),True),
                   (3.58,.27,MUG,False)),
      ("tea","L"):((.78,.35,PALM,True),(1.95,.34,REST,False),(2.55,.29,POINT,False),
                   (3.13,.18,(.40,.32,.27,.24,.25),False),(3.84,.37,REST,True)),
      ("senior","R"):((.04,.26,POINT,False),(.75,.26,REST,True),(2.40,.30,OPEN,True),(3.29,.28,REST,False)),
      ("senior","L"):((.74,.31,OPEN,True),(2.74,.31,PINCH,False),(3.98,.32,REST,True)),
      ("director","L"):((-.12,.19,OPEN,True),(.14,.25,PINCH,False),(1.52,.32,(.49,.57,.34,.30,.35),False)),
      ("director","R"):((.21,.26,(.24,.13,.18,.25,.29),True),(1.23,.39,REST,False)),
      ("wait","R"):((-.19,.19,OPEN,True),(.12,.24,CLOTH,False),(.95,.30,PALM,True),
                    (1.62,.42,REST,False)),
      ("wait","L"):((.45,.32,PALM,True),(1.36,.23,CLOTH,False),(1.95,.32,PALM,True),
                    (2.48,.40,REST,False)),
    }
    vals=staged(t,score[(shot,side)])
    pinch=({("tea","R"):.46*smooth(t,.17,.51),("senior","L"):.93*span(t,2.85,3.20,3.98,4.37),
            ("director","L"):.96*smooth(t,.17,.49)}).get((shot,side),0.)
    return vals,pinch


def live(style,side,t,first,second):
    """Single purposeful thought-beat for a generated circle; never flap on every audio sample."""
    lead="L" if style=="irony" else "R"
    if side!=lead:
        return staged(t,((first-.12,.39,(.19,.11,.17,.245,.295),True),(second+.12,.46,REST,False)))
    if style=="cold":
        return staged(t,((first-.31,.34,(.23,.15,.22,.29,.35),False),
                         (second-.13,.32,(.42,.36,.40,.43,.39),False),(second+.42,.50,REST,True)))
    if style=="proof":
        return staged(t,((first-.27,.22,POINT,False),(second-.27,.24,(.32,.11,.085,.45,.44),True),
                         (second+.33,.50,REST,False)))
    return staged(t,((first-.22,.30,OPEN,True),(second-.24,.29,(.34,.21,.33,.38,.42),False),
                     (second+.36,.49,REST,True)))


def animate_live(scene,mode,timing):
    """Layer only the original five flex shapes; preserve B's existing sleeve/wrist IK."""
    import body
    frames=timing["frames"];fps=timing["fps"]
    first,second=body._normalize_cues(timing["cue_seconds"],(frames-1)/fps)
    for side in ("R","L"):
        keys=scene.objects["anatomy_hand_"+side.lower()].data.shape_keys.key_blocks
        for f in range(1,frames+1):
            for digit,v in zip(DIGITS,live(mode,side,(f-1)/fps,first,second)):
                k=keys["Performance flex "+digit];k.value=v;k.keyframe_insert(data_path="value",frame=f)
    scene.frame_set(1)
