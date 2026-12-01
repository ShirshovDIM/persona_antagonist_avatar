"""Camera-size practical props, built around B; all distances in metres."""
import math
from pathlib import Path
import bpy
import sets


def empty(name, pos=(0, 0, 0)):
    obj = bpy.data.objects.new(name, None)
    bpy.context.scene.collection.objects.link(obj)
    obj.location = pos
    return obj


def stroke(name, points, width, mat, parent=None):
    c = bpy.data.curves.new(name, "CURVE")
    c.dimensions = "3D"
    c.bevel_depth, c.bevel_resolution, c.resolution_u = width, 3, 12
    s = c.splines.new("POLY")
    s.points.add(len(points)-1)
    for p, xyz in zip(s.points, points):
        p.co = (*xyz, 1)
    ob = bpy.data.objects.new(name, c)
    bpy.context.scene.collection.objects.link(ob)
    c.materials.append(mat)
    ob.parent = parent
    return ob


def rings(name, sections, mat, parent, segments=64):
    verts, faces = [], []
    for z, r in sections:
        for i in range(segments):
            a = i * math.tau / segments
            verts.append((r*math.cos(a), r*math.sin(a), z))
    for j in range(len(sections)-1):
        for i in range(segments):
            a, b = j*segments+i, j*segments+(i+1)%segments
            faces.append((a, b, b+segments, a+segments))
    m = bpy.data.meshes.new(name)
    m.from_pydata(verts, [], faces); m.update()
    ob = bpy.data.objects.new(name, m)
    bpy.context.scene.collection.objects.link(ob)
    ob.parent = parent; m.materials.append(mat)
    for face in m.polygons: face.use_smooth = True
    return ob


def mug():
    cup = empty("Enamel mug / grip")
    glaze = sets.paint("Old ivory enamel", (.67,.53,.32), .32, .095)
    rim = sets.paint("Midnight cobalt enamel", (.015,.05,.075), .27, .30)
    tea = sets.paint("Black tea", (.105,.033,.008), .16)
    rings("Enamel cup", [(0,.001),(0,.045),(.007,.051),(.10,.055),(.107,.053),(.105,.049),(.014,.044),(.014,.001)],glaze,cup)
    rings("Rolled enamel lip",[(.097,.054),(.1,.0565),(.106,.0565),(.109,.0535),(.105,.050)],rim,cup)
    rings("Reflection on tea",[(.091,.05),(.092,.048),(.092,.0001)],tea,cup)
    handle=[(-.043-.049*math.sin(math.pi*i/36),0,.056+.032*math.cos(math.pi*i/36)) for i in range(37)]
    stroke("Mug handle",handle,.0067,glaze,cup)
    return cup


def font_for_label(custom=None):
    for candidate in (custom, Path("C:/Windows/Fonts/arialbd.ttf"),Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf")):
        if candidate and Path(candidate).is_file():
            return bpy.data.fonts.load(str(candidate),check_existing=True)
    raise RuntimeError("Supply a Cyrillic bold font via --font")


def badge(title, font, *, lanyard=True):
    badge = empty("Badge holder / "+title)
    iron = sets.paint(title+" / holder", (.022,.041,.045),.36,.45)
    ivory = sets.paint(title+" / stock", (.82,.74,.53),.55,emission=((.73,.62,.40),.18))
    ink = sets.paint(title+" / ink", (.008,.016,.018),.76)
    red = sets.paint(title+" / oxide", (.52,.09,.028),.59)
    for obj in (sets.box("Punched holder",(0,0,0),(.253,.012,.093),iron,.005),
                sets.box("Ivory insert",(0,-.007,0),(.244,.006,.081),ivory,.002),
                sets.box("Red inventory stripe",(-.113,-.011,0),(.007,.002,.076),red)):
        obj.parent=badge
    ob=sets.textplate(title,(.003,-.012,-.011),.045,ink)
    ob.data.font=font; ob.data.space_character=.96; ob.parent=badge
    for x in ((-.086,.086) if lanyard else ()):
        stroke("Cord",[(x,0,.044),(x*.90,.033,.111),(x*.82-.012,.074,.163),
                       (x*.66-.045,.135,.192),(x*.58-.051,.208,.187),(x*.28-.055,.235,.178)],.0027,iron,badge)
    return badge


def bench_and_bag():
    wood=sets.paint("Oiled bench slats",(.23,.102,.038),.57,noise=8)
    frame=sets.paint("Enamel bench frame",(.03,.051,.054),.51,.52)
    canvas=sets.paint("Burnt orange ripstop",(.29,.061,.018),.87,noise=96)
    sidepanel=sets.paint("Forest green ripstop",(.047,.084,.065),.83,noise=74)
    edge=sets.paint("Sleeping bag / dark piping",(.052,.060,.048),.80)
    liner=sets.paint("Lining / sand",(.39,.29,.14),.85)
    y, z = -.46, .82
    for j in range(4):
        sets.box("Bench / oak",(0,y+(j-1.5)*.115,z-.033),(1.95,.105,.061),wood,.012)
    for x in (-.75,.75):
        sets.box("Bench / legs",(x,y,z/2-.04),(.045,.31,z-.07),frame,.008)
        sets.box("Bench / underframe",(x,y,z-.085),(.045,.49,.065),frame,.008)
    mat=empty("Sleeping bag / unrolling",(-.65,y,z+.002))
    # Taper the footbox and quilt across the mesh; hood, zipper and bound seam
    # remain readable at video-note size, not just a rectangle changing scale.
    def vertex(i,j):
        u, v=i/100, j/16
        taper=.89+.11*min(1,u*4)-.38*max(0,(u-.48)/.52)
        height=.020+.10*max(0,math.sin(math.pi*v))**.48*(.35+.65*abs(math.sin(math.pi*(u*6+.18*(2*v-1)**2)))**.60)
        return 1.26*u,(v-.5)*.429*taper,height
    verts=[vertex(i,j) for i in range(101) for j in range(17)]
    faces=[(i*17+j,(i+1)*17+j,(i+1)*17+j+1,i*17+j+1) for i in range(100) for j in range(16)]
    mesh=bpy.data.meshes.new("Quilt baffles");mesh.from_pydata(verts,[],faces);mesh.update()
    ob=bpy.data.objects.new("Quilted sleeping bag",mesh);bpy.context.scene.collection.objects.link(ob)
    mesh.materials.append(canvas);mesh.materials.append(sidepanel);ob.parent=mat
    for p in mesh.polygons:
        p.use_smooth=True;p.material_index=int(p.index%16<3 or p.index%16>12 or p.index//16>91)
    # The hood stays at the head end; contrast between the padded rim and the
    # recessed fleece opening distinguishes the bag from a flat exercise mat.
    hood=empty("Padded hood")
    hood.parent=mat;hood.location=(.082,0,.096)
    bpy.ops.mesh.primitive_uv_sphere_add(segments=48,ring_count=20)
    pillow=bpy.context.object;pillow.parent=hood;pillow.location=(0,0,0)
    pillow.scale=(.185,.194,.070);pillow.data.materials.append(sidepanel)
    for p in pillow.data.polygons:p.use_smooth=True
    loop=[(.132*math.cos(i*math.tau/60),.146*math.sin(i*math.tau/60),.047+.018*math.cos(i*math.tau/60)) for i in range(61)]
    stroke("Raised hood / drawcord",loop,.023,liner,hood)
    zipline=[(*vertex(i,2)[:2],vertex(i,2)[2]+.003) for i in range(13,97)]
    stroke("Long zipper",zipline,.0037,liner,mat)
    for j in (0,16):stroke("Zipper binding",[vertex(i,j) for i in range(101)],.008,edge,mat)
    roller=empty("Unrolling edge")
    cyl=sets.cyl("Tight roll",(0,0,0),1,2,canvas);cyl.parent=roller
    for side in (-1,1):
        spiral=[]
        for i in range(130):
            t=i/129; a=2.5*math.tau*t; r=.1+.88*t
            spiral.append((r*math.cos(a),side*1.009,r*math.sin(a)))
        stroke("Wrapped canvas layers",spiral,.029,liner,roller)
    return mat,roller
