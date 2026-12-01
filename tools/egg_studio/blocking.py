"""Actor blocking and physical prop paths, in world metres. Targets are finger pads, NOT wrists."""
import math
from mathutils import Euler,Vector
from hand_score import smooth as e,span


def vec(p):return Vector(p)


def pose(shot,t):
    breath=math.sin(t*1.75); weight=math.sin(t*.89+.3)
    x,y,z=0,0,0; turn=0.;lean=.36*breath; chest_yaw=-1.6; head_yaw=.62*weight
    pitch=1.2+.33*breath; head_roll=.55*weight;eye=.55*weight; pan=0.;tilt=0.
    if shot=="tea":
        lift=e(t,.54,1.10);send=span(t,2.37,3.18,3.73,4.53)
        x=-.013*(1-lift)+.027*send;y=-.014*(1-lift)-.054*send
        chest_yaw-=5.5*send; pitch+=5.3*(1-e(t,.36,.88));head_yaw+=3.7*send
        eye-=3.2*(1-e(t,.28,.62));eye+=4.2*span(t,2.35,2.70,3.56,3.89)
        cam=(.035,-.685,1.54);target=(-.028,-.072,1.430)
        pan=e(t,3.12,3.68)*1.29+.010*span(t,3.62,3.74,3.77,3.92)
        tilt=.017*span(t,3.08,3.36,3.51,3.83);lens=24.6
    elif shot=="senior":
        out=e(t,.88,1.80);back=e(t,2.29,3.19)
        step=math.sin(math.pi*out)-math.sin(math.pi*back)
        x=-1.17*(out-back);y=-.018*(out-back)+.017*step
        z=-.032*(abs(math.sin(math.pi*out*2))+abs(math.sin(math.pi*back*2)))-.032*e(t,3.10,3.45)
        turn=-46*(e(t,.67,1.35)-e(t,2.24,3.15))
        head_yaw-=15*span(t,.47,.98,2.30,3.02)
        eye-=5.1*span(t,.39,.63,2.50,3.03);chest_yaw+=4.2*step
        head_roll-=1.9*span(t,3.09,3.34,4.37,4.91)
        cam=(.025,-1.65,1.53);target=(.005,-.07,1.445)
        lens=62+5*e(t,3.26,4.37)
    elif shot=="director":
        lift=e(t,.48,1.27);y=-.012*math.sin(math.pi*lift)
        pitch+=7*span(t,.09,.36,1.03,1.57);eye-=2.7*span(t,.06,.30,.98,1.36)
        chest_yaw+=3*math.sin(math.pi*lift);head_roll+=1.6*lift
        cam=(.034,-1.52,1.49);target=(.03,-.075,1.43);lens=62
    else:
        q=e(t,.39,2.05);spring=e(t,1.83,2.79)
        x=-.27+.52*q-.11*spring;y=-.075+.055*spring;z=-.132+.119*spring
        lean+=12.4*(1-spring);chest_yaw+=7.9*(1-2*q)*(1-spring)
        pitch+=12*(1-e(t,1.69,2.52));head_yaw+=9*(2*q-1)*(1-e(t,2.18,2.72))
        eye+=5.5*(2*e(t,.29,1.69)-1)*(1-e(t,2.03,2.62))
        cam=(.37,-2.48,1.77);target=(-.025,-.18,1.18+.09*e(t,2.08,3.28))
        lens=46.5+3*e(t,2.08,3.28)
    return (x,y,z),turn,(lean,chest_yaw,pitch,head_yaw,head_roll),eye,(cam,target,lens,pan,tilt)


def prop_tracks(shot,t,root):
    """Return transforms plus exact world-space grip/push anchors."""
    tr={};anchor={}
    def obj(name,pos,angles,offset=None):
        mat=Euler(angles).to_matrix();pos=vec(pos);tr[name]=(pos,angles)
        if offset is not None:anchor[name]=pos+mat@vec(offset)
    if shot=="tea":
        lift=e(t,.54,1.12);sip=e(t,3.79,4.24)
        obj("cup",(-.185+.102*lift+.022*sip,-.272+.041*lift,1.111+.282*lift+.105*sip),
            (math.radians(-.6*lift-5.2*sip),math.radians(1.1*lift),math.radians(4*lift)),(-.091,0,.057))
    if shot in ("senior","director"):
        pull=span(t,3.00,3.28,3.83,4.33) if shot=="senior" else 0.
        sway=math.sin((t-2.94)*12)*math.exp(-max(0,t-2.93)*3.0)*e(t,2.82,3.06) if shot=="senior" else 0.
        # Clear the real padded jacket (not its armature's chest plane).
        hang=root@vec((.055,-.252-.023*pull,1.353+.016*pull))
        if shot=="senior" and t<1.93:hang.z-=7.
        obj("badge",hang,(.018*pull,.068*sway+.044*pull,math.atan2(root[1][0],root[0][0])-.021*pull),(.107,-.006,.031))
        if shot=="director":
            lift=e(t,.47,1.28);over=span(t,1.15,1.33,1.40,1.65)
            obj("boss",(.047+.002*lift,-.245-.063*lift,.994+.34*lift+.013*over),
                (-.04*(1-lift),.25*(1-lift)-.052*over,.03),(.111,-.005,.029))
    if shot=="wait":
        q=e(t,.39,2.05);r=.118-.068*q
        tr["wide"]=(.06+.94*q,1,1)
        rr=vec((-.65+1.26*tr["wide"][0],-.46,.844+r))
        tr["roll"]=(rr,(0,9*q,0),(r,.197,r))
        anchor["roll"]=rr+vec((-.38*r,.116,.91*r))
        anchor["stop"]=rr+vec((.34*r,.11,.92*r))
    return tr,anchor


def hand(shot,side,t,a):
    s=-1 if side=="R" else 1; breathe=math.sin(t*1.60+.4*s)
    pos=vec((s*(.327+.003*breathe),-.115-.005*breathe,1.025+.005*breathe))
    roll=s*2.;angles=(.5,0.,s*1.4);target=None;w=0.;kind="index"
    def reach(p,amount):return pos.lerp(vec(p),amount)
    if shot=="tea":
        if side=="R":
            pos=reach((-.26,-.22,1.22),.78);kind="pinch";target=a["cup"];w=e(t,.04,.39)
            roll=-7.-4*e(t,.5,1.1);angles=(-2.,.5,3.)
        else:
            lift=span(t,.70,1.19,2.19,2.51)
            pos=reach((.235,-.30,1.307),lift)
            target=vec((.123,-.606,1.485)); w=span(t,2.55,3.19,3.50,4.09)
            roll=4+7*lift;angles=(3.*w,-.5,-3.*w)
    elif shot=="senior":
        if side=="R":
            beat=span(t,.015,.33,.68,.99)
            pos=reach((-.175,-.245,1.312),beat)
            pos.y-=.079*math.sin(math.pi*e(t,.85,1.67))-.053*math.sin(math.pi*e(t,2.36,3.08))
            roll=-4.-8*beat;angles=(-3*beat,.5,3*beat)
        else:
            pos.y-=.060*math.sin(math.pi*e(t,2.30,3.03))
            kind="pinch";target=a["badge"];w=span(t,2.67,3.20,3.90,4.44)
            roll=3+7*w;angles=(2*w,0,-3*w)
    elif shot=="director":
        if side=="L":
            kind="pinch";target=a["boss"];w=e(t,.07,.43);roll=4.+5*w;angles=(1.6*w,0,-3*w)
        else:
            pos.y-=.032*span(t,.22,.71,1.36,1.80)
    else:
        kind="press"
        if side=="R":
            target=a["roll"];w=span(t,-.12,.25,1.05,1.39)
            pos=reach((-.319,-.222,1.10),w)
            roll=-6.-5*w;angles=(-3*w,0,3*w)
        else:
            hold=span(t,1.18,1.65,2.20,2.65)
            # Catch the near end, then flatten one baffle instead of crossing through the roll.
            catch=a["stop"].lerp(vec((.395,-.346,.904)),e(t,2.00,2.28))
            target=catch;w=hold;roll=4.+6*w;angles=(2*w,0,-3.5*w)
    return pos,roll,angles,target,w,kind
