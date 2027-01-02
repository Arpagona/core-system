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
    if color == '5caad1*':
        b.inputs['Transmission Weight'].default_value = .85
        b.inputs['IOR'].default_value = 1.15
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
target = Vector((0,0,1.1))
bpy.ops.object.camera_add(location=(6,-22,16))
s.camera = bpy.context.object
s.camera.rotation_euler = (target-s.camera.location).to_track_quat('-Z','Y').to_euler()
s.camera.data.type = 'ORTHO'
s.camera.data.ortho_scale = 25
light((-9,2,6),(1,.43,.18),8,target=(0,0,0),sun=True)
light((0,-6,9),(.6,.81,1),660,8,(0,0,0))
light((-4,4,5),(1,.19,.09),850,4,(0,0,0))
light((6,2,6),(.37,.45,1),700,4,(0,0,1))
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

# Villa ouverte sur la baie. La terrasse est une couche indépendante.
def raised(z, fn, *args):
    first = set(s.objects)
    fn(*args)
    for o in set(s.objects)-first:
        o.location.z += z


def file_stack(x,y,z,n):
    for i in range(n):
        c = [ivory,'ef8357','ddac61','64a8a2'][i%4]
        box(x,y,z+.04+i*.089,.64,.73,.083,c,.018,.07*sin(i))
        box(x-.17,y+.386,z+.04+i*.089,.24,.13,.06,c)


def bay(x,y,z,w,rows):
    for j in range(rows+1):
        box(x,y,z+j*.56,w,.65,.075,oak)
        if j==rows:
            continue
        box(x,y-.05,z+.5+j*.56,w,.22,.025,gold)
        for k in range(int(w/.22)-1):
            u=x-w/2+.24+k*.22
            h=random.uniform(.27,.44)
            box(u,y-.03,z+j*.56+h/2+.04,.184,.41,h,random.choice([metal,ivory,'388e97','bd5f46','ab747c']),.01)
            box(u,y-.24,z+j*.56+.15,.125,.02,.045,ivory,.003)
    for u in [-w/2,0,w/2]:
        box(x+u,y,z+rows*.28,.08,.68,rows*.56+.09,walnut)


def pavilion(x,w):
    # Verrière, brise-soleil et suspensions.
    for j in range(5):
        box(x-w/2+j*w/4,5.51,2.52,.11,.15,3.98,metal)
    for z in [1.01,2.12,4.27]:
        box(x,5.51,z,w,.16,.09,metal)
    for u in [x-w/2,x+w/2]:
        box(u,3.93,4.5,.16,3.4,.15,metal)
        box(u,2.3,2.7,.15,.15,3.6,metal)
        for j in range(7):
            box(u,4,3+j*.18,.14,3.25,.075,oak)
    for j in range(8):
        box(x,5.65-j*.16,4.54,w,.098,.14,walnut)
    box(x,4.3,4.49,w+.2,.21,.23,metal)
    box(x,4.17,4.47,w,.028,.052,gold)
    for u in [x-w*.31,x+w*.31]:
        pole((u,4.64,4.5),(u,4.64,3.84),.02,ink)
        pole((u,4.64,3.74),(u,4.64,3.99),.3,walnut,.12)
        ball(u,4.64,3.69,.2,.2,.09,gold)
        light((u,4.64,3.43),(1,.46,.18),72,.34)


def villa():
    box(0,.84,-.64,20,10.33,1.14,ink,.19)
    box(0,.84,-.47,20.05,10.38,.053,pink)
    box(0,.84,-.2,20.12,10.41,.3,ivory,.09)
    for i in range(20):
        for j in range(6):
            box(i-9.5,j-3.85,0,.996,.993,.08,random.choice(['ebba96','ffdab7','ecc5b5']),.009)
    box(0,3.55,.44,20,4.88,.97,ivory,.1)
    box(0,1.09,.72,19.94,.035,.043,gold)
    for x,w in [(-6.86,5.94),(0,7.17),(6.86,5.94)]:
        pavilion(x,w)
        for i in range(5):
            box(x if x else -3,1.02-i*.28,.83-i*.172,1.64,.32,.18,oak)
    # Passerelle en noyer entre les ailes.
    for j in range(67):
        box(-9.57+j*.29,-.48,.083,.281,1.05,.08,oak,.009)
    for y in [-1,.04]:
        box(0,y,.12,19.3,.025,.025,gold)
    # Bureau et parapheur.
    raised(.92,desk,-6.83,3.52,1.06)
    box(-6.48,2.98,2.23,.84,.62,.08,'cd6238',.04)
    box(-6.48,2.95,2.28,.71,.51,.02,ivory)
    raised(.92,plant,-9.24,4.57,2.2)
    # Direction, tableau stratégique et socle de GONA.
    box(.73,5.13,2.8,4.08,.17,2.22,ink,.1)
    for i,c in enumerate([pink,gold,cyan]):
        for j in range(3):
            box(-.49+i*1.21,5,3.47-j*.61,.97,.07,.39,c if j==0 else '367487')
            box(-.6+i*1.21,4.954,3.48-j*.61,.51,.03,.046,ivory)
    box(.56,3.78,1.54,4.18,1.15,1.19,walnut,.1)
    box(.56,3.78,2.17,4.41,1.29,.17,ivory,.08)
    for i,c in enumerate(['ed5e73','fec252','53efa4','4dcbff','9269fd']):
        box(-1.3+i*.89,3.174,1.93,.84,.032,.065,c+'+2')
    box(-.17,2.25,1.03,1.84,1.18,.2,metal,.09)
    raised(.92,plant,-2.87,4.51,2.31)
    # Technique, baies et verre bleuté.
    for i in range(4):
        x=4.94+i*1.24
        box(x,4,2.33,1.18,1.49,2.82,metal,.075)
        for j in range(9):
            box(x,3.24,1.18+j*.28,1.056,.1,.24,ink)
            box(x-.14,3.18,1.18+j*.28,.59,.021,.036,'396c93')
            for k in range(2):
                ball(x+.29+k*.11,3.17,1.18+j*.28,.026,.024,.026,cyan if j%3 else gold)
        box(x,3.16,3.63,.98,.05,.044,cyan)
    for x in [4.1,6.99,9.78]:
        box(x,2.02,1.59,.08,.08,1.38,metal)
    box(6.96,2.02,1.53,5.64,.025,1.18,'5caad1*')
    box(6.96,2.02,2.23,5.76,.08,.07,cyan)
    light((7,2.74,2.11),(.07,.6,1),155,.72)
    # Réception et ses casiers.
    bay(-8.04,.57,.13,3.41,3)
    box(-7,-2.43,.67,4.8,1.33,1.17,walnut,.11)
    for j in range(37):
        box(-9.23+j*.122,-3.11,.69,.072,.054,1,oak)
    box(-7,-2.43,1.31,4.98,1.49,.18,ivory,.08)
    box(-7,-3.2,1.29,4.79,.038,.049,gold)
    for j in range(3):
        file_stack(-7.09+j*.92,-2.42,1.42,2+j)
    raised(1.37,plant,-8.78,-2.42,1.16)
    # Plateau et îlots.
    desk(-.48,-1.23,1.16)
    desk(2.94,-1.37,.66)
    robot(.12,-3.01,1.2)
    plant(-3.52,-2.65,1.47)
    # Archives, calendrier et comptoir des livrables.
    bay(6.38,.53,.14,4.2,4)
    box(9.12,.51,1.51,1.13,.14,1.59,ivory)
    box(9.12,.424,2.14,1.14,.073,.3,'e55f47')
    for j in range(4):
        for k in range(4):
            box(8.76+k*.24,.42,1.81-j*.25,.15,.06,.15,metal if j+k!=4 else 'df5638')
    bay(6.99,-2.78,.09,4,2)
    for j in range(4):
        file_stack(5.62+j*.89,-2.8,1.28,2+j%3)
    plant(9.46,-2.71,1.88)
    for x in [-9.84,9.84]:
        plant(x,1.3 if x<0 else 2.85,4.49,True)
    for x in [-8.7,-3.7,4.5,8.5]:
        light((x,-2,2.97),(1,.51,.19),95,.7)


def terrasse():
    box(0,-5.51,-.66,19.99,2.53,1.06,ink,.14)
    box(0,-5.51,-.17,20,2.55,.27,ivory,.09)
    for j in range(65):
        box(-9.83+.307*j,-5.5,.05,.299,2.46,.14,oak,.012)
    box(-.93,-5.62,.126,8.65,2.45,.31,metal,.06)
    box(-.93,-5.62,.285,8.48,2.33,.056,'0494ac*')
    box(-.93,-6.84,.22,8.52,.034,.064,cyan)
    for j in range(130):
        box(random.uniform(-5.06,3.16),random.uniform(-6.7,-4.53),.316,random.uniform(.045,.31),.015,.007,random.choice(['98eeec','3cc9d0','acf8fa+1']),.003,.39)
    for x in [-4,-1,2]:
        light((x,-5.76,.58),(.04,1,1),79,.97)
    box(-7.45,-4.94,.41,3.61,1.05,.59,'f58b67',.15)
    for j in range(3):
        box(-8.57+j*1.12,-4.94,.74,1.09,1,.26,ivory,.1)
        box(-8.57+j*1.12,-4.54,1,1.09,.28,.81,ivory,.12)
    pole((-7.45,-6,.12),(-7.45,-6,.61),.082,metal)
    pole((-7.45,-6,.6),(-7.45,-6,.68),.55,ivory)
    plant(-9.54,-6.01,1.44)
    # Coupé électrique corail, optiques triples et borne de recharge.
    x,y=6.79,-5.55
    box(x,y,.76,4.54,1.89,.85,'de4429*',.31)
    box(x+.16,y,1.2,2.72,1.74,.94,'142437*',.38)
    box(x+.22,y,1.64,1.79,1.56,.14,'e84b38*',.07)
    for side in [-1,1]:
        for dx in [-1.46,1.46]:
            for r,d,c in [(.42,.91,ink),(.256,1,metal),(.1,1.02,ivory)]:
                pole((x+dx,y,.56),(x+dx,y+side*d,.56),r,c)
        box(x-2.23,y+side*.61,.85,.08,.48,.12,cyan)
        for i in range(3):
            box(x+2.26,y+side*(.35+i*.17),.82,.05,.094,.28,pink)
    box(9.54,-5,.92,.44,.49,1.61,ivory,.11)
    box(9.54,-5.26,1.28,.31,.06,.39,cyan)


layer=os.getenv('LAYER')
if layer!='terrasse':
    villa()
if layer!='villa':
    terrasse()
bpy.ops.render.render(write_still=True)
