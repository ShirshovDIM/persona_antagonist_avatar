"""Bake layered body, independent fingers and contact checks into the current in-memory scene."""
import json
import math
from mathutils import Matrix,Vector
import bpy
import body,sets
from cues import FPS
from hand_score import take,span
import blocking
from grip import Hand


def key(obj,prop,value,f):
    setattr(obj,prop,value);obj.keyframe_insert(data_path=prop,frame=f)


def bake(sc,shot,frames,hold,props,energy,out):
    arm=hold["arm"]; rest={b.name:b.matrix_local.copy() for b in arm.data.bones}
    prior={}; hands={s:Hand(sc,s) for s in body.SIDES}; audit=[]
    for f in range(1,frames+1):
        t=(f-1)/FPS
        xyz,turn,m,eye,camera=blocking.pose(shot,t)
        root=Matrix.Translation(Vector(xyz))@Matrix.Rotation(math.radians(turn),4,"Z")
        tr,anchor=blocking.prop_tracks(shot,t,root)
        for name in ("cup","badge","boss"):
            if name in tr:
                pos,ang=tr[name]
                key(props[name],"location",pos,f);key(props[name],"rotation_euler",ang,f)
        if "roll" in tr:
            pos,ang,scale=tr["roll"];key(props["roller"],"location",pos,f)
            key(props["roller"],"rotation_euler",ang,f);key(props["roller"],"scale",scale,f)
            key(props["bag"],"scale",tr["wide"],f)
        key(arm,"location",xyz,f);key(arm,"rotation_euler",(0,0,math.radians(turn)),f)
        lean,twist,pitch,yaw,headroll=m
        world={"Pelvis":rest["Pelvis"],"Spine":rest["Spine"]}
        for name,angles in (("Chest",(lean,twist,0)),("Neck",(.30*pitch,.30*yaw,.24*headroll)),
                            ("Head",(.70*pitch,.70*yaw,.76*headroll))):
            body._write(name,arm,world,body._neutral(name,arm,rest,world),body._local_angles(*angles),f,prior)
        for side,h in hands.items():
            vs,pinch=take(shot,side,t);h.fingers(vs,pinch,f)
            wrist,roll,ang,target,weight,kind=blocking.hand(shot,side,t,anchor)
            pt=h.solved(arm,rest,world,f,prior,root,wrist,roll,ang,target,weight,kind)
            if weight>.99 and target is not None and (f%3==0):
                audit.append((f,side,kind,target.copy(),round(1000*(pt-target).length,2)))
        key(hold["eye"],"default_value",eye,f)
        key(hold["keys"]["AF_Jaw"],"value",.105*energy[f],f)
        key(hold["keys"]["AF_Press"],"value",.105-.055*energy[f],f)
        blink=span(t,1.86,1.93,1.96,2.04) if shot=="tea" else span(t,2.23,2.29,2.32,2.42)
        key(hold["keys"]["AF_LidTension"],"value",.14+.31*blink+.026*math.sin(t*1.3),f)
        key(hold["keys"]["AF_Brow_L"],"value",.10+.09*span(t,2.60,3.03,3.37,3.76),f)
        cam,target,lens,pan,tilt=camera;sc.camera.location=cam;sets.aim(sc.camera,target)
        sc.camera.rotation_euler.z-=pan;sc.camera.rotation_euler.y+=tilt
        sc.camera.keyframe_insert(data_path="rotation_euler",frame=f);key(sc.camera.data,"lens",lens,f)
    samples=[]
    for f,side,kind,target,rig_error in audit:
        sc.frame_set(f); deps=bpy.context.evaluated_depsgraph_get()
        pt,opening=hands[side].evaluated(deps,kind)
        samples.append({"frame":f,"side":side,"pad":kind,"error_mm":round(1000*(pt-target).length,2),
                        "rig_error_mm":rig_error,"opening_mm":None if opening is None else round(opening*1000,2)})
    (out/"contacts.json").write_text(json.dumps(samples,indent=1),encoding="utf8")
    # Local-space checks catch IK branch flips even when the prop appears glued
    # to a fingertip. They exclude the actor walking out of the senior shot.
    joints={s:{"max_elbow_step_deg":0,"max_wrist_bend_deg":0,"max_wrist_step_mm":0} for s in body.SIDES}
    last={}
    for f in range(1,frames+1):
        sc.frame_set(f)
        for s in body.SIDES:
            fore=arm.pose.bones["Forearm_"+s];hand=arm.pose.bones["Hand_"+s]
            w=hand.matrix.translation;axis=(w-fore.matrix.translation).normalized()
            log=joints[s]
            q=hand.rotation_quaternion
            bend=math.degrees(2*math.acos(min(1,abs(q.normalized().w))))
            log["max_wrist_bend_deg"]=max(log["max_wrist_bend_deg"],round(bend,2))
            if s in last:
                delta=round(math.degrees(axis.angle(last[s][0],0.)),2)
                if delta>log["max_elbow_step_deg"]:log.update(max_elbow_step_deg=delta,elbow_frame=f)
                log["max_wrist_step_mm"]=max(log["max_wrist_step_mm"],round(1000*(w-last[s][1]).length,2))
            last[s]=(axis.copy(),w.copy())
    (out/"joints.json").write_text(json.dumps(joints,indent=1),encoding="utf8")
    sc.frame_set(1)
