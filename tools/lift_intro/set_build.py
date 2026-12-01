"""Original working elevator set for this film. Units: metres; camera looks along +Y."""
import math
import bpy
from mathutils import Vector
import sets

N = Vector((-.82, -.57236, 0)).normalized()
U = Vector((-N.y, N.x, 0))
Z = Vector((0, 0, 1))
PLATE = Vector((.555, -.143, 1.19))
ANGLE = math.atan2(N.x, -N.y)
CLOSE = PLATE + .088*U + .043*N


def mount(name, u, depth, h, dims, mat, bevel=.002):
    obj = sets.box(name, PLATE + U*u + N*depth + Z*h, dims, mat, bevel)
    obj.rotation_euler.z = ANGLE
    return obj


def disk(name, u, depth, h, radius, thickness, mat):
    pos = PLATE + u*U + depth*N + h*Z
    bpy.ops.mesh.primitive_cylinder_add(vertices=48, radius=radius, depth=thickness, location=pos)
    ob = bpy.context.object
    ob.name = name
    ob.rotation_euler = N.to_track_quat("Z","Y").to_euler()
    ob.data.materials.append(mat)
    for p in ob.data.polygons:
        p.use_smooth = len(p.vertices) == 4
    return ob


def mark(name, u, depth, points, mat):
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata([tuple(PLATE + (u+x)*U + depth*N + y*Z) for x,y in points], [], [tuple(range(len(points)))])
    ob = bpy.data.objects.new(name, mesh)
    bpy.context.scene.collection.objects.link(ob)
    ob.data.materials.append(mat)
    return ob


def build():
    paint, box = sets.paint, sets.box
    stone = paint("Warm limestone",(.59,.53,.455),.83,noise=5)
    grout = paint("Joint and gasket",(.047,.041,.039),.72)
    pale = paint("Satin ivory lacquer",(.64,.60,.52),.38,.18)
    steel = paint("Hairline stainless",(.31,.305,.295),.34,.64)
    satin = paint("Door leaves / champagne alloy",(.335,.29,.23),.42,.53)
    for m in (steel,satin):
        nodes=m.node_tree.nodes;links=m.node_tree.links
        uv=nodes.new("ShaderNodeTexCoord");scale=nodes.new("ShaderNodeVectorMath");scale.operation="MULTIPLY"
        scale.inputs[1].default_value=(195.,190.,1.2);links.new(uv.outputs["Generated"],scale.inputs[0])
        texture=nodes.new("ShaderNodeTexNoise");texture.inputs["Scale"].default_value=1.2
        texture.inputs["Detail"].default_value=1.;links.new(scale.outputs[0],texture.inputs["Vector"])
        r=nodes.new("ShaderNodeMapRange");r.inputs["To Min"].default_value=.32;r.inputs["To Max"].default_value=.47
        links.new(texture.outputs["Fac"],r.inputs["Value"]);links.new(r.outputs[0],nodes["Principled BSDF"].inputs["Roughness"])
    nickel = paint("Bright nickel edge",(.63,.605,.55),.25,.70)
    wine = paint("Oxblood enamel",(.24,.038,.038),.42,.18)
    slate = paint("Dry basalt floor",(.23,.219,.213),.78,noise=18)
    black = paint("Obsidian glass",(.023,.021,.023),.22,.30)
    ivory = paint("Button caps",(.68,.65,.59),.34,.20)
    amber = paint("Pressed telltale",(.16,.064,.026),.33,.16,emission=((1.,.21,.023),.005))
    lit = paint("Amber floor LEDs",(.97,.31,.055),.38,emission=((1.,.26,.035),3.2))
    lamp = paint("Opal ceiling lens",(.9,.84,.72),.43,emission=((1.,.86,.70),2.0))
    # The waiting area, jamb and cabin are three different depths, not a backdrop.
    box("Landing", (0,-2.25,-.045),(6.8,4,.09),stone)
    for x in (-1.45,-.74,0,.74,1.45):
        box("Floor joint",(x,-2.25,.001),(.007,3.65,.002),grout)
    for y in (-1.34,-2.12,-2.9):
        box("Cross joint",(0,y,.001),(6,.006,.002),grout)
    box("Car floor",(0,.11,-.033),(1.72,1.59,.075),slate)
    for j in range(5):
        box("Ribbed threshold",(0,-.64+j*.018,.012),(1.58,.007,.01),nickel)
    for side in (-1,1):
        box("Lobby pier",(side*2.05,-.55,1.51),(2.47,.18,3.05),stone,.012)
        for h in (.46,1.12,1.83,2.47):
            box("Ashlar joint",(side*2.05,-.645,h),(2.47,.007,.007),grout,.002)
        box("Steel reveal",(side*.805,-.54,1.06),(.108,.29,2.14),steel,.012)
        box("Gasket",(side*.752,-.515,1.055),(.024,.22,2.11),grout)
        box("Car side",(side*.84,.14,1.08),(.08,1.56,2.23),pale,.009)
        box("Side waist rail",(side*.788,.16,.91),(.052,1.48,.045),nickel,.014)
    box("Lintel",(0,-.54,2.30),(1.67,.29,.35),steel,.009)
    box("Upper stone",(0,-.53,2.75),(1.75,.19,.54),stone)
    box("Car ceiling",(0,.16,2.14),(1.62,1.67,.10),pale)
    for x in (-.46,.46):
        box("Car lamp",(x,.13,2.079),(.102,1.16,.022),lamp,.006)
    box("Cabin back",(0,.88,1.06),(1.71,.11,2.20),pale,.012)
    for x in (-.55,0,.55):
        box("Rear vertical joint",(x,.818,1.10),(.010,.018,2.0),steel,.003)
    box("Burgundy waist band",(0,.805,1.00),(1.65,.017,.105),wine,.002)
    box("Car handrail",(0,.755,.92),(1.54,.058,.047),nickel,.012)
    for x in (-.56,.56):
        box("Rail spacer",(x,.795,.92),(.054,.08,.032),steel)
    doors=[]
    for side in (-1,1):
        root=bpy.data.objects.new("Left sliding leaf" if side<0 else "Right sliding leaf",None)
        bpy.context.scene.collection.objects.link(root)
        def attach(name,x,y,z,size,mat,edge):
            ob=box(name,(x,y,z),size,mat,edge);ob.parent=root
        attach("Door panel",0,-.482,1.06,(.785,.065,2.13),satin,.006)
        attach("Leading strip",-side*.385,-.521,1.06,(.012,.012,2.12),nickel,.003)
        # Narrow engraved lines only; no advertising on the leaves.
        for x in (-.31,.31):
            attach("Fold line",x,-.5155,1.05,(.002,.002,2.07),steel,0)
        doors.append((root,side))
    mount("Console spine",0,-.053,-.12,(.34,.10,1.85),steel,.007)
    mount("Ivory control island",0,.000,.04,(.30,.022,.36),pale,.008)
    for x in (-.128,.128):
        for z in (-.115,.194):
            disk("Countersunk fixing",x,.013,z,.005,.006,nickel)
    plunger=bpy.data.objects.new("Door-close plunger",None)
    bpy.context.scene.collection.objects.link(plunger)
    for u,closing in ((-.072,False),(.088,True)):
        disk("Button bezel",u,.018,0,.060,.019,black)
        disk("Pilot ring",u,.029,0,.052,.015,amber if closing else nickel)
        cap=disk("Satin button face",u,.037,0,.044,.010,ivory)
        if closing:cap.parent=plunger
        for s in (-1,1):
            x=s*.016
            direction=-s if closing else s
            sign=mark("Engraved door symbol",u,.043,[(x+direction*.012,0),(x-direction*.009,-.013),(x-direction*.009,.013)],black)
            if closing:sign.parent=plunger
    # Diegetic floor indicator. This is the only writing in the film.
    housing=box("Landing floor readout",(0,-.702,2.271),(.278,.040,.138),black,.008)
    segments=[]
    for k,(x,z,horiz) in enumerate(((0,.043,1),(.025,.021,0),(.025,-.021,0),(0,-.043,1),
                                     (-.025,-.021,0),(-.025,.021,0),(0,0,1))):
        dims=(.043,.005,.007) if horiz else (.007,.005,.036)
        segments.append(box("Floor digit",(x,-.728,2.271+z),dims,lit,.001))
    return doors,segments,amber,plunger
