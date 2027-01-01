"""Décor original. Script de fabrication Blender 5.2, hors runtime de Mission Control.
blender -b --factory-startup -noaudio -P assets/sunset/production.py
"""
import math
import os
import random
from pathlib import Path

import bpy
import bmesh
from mathutils import Vector

random.seed(17)
sin, cos, pi = math.sin, math.cos, math.pi
bpy.ops.wm.read_factory_settings(use_empty=True)
s = bpy.context.scene
s.render.engine = 'CYCLES'
s.cycles.samples = int(os.getenv('SAMPLES', '12'))
s.cycles.use_denoising = True
s.cycles.max_bounces = 5
s.render.resolution_x, s.render.resolution_y = 2560, 1600
s.render.resolution_percentage = int(os.getenv('SCALE', '100'))
s.render.film_transparent = True
s.render.image_settings.file_format = 'PNG'
s.render.filepath = os.getenv('OUTPUT', str(Path.cwd() / 'production.png'))
s.world = bpy.data.worlds.new('Crépuscule')
s.world.use_nodes = True
s.world.node_tree.nodes['Background'].inputs[0].default_value = (.19, .19, .4, 1)
s.view_settings.view_transform = 'AgX'
s.view_settings.look = 'AgX - Medium High Contrast'
materials = {}


def material(color):
    if color in materials:
        return materials[color]
    m = materials[color] = bpy.data.materials.new(color)
    m.use_nodes = True
    b = m.node_tree.nodes['Principled BSDF']
    rgba = [pow(int(color[i:i+2], 16)/255, 2.2) for i in [0, 2, 4]] + [1]
    b.inputs['Base Color'].default_value = rgba
    b.inputs['Roughness'].default_value = .18 if '*' in color else .39
    if '+' in color:
        b.inputs['Emission Color'].default_value = rgba
        b.inputs['Emission Strength'].default_value = float(color[7:])
    if color == '0494ac*':
        noise = m.node_tree.nodes.new('ShaderNodeTexNoise')
        noise.inputs['Scale'].default_value = 22
        bump = m.node_tree.nodes.new('ShaderNodeBump')
        bump.inputs['Strength'].default_value = .26
        bump.inputs['Distance'].default_value = .045
        m.node_tree.links.new(noise.outputs[0], bump.inputs['Height'])
        m.node_tree.links.new(bump.outputs[0], b.inputs['Normal'])
    return m


def mesh(p, make, **options):
    data = bpy.data.meshes.new("Villa")
    bm = bmesh.new()
    make(bm, **options)
    bm.to_mesh(data)
    bm.free()
    o = bpy.data.objects.new("Production", data)
    s.collection.objects.link(o)
    o.location = p
    return o


def finish(o,c, radius=0, angle=0):
    o.data.materials.append(material(c))
    o.rotation_euler.z = angle
    if radius:
        mod = o.modifiers.new('Chanfrein', 'BEVEL')
        mod.width, mod.segments = radius, 4
        mod.harden_normals = True
        o.modifiers.new('Normales', 'WEIGHTED_NORMAL')
    return o


def box(x,y,z,w,d,h,c,r=.025,a=0):
    o = mesh((x,y,z), bmesh.ops.create_cube, size=1)
    for v in o.data.vertices:
        v.co.x *= w
        v.co.y *= d
        v.co.z *= h
    return finish(o,c,r,a)


def ball(x,y,z,w,d,h,c,a=0):
    o = mesh((x,y,z), bmesh.ops.create_uvsphere, u_segments=24, v_segments=12, radius=1)
    o = finish(o,c,0,a)
    o.scale = (w,d,h)
    for f in o.data.polygons:
        f.use_smooth = True
    return o


def pole(p,q,r,c,r2=None):
    v = Vector(q)-Vector(p)
    o = mesh(Vector(p)+v/2, bmesh.ops.create_cone, cap_ends=True, segments=20,radius1=r,radius2=r if r2 is None else r2,
                                    depth=v.length)
    o = finish(o,c)
    o.rotation_euler = v.to_track_quat('Z','Y').to_euler()
    return o


def light(p, color, watts, size=1, target=None, sun=False):
    bpy.ops.object.light_add(type='SUN' if sun else 'AREA' if target else 'POINT', location=p)
    o = bpy.context.object
    o.data.color, o.data.energy = color, watts
    if sun:
        o.data.angle = .09
    elif target:
        o.data.size = size
    else:
        o.data.shadow_soft_size = size
    if target:
        o.rotation_euler = (Vector(target)-Vector(p)).to_track_quat('-Z','Y').to_euler()


ink, metal, ivory, oak, walnut = '10192d','28344a*','ffe3c3','bd6242','713934'
cyan, gold, pink = '39faff+4','ff9c40+4','ff476c+3'
leaf = ['12665c','33a173','358355','165950','6eaa50']
target = Vector((0,0,1.35))
bpy.ops.object.camera_add(location=(8,-17,10.9))
s.camera = bpy.context.object
s.camera.rotation_euler = (target-s.camera.location).to_track_quat('-Z','Y').to_euler()
s.camera.data.type = 'ORTHO'
s.camera.data.ortho_scale = 16.7
light((-9,2,6),(1,.43,.18),8,target=(0,0,0),sun=True)
light((0,-6,9),(.6,.81,1),660,8,(0,0,0))
light((-4,4,5),(1,.19,.09),850,4,(0,0,0))
light((6,2,6),(.37,.45,1),700,4,(0,0,1))
# Dalle et bassin
box(0,0,-.55,11.9,7.3,.96,ink,.19)
box(0,0,-.32,11.95,7.32,.045,pink)
box(0,0,-.18,12,7.4,.29,ivory,.08)
for i in range(12):
    for j in range(7):
        box(i-5.5,j-3,0,.996,.996,.08,random.choice(['ebba96','ffdab7','ecc5b5']),.009)
box(-1.92,-3.39,.04,7.83,1.9,.35,metal,.09)
box(-1.92,-3.39,.223,7.72,1.8,.07,'0494ac*',.03)
box(-1.92,-4.33,.17,7.7,.025,.052,cyan)
for i in range(85):
    box(random.uniform(-5.6,1.7),random.uniform(-4.22,-2.61),.262,random.uniform(.045,.31),.015,.007,random.choice(['98eeec','3cc9d0','acf8fa+1']),.003,.39)
for i in range(3):
    light((-5+i*3,-3,.5),(.05,1,1),60,.85)
for i in range(12):
    box(2.15+i*.32,-2.76,.08,.308,1.7,.15,oak,.016)
# Verrière ouverte, brise-soleil, mezzanine
for x in [-5.8,-3.9,-2,.0,2,4,5.8]:
    box(x,3.37,1.99,.105,.15,4,metal)
for z in [.18,1.22,3.55,3.94]:
    box(0,3.37,z,11.83,.16,.1,metal)
for x in [-5.85,5.85]:
    box(x,1.72,3.95,.22,3.6,.24,metal)
    box(x,.02,2,.19,.22,4,metal)
    box(x,.02,1.54,.21,.23,.055,gold)
    for i in range(7):
        box(x,1.76,2.38+i*.2,.2,3.4,.066,oak,.012)
for i in range(9):
    box(0,3.59-i*.16,4.04,12,.104,.15,walnut,.018)
box(0,2.15,3.94,12.06,.22,.24,metal)
box(0,2.022,3.91,11.8,.03,.046,gold)
box(0,3.1,.35,11.78,.44,.68,ivory)
for x in [-4.6,-2.3,.2,2.65,4.9]:
    pole((x,2.5,4),(x,2.5,3.04),.019,ink)
    pole((x,2.5,3.03),(x,2.5,3.31),.32,walnut,.09)
    ball(x,2.5,2.964,.212,.212,.105,gold)
    light((x,2.5,2.8),(1,.41,.13),80,.3)
# Bibliothèque et reliures
for i in range(5):
    box(3.84,2.69,.2+i*.55,3.6,.65,.074,oak)
    if i<4:
        box(3.84,2.67,.67+i*.55,3.48,.21,.037,gold)
        for j in range(15):
            h=random.uniform(.26,.45)
            x=2.3+j*.21
            box(x,2.59,.24+i*.55+h/2,.174,.35,h,random.choice([metal,ivory,walnut,'26818b','e5874b']),.01)
            box(x,2.408,.34+i*.55,.125,.01,.037,ivory,.003)
for x in [2,3.8,5.61]:
    box(x,2.69,1.3,.085,.68,2.36,walnut)
# Palmes composées
def plant(x,y,h,palm=False):
    k = min(1,h/2)
    pole((x,y,.04),(x,y,.65*k),.32*k,ivory,.47*k)
    pole((x,y,.63*k),(x,y,.69*k),.49*k,walnut)
    top=.67*k
    if palm:
        for i in range(16):
            pole((x,y,top+i*h/22),(x,y,top+(i+1)*h/22),.115,oak,.085)
        top+=16*h/22
    for i in range(13):
        a=i*2.4
        length=random.uniform(.6,1.06)*h*(.48 if palm else .58)
        c=random.choice(leaf)
        u,v=cos(a),sin(a)
        def point(t):
            r=length*t
            return Vector((x+u*r,y+v*r,top+length*(t*(1.55-i*.075)-t*t*(1.36 if palm else .74))))
        if palm:
            for j in range(9):
                t=j/9
                p,q=point(t),point(t+.12)
                pole(p,q,.017,c)
                for side in (-1,1):
                    b=(q-p).normalized()*.19+Vector((-v*side,u*side,-.55))*(.12+.32*sin(t*pi))
                    o=ball(*(p+b/2),.077,.025,b.length*.68,c)
                    o.rotation_euler=b.to_track_quat('Z','Y').to_euler()
        else:
            b=point(1)-point(0)
            o=ball(*(point(0)+b*.52),.14*k,.058*k,b.length*.62,c)
            o.rotation_euler=b.to_track_quat('Z','Y').to_euler()
plant(-5.5,-1.7,4.15,True)
plant(5.43,-1.25,3,True)
for x,y,h in [(-5,2,2),(-2.1,2.6,1.4),(1.6,2.7,1.72),(5.5,-2.68,1.15),(-4.6,-1.69,1.23),(2.08,-2.94,.97)]:
    plant(x,y,h)
# Poste de travail
def desk(x,y,k):
    def part(dx,dy,z,w,d,h,c,r=.025):
        return box(x+k*dx,y+k*dy,k*z,k*w,k*d,k*h,c,r*k)
    for dx in [-1.52,1.52]:
        part(dx,0,.54,.36,1.05,1.05,walnut)
        for z in [.21,.49,.77]:
            part(dx,-.54,z,.32,.02,.025,ivory)
    part(0,0,1.09,3.9,1.27,.15,oak,.06)
    part(0,-.642,1.08,3.65,.022,.035,cyan)
    part(0,0,1.18,1.98,.91,.025,metal)
    part(0,.27,1.45,.17,.13,.59,ink)
    part(0,.26,1.98,2.44,.15,1.08,ink,.065)
    part(0,.177,1.98,2.32,.018,.95,'113451*')
    for j in range(3):
        part(-.77+j*.26,.162,2.37,.19,.014,.025,[cyan,pink,gold][j])
    for i in range(6):
        part(-.73,.157,2.23-.12*i,.52,.014,.042,['66bde1+1',cyan][i==1])
        part(-.08,.157,2.23-.12*i,.49,.014,.042,'437eaa+1')
    for i in range(8):
        h=.13+.067*i+.086*sin(i*2)
        part(.34+i*.09,.15,1.6+h/2,.054,.014,h,'39dceb+2')
    part(0,-.24,1.21,1.34,.4,.055,ink)
    for j in range(3):
        for i in range(12):
            part(-.6+i*.11,-.36+j*.11,1.25,.09,.092,.03,ivory,.008)
    for i in range(4):
        part(-1.5,-.05,1.21+i*.075,.53,.73,.067,[ivory,walnut,ivory,'ff895e'][i])
    pole((x+1.4*k,y,1.17*k),(x+1.4*k,y,1.5*k),.15*k,ivory)
    pole((x+1.4*k,y,1.5*k),(x+1.4*k,y,1.51*k),.127*k,walnut)
    light((x,y,1.62*k),(.08,.74,1),34*k,.39)
desk(-.34,.62,1.12)
desk(-3.9,.8,.67)
desk(3.53,.39,.78)
# Petit CRT sur roulettes, écran bombé et casque
def robot(x,y,k):
    a=.26
    def pos(dx,dy,z):
        return x+k*(dx*cos(a)-dy*sin(a)),y+k*(dx*sin(a)+dy*cos(a)),k*z
    def part(dx,dy,z,w,d,h,c,r=.025):
        box(*pos(dx,dy,z),w*k,d*k,h*k,c,k*r,a)
    for side in [-1,1]:
        for dy in [-.28,.28]:
            ball(*pos(side*.43,dy,.21),.18*k,.19*k,.2*k,ink)
        ball(*pos(side*.54,-.35,.2),.077*k,.119*k,.109*k,metal)
    part(0,0,.42,1.09,.79,.25,metal,.11)
    part(0,0,1.07,1.43,1,1.28,'ffdfbb*',.2)
    part(0,-.468,1.14,1.25,.23,.94,metal,.109)
    part(0,-.57,1.14,1.1,.17,.8,'07182a*',.082)
    for side in [-1,1]:
        ball(*pos(side*.205,-.674,1.18),.079*k,.046*k,.154*k,cyan,a)
        part(side*.736,0,1.23,.17,.58,.64,ink,.075)
        part(side*.82,0,1.22,.13,.43,.45,'fe6646',.062)
        part(side*.87,0,1.22,.049,.26,.28,gold,.024)
        part(side*.71,0,1.56,.087,.22,.41,metal)
    part(0,0,1.779,1.47,.22,.091,metal,.04)
    part(-.245,-.514,.589,.51,.06,.044,ink)
    part(.42,-.526,.59,.117,.043,.063,pink)
    for j in range(6):
        part(.716,-.32+j*.098,.74,.018,.043,.167,ink)
    light(pos(0,-.93,1.2),(.05,.81,1),8,.28)
robot(.31,-1.16,1.17)
# Espace GONA
box(-3.49,-1.22,.13,1.6,1.09,.2,metal,.08)
box(-3.49,-1.22,.235,1.53,1.01,.035,'f29948+1')
for i,c in enumerate(['ed5e73','fec252','53efa4','4dcbff','9269fd']):
    box(-4.09+i*.28,-1.779,.15,.25,.031,.06,c+'+2')
bpy.ops.render.render(write_still=True)
