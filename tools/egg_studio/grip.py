"""Drive B's fitted, skinned hands using measured pads, not the armature wrist origin."""
import numpy as np
from mathutils import Matrix,Vector
from hand_score import DIGITS
import body


class Hand:
    def __init__(self,scene,side):
        self.side=side
        self.obj=scene.objects["anatomy_hand_"+side.lower()]
        self.keys,_=body._finger_shapes(self.obj)
        basis=body._coordinates(self.obj.data.shape_keys.key_blocks["Basis"])
        delta={d:body._coordinates(k)-basis for d,k in self.keys.items()}
        self.ids={}
        for d,a in delta.items():
            candidates=np.flatnonzero(np.linalg.norm(a,axis=1)>.0008)
            self.ids[d]=candidates[basis[candidates,2]<=np.percentile(basis[candidates,2],16)]
        sign=-1 if side=="R" else 1
        # The original curl does not oppose the thumb to the index. Add a
        # distal-only pinch, weighted by the original skin artist's curl masks.
        off=np.zeros_like(basis)
        for d,shift in (("thumb",(sign*.0155,-.009,-.0235)),("index",(-sign*.0095,.007,.0135))):
            amp=np.linalg.norm(delta[d],axis=1)
            weight=np.clip(amp/max(.001,float(np.median(amp[self.ids[d]]))),0,1)
            weight*=weight*(3.-2.*weight)
            off+=weight[:,None]*np.array(shift,dtype=basis.dtype)
        self.op=self.obj.shape_key_add(name="Performance thumb opposition",from_mix=False)
        self.op.relative_key=self.obj.data.shape_keys.key_blocks["Basis"]
        self.op.data.foreach_set("co",np.ascontiguousarray(basis+off).ravel())
        mods=[basis,*[delta[d] for d in DIGITS],off]
        self.arr={d:np.stack([m[idx].mean(0) for m in mods]) for d,idx in self.ids.items()}
        self.pads={}

    def fingers(self,values,pinch,f):
        for d,v in zip(DIGITS,values):
            k=self.keys[d];k.value=v;k.keyframe_insert(data_path="value",frame=f)
        self.op.value=pinch;self.op.keyframe_insert(data_path="value",frame=f)
        weights=np.array((1.,*values,pinch))
        self.pads={d:Vector(weights @ a) for d,a in self.arr.items()}

    def surface(self,kind):
        if kind=="pinch":return (self.pads["thumb"]+self.pads["index"])*.5
        if kind=="press":return self.pads["index"]*.6+self.pads["middle"]*.4
        return self.pads["index"]

    def solved(self,arm,rest,world,f,prior,root,wrist,roll,angles,target,blend,kind):
        """Keep the parent's anatomical elbow bend plane; correct wrist *translation* by IK, not wrist angle."""
        hand="Hand_"+self.side;base=Vector(wrist);local=self.surface(kind)
        def solve(w):
            body._arm_frame(arm,rest,world,f,prior,self.side,(1.,w,roll,angles))
            return world[hand] @ rest[hand].inverted() @ local
        p=solve(base)
        if target is not None and blend>.00001:
            dest=p.lerp(root.inverted()@Vector(target),blend)
            # The skinned fingertip is offset along the rotating last link:
            # translating the wrist by the full residual oscillates around tight grips.
            # Damped local least squares, with a preserving line search.
            best=(dest-p).length
            for seed in (getattr(self,"last",base),dest+Vector((0,.046,.106)),dest+Vector((0,-.03,.082))):
                pp=solve(seed);err=(dest-pp).length
                if err+.0006<best:base,p,best=seed.copy(),pp,err
            for _ in range(10):
                if best<.00035:break
                h=.0012
                cols=[]
                for dx in ((h,0,0),(0,h,0),(0,0,h)):
                    cols.append(tuple((solve(base+Vector(dx))-p)/h))
                J=np.array(cols).T
                step=Vector(np.linalg.solve(J.T@J+np.eye(3)*.003,J.T@np.array(dest-p)))
                if step.length>.065:step=step.normalized()*.065
                for scale in (1.,.5,.25,.125):
                    candidate=base+step*scale;pp=solve(candidate);err=(dest-pp).length
                    if err+.000005<best:
                        base,p,best=candidate,pp,err;break
                else:break
            p=solve(base)
        self.last=base.copy()
        return root@p

    def evaluated(self,deps,kind):
        ob=self.obj.evaluated_get(deps)
        mesh=ob.data
        coords=np.empty(len(mesh.vertices)*3,dtype=np.float32)
        mesh.vertices.foreach_get("co",coords)
        def pad(d):
            indices=self.ids[d]
            return ob.matrix_world@Vector(coords.reshape(-1,3)[indices].mean(0))
        if kind=="pinch":
            thumb,index=pad("thumb"),pad("index")
            return (thumb+index)*.5,(thumb-index).length
        if kind=="press":return pad("index")*.6+pad("middle")*.4,None
        return pad("index"),None
