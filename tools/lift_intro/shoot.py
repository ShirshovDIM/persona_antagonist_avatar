"""Run in a fresh Blender on the original unposed Antagonist B. No video inputs or stock actions."""
import argparse
import json
import math
from pathlib import Path
import sys
import wave
import bpy
import numpy as np
from mathutils import Matrix, Vector

FPS, FRAMES = 24, 228


def s(t,a,b):
    v=max(0.,min(1.,(t-a)/(b-a)))
    return v*v*(3.-2.*v)


def beat(t,a,b,c,d):
    return s(t,a,b)*(1.-s(t,c,d))


def key(obj, prop, val, frame):
    setattr(obj,prop,val)
    obj.keyframe_insert(data_path=prop,frame=frame)


def point(a,b,w):
    return Vector(a).lerp(Vector(b),w)


def gaze(head):
    # The eyes are painted into the original 2048x1024 atlas. Confine the
    # 2-D eye lead to the two eye apertures; the knit and silhouette stay put.
    tree=head.data.materials[0].node_tree;new=tree.nodes.new;link=tree.links.new
    tex=next(n for n in tree.nodes if n.type=="TEX_IMAGE")
    uv=new("ShaderNodeUVMap");uv.uv_map=head.data.uv_layers.active.name
    low=[]
    for x in (926.5,1121.5):
        sub=new("ShaderNodeVectorMath");sub.operation="SUBTRACT";link(uv.outputs[0],sub.inputs[0])
        sub.inputs[1].default_value=(x/2048,545.5/1024,0)
        mul=new("ShaderNodeVectorMath");mul.operation="MULTIPLY";link(sub.outputs[0],mul.inputs[0])
        mul.inputs[1].default_value=(2048/38,1024/14,0)
        length=new("ShaderNodeVectorMath");length.operation="LENGTH";link(mul.outputs[0],length.inputs[0])
        fall=new("ShaderNodeMapRange");fall.interpolation_type="SMOOTHERSTEP";fall.clamp=True
        fall.inputs["From Min"].default_value=.42;fall.inputs["To Min"].default_value=1
        fall.inputs["To Max"].default_value=0;link(length.outputs["Value"],fall.inputs["Value"]);low.append(fall)
    maximum=new("ShaderNodeMath");maximum.operation="MAXIMUM"
    for i,n in enumerate(low):link(n.outputs[0],maximum.inputs[i])
    shift=new("ShaderNodeCombineXYZ");scale=new("ShaderNodeVectorMath");scale.operation="SCALE"
    link(shift.outputs[0],scale.inputs[0]);link(maximum.outputs[0],scale.inputs["Scale"])
    add=new("ShaderNodeVectorMath");add.operation="ADD";link(uv.outputs[0],add.inputs[0])
    link(scale.outputs[0],add.inputs[1]);link(add.outputs[0],tex.inputs["Vector"])
    return shift


def speech(folder):
    env=np.zeros(FRAMES+1)
    for line,start in (("hold",2.96),("button",6.34)):
        with wave.open(str(folder/(line+".wav"))) as w:
            assert w.getnchannels()==1 and w.getsampwidth()==2
            y=np.frombuffer(w.readframes(w.getnframes()),dtype="<i2").astype(float)/32768
            sr=w.getframerate()
        for f in range(1,FRAMES+1):
            j=round(((f-1)/FPS-start)*sr)
            if 0<=j<len(y):env[f]=min(1.,9*np.mean(y[j:j+sr//FPS]**2)**.5)
    return env


def photography(sc):
    import sets
    world=bpy.data.worlds.new("Diffuse daylight");sc.world=world;world.use_nodes=True
    bg=world.node_tree.nodes["Background"]
    bg.inputs["Color"].default_value=(.69,.67,.65,1);bg.inputs["Strength"].default_value=.24
    sc.render.engine="BLENDER_EEVEE";sc.view_settings.view_transform="AgX"
    sc.view_settings.look="AgX - Medium High Contrast";sc.view_settings.exposure=-.52
    sets.area("Landing skylight",(-1.10,-2.18,2.56),(.02,.08,1.13),155,(1.,.92,.81),1.56,1.34)
    sets.area("Neutral return",(.93,-1.10,1.75),(0,0,1.27),48,(.87,.91,1.),1.10,1.12)
    sets.area("Inside car",(-.24,.56,2.03),(0,-.15,1.02),56,(1.,.87,.72),.91,.40)
    sets.area("Diffuse jamb reflection",(-.20,-.91,1.96),(.54,-.11,1.19),12,(1.,.97,.93),.64,.21)
    data=bpy.data.cameras.new("Lift cinematography"); cam=bpy.data.objects.new("Viewer",data)
    sc.collection.objects.link(cam);sc.camera=cam;data.clip_start=.035;data.clip_end=25
    data.dof.use_dof=False
    sc.render.fps=FPS;sc.render.fps_base=1;sc.frame_start=1;sc.frame_end=FRAMES
    sc.render.resolution_x=720;sc.render.resolution_y=900;sc.render.resolution_percentage=100
    sc.render.film_transparent=False;sc.render.use_sequencer=False;sc.render.use_motion_blur=False
    sc.render.image_settings.media_type="IMAGE";sc.render.image_settings.file_format="JPEG"
    sc.render.image_settings.color_mode="RGB";sc.render.image_settings.quality=94
    return cam


def camera(sc,t,f):
    import sets
    if t<2.50:
        a=s(t,0,2.50)
        pos=point((-.15,-2.95,1.50),(-.035,-1.96,1.55),a)
        pos.z+=.010*math.sin(t*10)*math.sin(math.pi*a)
        target=point((.025,0,1.33),(.055,0,1.415),a);lens=34.
    elif t<3.79:
        a=s(t,2.5,4.0)
        pos=point((-.09,-1.11,1.675),(-.076,-1.05,1.665),a)
        target=(.067,-.06,1.576);lens=56.
    elif t<5.79:
        a=s(t,3.79,5.79)
        pos=point((.135,-.76,1.33),(.172,-.747,1.309),a)
        target=(.505,-.174,1.18);lens=49.
    else:
        a=s(t,7.05,9.24)
        pos=point((.02,-2.01,1.57),(.01,-2.28,1.62),a)
        target=point((.05,-.04,1.46),(0,-.49,1.88),a);lens=40.
    key(sc.camera,"location",pos,f);sets.aim(sc.camera,target)
    sc.camera.keyframe_insert(data_path="rotation_euler",frame=f);key(sc.camera.data,"lens",lens,f)


def bake(sc,a):
    import body, face
    from grip import Hand
    from set_build import build,N,U,PLATE,CLOSE
    arm=sc.objects["Antagonist_B"]
    if arm.animation_data and arm.animation_data.action:raise ValueError("Use the unposed source actor")
    for ob in arm.children:
        for mod in ob.modifiers:
            if mod.type=="ARMATURE":mod.use_deform_preserve_volume=True
    camera_ob=photography(sc)
    doors,digits,ring,plunger=build()
    _,keys,_=face._prepare_mask(sc);eyes=gaze(sc.objects["HeadUV"]);hands={side:Hand(sc,side) for side in ("L","R")}
    rest={b.name:b.matrix_local.copy() for b in arm.data.bones};prior={};contacts={}
    env=speech(a.audio);em=ring.node_tree.nodes["Principled BSDF"].inputs["Emission Strength"]
    for f in range(1,FRAMES+1):
        t=(f-1)/FPS;breathe=math.sin(t*1.77)
        noticed=s(t,.51,1.10)
        glance=beat(t,3.45,4.36,5.01,5.73)
        retort=beat(t,6.18,6.50,7.11,7.52)
        look=beat(t,3.31,3.47,5.0,5.27)
        key(eyes.inputs["X"],"default_value",(-2.7*(1.-s(t,.44,.57))+4.6*look)/2048,f)
        key(eyes.inputs["Y"],"default_value",(1.25*look+.6*(1.-noticed))/1024,f)
        xyz=(.07+.016*glance,-.005-.007*noticed,0.)
        key(arm,"location",xyz,f)
        root=Matrix.Translation(Vector(xyz))
        world={"Pelvis":rest["Pelvis"],"Spine":rest["Spine"]}
        pitch=4.8*(1.-noticed)+8*glance-.9*retort
        yaw=-9.*(1.-noticed)+24.*glance-2.0*noticed
        roll=1.1*noticed-2.6*retort
        for name,angles in (("Chest",(.45*breathe,2.+3.5*glance,-.7)),
                            ("Neck",(.30*pitch,.32*yaw,.30*roll)),("Head",(.70*pitch,.68*yaw,.70*roll))):
            body._write(name,arm,world,body._neutral(name,arm,rest,world),body._local_angles(*angles),f,prior)
        reach=beat(t,3.98,4.89,7.05,7.74)
        press=beat(t,4.92,5.06,7.01,7.17)
        for side,h in hands.items():
            if side=="L":
                v=[v+(p-v)*s(reach,delay,1.0) for v,p,delay in zip((.18,.23,.25,.31,.34),
                       (.38,.012,.63,.64,.64),(.06,.02,.12,.17,.22))]
                h.fingers(v,0.,f)
                wrist=point((.325,-.113,1.004+.004*breathe),(.427,-.241,1.279),reach)
                # The measured index patch is inside the finger, not the first bit of skin that touches steel.
                target=CLOSE+N*(.024-.0038*press)
                h.solved(arm,rest,world,f,prior,root,wrist,-63*reach,(-8*reach,2*reach,12*reach),target,reach,"index")
                if press>.99 and f%4==0:contacts[f]=target.copy()
            else:
                shrug=beat(t,2.56,2.96,3.13,3.61)+.37*retort
                h.fingers((.23,.19-.07*shrug,.26-.07*shrug,.29-.06*shrug,.34-.05*shrug),0.,f)
                wrist=point((-.259,-.155,1.036+.004*breathe),(-.241,-.200,1.113),shrug)
                h.solved(arm,rest,world,f,prior,root,wrist,5*shrug,(1.,0.,-2.),None,0.,"index")
        blink=beat(t,1.64,1.70,1.74,1.84)+beat(t,5.62,5.68,5.71,5.82)
        for name,v in (("AF_Jaw",.095*env[f]),("AF_Press",.102-.04*env[f]),
                       ("AF_LidTension",.10+.35*blink+.09*glance),("AF_Brow_L",.13+.15*retort),
                       ("AF_Corner_L",.045+.085*retort)):
            key(keys[name],"value",v,f)
        key(em,"default_value",.005+3.2*press,f);key(plunger,"location",-N*(.0038*press),f)
        closed=s(t,5.58,8.12)
        for door,side in doors:key(door,"location",(side*(1.188+(.392-1.188)*closed),0,0),f)
        for i,d in enumerate(digits):key(d,"hide_render",i not in ((1,2) if t<8.63 else (0,1,6,4,3)),f)
        camera(sc,t,f)
    errors=[];skin_gaps=[]
    for f,target in contacts.items():
        sc.frame_set(f)
        deps=bpy.context.evaluated_depsgraph_get()
        pad,_=hands["L"].evaluated(deps,"index")
        errors.append(round(1000*(pad-target).length,2))
        ob=hands["L"].obj.evaluated_get(deps)
        coords=np.empty(3*len(ob.data.vertices),dtype=np.float32);ob.data.vertices.foreach_get("co",coords)
        mat=np.array(ob.matrix_world);r=coords.reshape(-1,3)@mat[:3,:3].T+mat[:3,3]-np.array(PLATE)
        cap=np.hypot(r@np.array(U)-.088,r[:,2])<.044
        skin_gaps.append(round(float(1000*(np.min(r[cap]@np.array(N))-(.042-.0038))),2))
    sc.frame_set(1)
    (a.output/"contact.json").write_text(json.dumps({"frames":list(contacts),"pad_error_mm":errors,"skin_to_cap_mm":skin_gaps,
        "fps":FPS,"duration":FRAMES/FPS},indent=1),encoding="utf-8")
    if not errors or max(errors)>15 or min(skin_gaps)<-3.5 or max(skin_gaps)>4:
        raise ValueError(f"Check practical button contact (mm): {errors}, {skin_gaps}")


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for name in ("stage","audio","output"):p.add_argument("--"+name,type=Path,required=True)
    p.add_argument("--proof",action="store_true");a=p.parse_args(sys.argv[sys.argv.index("--")+1:])
    here=Path(__file__).resolve().parent;repo=here.parents[1]
    sys.path[:0]=[str(here),str(repo/"performance_rev2"),str(repo/"tools/egg_studio"),str(a.stage.resolve()/"src")]
    a.output=a.output.resolve();a.output.mkdir(parents=True,exist_ok=False)
    sc=bpy.context.scene;bake(sc,a)
    sc.eevee.taa_render_samples=10 if a.proof else 40
    if a.proof:
        sc.render.resolution_percentage=65
        for f in (1,43,72,104,125,147,167,183,219):
            sc.frame_set(f);sc.render.filepath=str(a.output/f"proof-{f:03}.jpg");bpy.ops.render.render(write_still=True)
    else:
        sc.render.filepath=str(a.output/"f-");bpy.ops.render.render(animation=True)


if __name__=="__main__":
    sys.dont_write_bytecode=True
    main()
