"""Offline Blender job. Open the packed B performance blend; never save the source."""
import argparse
import math
from pathlib import Path
import sys
import wave
import bpy
from mathutils import Vector
import numpy as np

sys.dont_write_bytecode = True
sys.path.insert(0,str(Path(__file__).resolve().parent))
from cues import FPS, FRAMES, DIALOGUE


def ease(t,a,b):
    u=max(0.,min(1.,(t-a)/(b-a)))
    return u*u*(3-2*u)


def key(obj,prop,value,f):
    setattr(obj,prop,value)
    obj.keyframe_insert(data_path=prop,frame=f)


def main():
    p=argparse.ArgumentParser()
    for k in ("stage","profile","output","audio"):p.add_argument("--"+k,type=Path,required=True)
    p.add_argument("--shot", choices=tuple(FRAMES), required=True)
    p.add_argument("--font", type=Path);p.add_argument("--proof",action="store_true")
    a=p.parse_args(sys.argv[sys.argv.index("--")+1:])
    sys.path[:0]=[str(Path(__file__).resolve().parent),str(Path(__file__).resolve().parents[2]/"performance_rev2"),
                  str(a.stage/"src"),str(a.profile/"work")]
    import body,sets,props
    from build_loop import build
    sc=bpy.context.scene; shot=a.shot; frames=FRAMES[shot]
    hold={}
    def setup(sc,arm,keys,eye):
        hold.update(arm=arm,keys=keys,eye=eye)
    build(sc,512,12,frame_count=frames,choreograph=setup)
    sc.render.fps=FPS; sc.frame_end=frames
    sc.view_settings.exposure=-.16
    sc.camera.data.dof.use_dof=False
    sc.camera.data.clip_start=.04; sc.camera.data.clip_end=30
    arm=hold["arm"]
    for ob in arm.children:
        for mod in ob.modifiers:
            if mod.type=="ARMATURE":mod.use_deform_preserve_volume=True
    # Cooler practical on the coat, readable warm light on the physical gag.
    sets.area("Landing / broad bounce",(-.65,-1.20,1.96),(-.14,-.2,1.30),30,(.73,.85,.91),1.15,.84)
    sets.area("Landing / bench practical",(.73,-.85,1.71),(.13,-.33,.98),19,(1.,.67,.40),.71,.66)
    if shot=="wait":
        concrete=sets.paint("Landing / worn slab",(.088,.109,.108),.84,noise=3.2)
        sets.box("Platform floor",(0,0,-.10),(12,10,.18),concrete,.008)
        sets.box("Landing return",(-1.54,.05,1.40),(.14,2,2.82),concrete,.009)
    env=np.zeros(frames+2)
    for start,name in DIALOGUE[shot]:
        with wave.open(str(a.audio/(name+".wav"))) as src:
            y=np.frombuffer(src.readframes(src.getnframes()),dtype="<i2").astype(float)/32768;sr=src.getframerate()
        for i in range(frames):
            j=round((i/FPS-start)*sr)
            if 0<=j<len(y):
                rms=float(np.mean(y[j:j+sr//FPS]**2))**.5
                env[i+1]=min(1.,rms*9.)
    cup=props.mug() if shot=="tea" else None
    if shot in ("senior","director"):
        badge=props.badge("СТАРШИЙ",props.font_for_label(a.font))
        if shot=="director":boss=props.badge("ДИРЕКТОР",props.font_for_label(a.font),lanyard=False)
    if shot=="wait":bag,roller=props.bench_and_bag()
    if shot=="tea":
        tray=sets.paint("Chipped enamel tea ledge",(.073,.105,.10),.52,.32,noise=10)
        sets.box("Tea ledge",(-.348,-.211,1.096),(.48,.24,.03),tray,.009)
        # A recognisable physical wall stays in frame after he turns the phone.
        wall=sets.paint("Stair landing / painted concrete",(.16,.185,.17),.88,noise=3.9)
        enamel=sets.paint("Service panel enamel",(.13,.24,.21),.53,.33,noise=10)
        sets.box("Return wall",(1.18,-.33,1.3),(.10,3.1,2.6),wall)
        sets.box("Fuse cabinet",(1.098,-.36,1.54),(.064,.56,.52),enamel,.015)
        sets.area("Indirect light on wall",(.55,-1.07,1.95),(1.05,-.35,1.55),22,(.72,.82,.77),.82,.6)
    out=a.output.resolve()/shot;out.mkdir(exist_ok=True,parents=True)
    scene_props={"cup":cup}
    if shot in ("senior","director"):scene_props["badge"]=badge
    if shot=="director":scene_props["boss"]=boss
    if shot=="wait":scene_props.update(bag=bag,roller=roller)
    from take_job import bake
    bake(sc,shot,frames,hold,scene_props,env,out)
    sc.render.image_settings.file_format="JPEG";sc.render.image_settings.color_mode="RGB"
    sc.render.image_settings.quality=94;sc.render.use_overwrite=False
    if a.proof:
        for f in {"tea":(1,12,41,71,81,111),"senior":(8,15,46,76,84,121),
                  "director":(4,14,22,33,43,60),"wait":(2,12,21,34,46,57)}[shot]:
            sc.frame_set(f);sc.render.filepath=str(out/f"proof-{f:03}.jpg");bpy.ops.render.render(write_still=True)
    else:
        sc.frame_set(1);sc.render.filepath=str(out/"f-");bpy.ops.render.render(animation=True)


if __name__=="__main__":main()
