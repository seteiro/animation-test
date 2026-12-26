"""
SpaceshipGenerator, art-directed Blender 4.3 port
https://github.com/a1studmuffin/SpaceshipGenerator/blob/master/spaceship_generator.py
Generated content credit: Michael Davies, SpaceshipGenerator, modified,
CC BY 3.0 https://creativecommons.org/licenses/by/3.0/

================
SOFTWARE LICENSE
================

The MIT License (MIT)

Copyright (c) 2016 Michael Davies

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
"""
from mathutils import Matrix, Vector
import bmesh
from random import Random
from math import pi


def extrude_face(bm, face, translate_forwards=0.0, extruded_face_list=None):
    new_faces = bmesh.ops.extrude_discrete_faces(bm, faces=[face])['faces']
    if extruded_face_list != None:
        extruded_face_list += new_faces[:]
    new_face = new_faces[0]
    new_face.normal_update()
    bmesh.ops.translate(bm,
                        vec=new_face.normal * translate_forwards,
                        verts=new_face.verts)
    return new_face

# Similar to extrude_face, except corrigates the geometry to create "ribs".
# Returns the new face.
def ribbed_extrude_face(bm, face, translate_forwards, num_ribs=3, rib_scale=0.9):
    translate_forwards_per_rib = translate_forwards / float(num_ribs)
    new_face = face
    for i in range(num_ribs):
        new_face = extrude_face(bm, new_face, translate_forwards_per_rib * 0.25)
        new_face = extrude_face(bm, new_face, 0.0)
        scale_face(bm, new_face, rib_scale, rib_scale, rib_scale)
        new_face = extrude_face(bm, new_face, translate_forwards_per_rib * 0.5)
        new_face = extrude_face(bm, new_face, 0.0)
        scale_face(bm, new_face, 1 / rib_scale, 1 / rib_scale, 1 / rib_scale)
        new_face = extrude_face(bm, new_face, translate_forwards_per_rib * 0.25)
    return new_face


def scale_face(bm, face, sx, sy, sz):
    # Scale relative to the centre in hull coordinates (+X is forward).
    centre = face.calc_center_median()
    for v in face.verts:
        q = v.co - centre
        v.co = centre + Vector((q.x*sx, q.y*sy, q.z*sz))


def add_exhaust_to_face(bm, face, depth, recess):
    for dx, factor in [(depth*.35, .88), (depth*.65, 1.09), (0, .82), (-depth*.81, .66)]:
        face = extrude_face(bm, face, dx)
        scale_face(bm, face, factor, factor, factor)
    face.material_index = recess


def add_weapons_to_face(bm, face, size, metal):
    base = Matrix.Translation(face.calc_center_median())
    def cone(x, y, z, radius, end_radius, depth, axis='Z'):
        transform = base @ Matrix.Translation(Vector((x,y,z))*size)
        if axis == 'X':
            transform @= Matrix.Rotation(pi/2, 4, 'Y')
        verts = bmesh.ops.create_cone(
            bm, cap_ends=True, cap_tris=False, segments=10,
            radius1=size*radius, radius2=size*end_radius, depth=size*depth,
            matrix=transform)['verts']
        for v in verts:
            for f in v.link_faces:
                f.material_index = metal
    cone(0, 0, .08, .56, .49, .20)
    cone(0, 0, .28, .44, .33, .30)
    for sign in (-1, 1):
        cone(.04, sign*.25, .36, .20, .14, .7, 'X')
        cone(.85, sign*.25, .36, .085, .052, 1.18, 'X')
        cone(1.4, sign*.25, .36, .077, .077, .17, 'X')


def generate_spaceship(seed, stations, material, metal, recess, turret_ids=(), asymmetry=.12):
    """Station tuples set X, beam, height, vertical offset and corrugation count.
    Return arrays for joining into a single instancing mesh without context operators.
    """
    rng = Random(seed)
    bm = bmesh.new()
    x,w,h,z,_ = stations[0]
    verts = [bm.verts.new((x, a*w, z+b*h)) for a,b in
             ((-.32,-.5),(.32,-.5),(.5,-.28),(.5,.28),(.32,.5),(-.32,.5),(-.5,.28),(-.5,-.28))]
    # Start a closed extrusion by stitching the first two sections.
    dx = (stations[1][0]-x)*.08
    front = [bm.verts.new(v.co + Vector((dx,0,0))) for v in verts]
    rear = bm.faces.new(verts[::-1])
    face = bm.faces.new(front)
    for j in range(8):
        bm.faces.new((verts[j-1],verts[j],front[j],front[j-1]))
    for f in bm.faces:
        f.material_index = material
    bm.normal_update()
    x += dx
    guns = []
    for i,(end,b,t,level,ribs) in enumerate(stations[1:]):
        if ribs:
            face = ribbed_extrude_face(bm, face, end-x, ribs, .85)
        else:
            face = extrude_face(bm,face,end-x)
        scale_face(bm, face, 1,b/w,t/h)
        bmesh.ops.translate(bm, vec=(0,0,level-z), verts=list(face.verts))
        x,w,h,z = end,b,t,level
        if i in turret_ids:
            adj = [f for e in face.edges for f in e.link_faces if f != face]
            guns.append((max(adj,key=lambda f:f.calc_center_median().z),min(1.3,b*.56)))
    bm.normal_update()
    add_exhaust_to_face(bm,rear,.33,recess)
    for f in list(bm.faces):
        if not f.is_valid or len(f.verts)!=4 or abs(f.normal.y)<.95 or f.calc_area()<.36:
            continue
        # Layered auxiliary hulls and shallow greeble grids on broad side faces.
        if rng.random()<asymmetry:
            for _ in range(rng.randint(1,3)):
                f = extrude_face(bm,f,rng.uniform(.10,.24))
                scale_face(bm,f,.83,1,.8)
                f.material_index = metal
        elif rng.random()<.6:
            cells=bmesh.ops.subdivide_edges(bm, edges=list(f.edges),cuts=2,use_grid_fill=True)
            for cell in cells['geom']:
                if isinstance(cell,bmesh.types.BMFace) and cell.is_valid and abs(cell.normal.y)>.95:
                    panel=extrude_face(bm,cell,rng.uniform(.02,.10))
                    scale_face(bm,panel,.91,1,.85)
                    panel.material_index=rng.choice((material,metal,recess))
    for top,size in guns:
        if top.is_valid: add_weapons_to_face(bm,top,size,metal)
    bm.verts.index_update()
    result = ([tuple(v.co) for v in bm.verts],
              [tuple(v.index for v in f.verts) for f in bm.faces],
              [f.material_index for f in bm.faces])
    bm.free()
    return result
