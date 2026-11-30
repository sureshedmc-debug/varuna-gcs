"""
Jet-engine style cover for the A2212 + direct-mount prop on the motor_pod (motor_mounts A or B).

  jet_front  : mounting flange (goes between the pod and the motor, held by the motor's own
               4 M3 screws - so it is always centred on the shaft), a smooth cover over the
               spinning motor can, 12 intake bars (also a guard against plastic bags / bottles),
               and the outer cowling with a rounded intake lip around the prop.
  jet_nozzle : slides on the back of the cowling (3 small M3 screws). Gently converging nozzle,
               6 straightening vanes that take the swirl out of the water, a tail cone over the
               prop nut, and a 6-petal chevron exit like a fighter-jet nozzle.

Water path: in through the ring between the motor cover and the lip -> prop -> vanes -> out.
Everything is coaxial with the motor axis (x), axis at y = z = 0 here.

    blender -b --factory-startup --python make_jet_cover.py -- <out folder>
"""
import bpy, os, sys, math
import numpy as np
from mathutils import Vector
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import meshlib as M
import navy_design as D

argv = sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else []
HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.abspath(argv[0]) if argv else os.path.join(HERE, 'jet_cover')
os.makedirs(OUT, exist_ok=True)
bpy.ops.wm.read_factory_settings(use_empty=True)

POD_FACE = 38.0                  # aft face of motor_pod (motor_mounts)
FLANGE = 2.5
X_BASE = POD_FACE + FLANGE       # motor base face moves back 2.5 mm -> use M3 x 10 screws
X_CANEND = X_BASE + D.MOTOR_LEN  # 70.5
X_HUB = X_CANEND + D.COLLET_LEN  # 79.5 prop hub front, hub 7 mm long
R_DUCT = 32.5                    # prop tip 31 -> 1.5 mm gap
R_OUT = 37.5
X_JOINT = (88.0, 94.0)
X_EXIT = 120.0
JOINT_ANG = (0, 120, 240)        # joint screws, between the vanes
VANE_ANG = [30 + 60 * k for k in range(6)]
BAR_ANG = [15 + 30 * k for k in range(12)]     # no bar straight up (90): motor wires go there


def radial_cyl(r, x, ang, r0, r1, n=20):
    return M.rot_x(M.prism(M.circle(r, x, 0, n), 'z', r0, r1), math.radians(ang) - math.pi / 2)


def jet_front():
    # open at the back so the motor slides in from behind (can r 13.85, cover bore r 15.3)
    core = [(POD_FACE, 5.2), (POD_FACE, 15.0), (X_BASE, 17.0), (72.0, 17.0), (77.0, 16.3),
            (77.0, 15.3), (X_BASE, 15.3), (X_BASE, 5.2)]
    cowl = [(38.0, 34.5), (40.0, 33.2), (44.0, R_DUCT), (X_JOINT[1], R_DUCT), (X_JOINT[1], 35.0),
            (X_JOINT[0], 35.0), (X_JOINT[0], R_OUT), (46.0, R_OUT), (41.0, 37.0), (38.6, 36.0), (38.0, 35.3)]
    parts = [M.revolve_loop(core, 96), M.revolve_loop(cowl, 128)]
    for a in BAR_ANG:
        t = 2.2 if a in (45, 135, 225, 315) else 1.4
        parts.append(M.radial_plate([(X_BASE, 16.0), (X_BASE, 34.0), (46.0, 33.0), (46.0, 16.0)], t, math.radians(a)))
    ob = M.union_all('jet_front', parts)
    cuts = [M.box(X_BASE, 78.0, -3.0, 3.0, 13.0, 19.0)]                       # wire slot along the top
    for i, a in enumerate((45, 135, 225, 315)):                               # motor screws pass through
        r = D.SCREW_R[i % 2]
        cuts.append(M.prism(M.circle(1.7, r * math.cos(math.radians(a)), r * math.sin(math.radians(a)), 24),
                            'x', POD_FACE - 1, X_BASE + 1))
    cuts += [radial_cyl(1.25, 91.0, a, 31.0, 36.0) for a in JOINT_ANG]       # M3 pilot holes
    return M.cut_all(ob, cuts)


def jet_nozzle():
    shell = [(X_JOINT[0], 35.15), (X_JOINT[1], 35.15), (X_JOINT[1], R_DUCT), (X_EXIT, 30.0),
             (X_EXIT, 32.0), (X_JOINT[1], R_OUT), (X_JOINT[0], R_OUT)]
    cone = [(92.0, 0.0), (92.0, 10.0), (100.0, 9.2), (108.0, 7.2), (116.0, 4.6), (122.0, 2.2), (127.0, 0.0)]
    parts = [M.revolve_loop(shell, 128), M.revolve_loop(cone, 64)]
    for a in VANE_ANG:
        parts.append(M.radial_plate([(92.0, 8.0), (92.0, 32.3), (94.0, 32.3), (94.0, 33.0),
                                     (116.0, 30.6), (116.0, 3.0)], 1.6, math.radians(a)))
    ob = M.union_all('jet_nozzle', parts)
    cuts = [radial_cyl(1.7, 91.0, a, 34.0, 39.0) for a in JOINT_ANG]          # M3 clearance
    for a in [60 * k for k in range(6)]:                                       # chevron exit
        wedge = M.prism(np.array([(X_EXIT + 1, -4.5), (X_EXIT + 1, 4.5), (X_EXIT - 6, 0.0)]), 'z', 28.0, 34.0)
        cuts.append(M.rot_x(wedge, math.radians(a) - math.pi / 2))
    return M.cut_all(ob, cuts)


objs = {'jet_front': jet_front(), 'jet_nozzle': jet_nozzle()}
report = []
for name, ob in objs.items():
    bad, vol, lo, hi = M.check(ob)
    line = (f'{name}: {len(ob.data.polygons)} triangles, non-manifold edges {bad}, {vol:.1f} cm3 '
            f'(~{vol*1.27:.0f} g PETG solid), {hi[0]-lo[0]:.1f} x {hi[1]-lo[1]:.1f} x {hi[2]-lo[2]:.1f} mm')
    print(line); report.append(line)
    M.export_stl(ob, os.path.join(OUT, name + '.stl'))
a_in = math.pi * (R_DUCT**2 - 10.0**2); a_out = math.pi * (30.0**2 - 2.6**2)
report.append(f'prop annulus {a_in:.0f} mm2, nozzle exit {a_out:.0f} mm2, ratio {a_out/a_in:.2f}')
open(os.path.join(OUT, 'build_report.txt'), 'w').write('\n'.join(report) + '\n')
print(report[-1])

# ---------------- previews ----------------
ZM = -200.0
sc = bpy.context.scene
sc.render.engine = 'BLENDER_WORKBENCH'
sh = sc.display.shading; sh.light = 'STUDIO'; sh.color_type = 'OBJECT'; sh.show_cavity = True
sc.render.resolution_x, sc.render.resolution_y = 1400, 1000
w = bpy.data.worlds.new('w'); w.color = (0.93, 0.95, 0.97); sc.world = w
C = D.COLOURS
objs['jet_front'].color = (0.32, 0.35, 0.4, 1)
objs['jet_nozzle'].color = (0.16, 0.17, 0.2, 1)
for o in objs.values():
    o.location = (0, 0, ZM)


def imp(path, loc, col):
    if not os.path.exists(path):
        return None
    bpy.ops.wm.stl_import(filepath=path); o = bpy.context.selected_objects[0]
    o.location = loc; o.color = col; return o


extra = []
pod = imp(os.path.join(HERE, 'motor_mounts', 'motor_pod.stl'), (0, 0, 0), (0.2, 0.22, 0.26, 1))
prop = imp(os.path.join(HERE, 'direct_prop', 'direct_prop_M5_RH.stl'), (X_HUB, 0, ZM), (*C['orange'], 1))
tube = M.mk('tube', M.prism(M.circle(10.0, 20.0, 0, 48), 'z', ZM + 12, -120)); tube.color = (0.75, 0.76, 0.78, 1)
for n, geo, c in (('can', M.cyl_x(13.85, X_BASE + 2, X_CANEND, 64), 'gold'),
                  ('base', M.cyl_x(12.5, X_BASE, X_BASE + 2, 64), 'grey'),
                  ('collet', M.cyl_x(4.5, X_CANEND, X_HUB, 32), 'chrome'),
                  ('nut', M.prism(D.hexagon(8.0), 'x', X_HUB + 7, X_HUB + 11), 'steel')):
    o = M.mk(n, geo); o.location = (0, 0, ZM); o.color = (*C[c], 1); extra.append(o)
hull = M.mk('hull', M.box(-200, 0, -90, 90, -150, -100)); hull.color = (0.02, 0.45, 0.12, 1)
water = M.mk('water', M.box(-200, 220, 80, 82, -137, -133)); water.color = (0.2, 0.5, 0.95, 1)

cam = bpy.data.objects.new('cam', bpy.data.cameras.new('cam')); bpy.context.collection.objects.link(cam)
sc.camera = cam


def shot(fname, loc, target, lens=50):
    cam.data.lens = lens; cam.location = Vector(loc)
    cam.rotation_euler = (Vector(target) - Vector(loc)).to_track_quat('-Z', 'Y').to_euler()
    sc.render.filepath = os.path.join(OUT, fname); bpy.ops.render.render(write_still=True)


shot('jet_assembled_3d.png', (260, -250, -90), (60, 0, -185), 45)
shot('jet_assembled_front.png', (-180, -190, -150), (60, 0, -195), 45)
shot('jet_side.png', (60, -480, -170), (40, 0, -175), 45)

# cutaway: cut both covers in half
cut_objs = []
for n in ('jet_front', 'jet_nozzle'):
    src = objs[n]; c = src.copy(); c.data = src.data.copy(); bpy.context.collection.objects.link(c)
    c.location = (0, 0, 0); bpy.context.view_layer.update()
    M.boolean(c, M.mk('half', M.box(-50, 200, -90, 0, -90, 90)), 'DIFFERENCE')  # mesh is local (axis z = 0)
    c.location = (0, 0, ZM); src.hide_render = True; cut_objs.append(c)
shot('jet_cutaway.png', (70, -330, -150), (70, 0, -200), 45)
for c in cut_objs:
    c.hide_render = True
for n in objs:
    objs[n].hide_render = False

# exploded along the shaft
# assembly order: cover on the pod -> motor slides in from the back -> prop -> nut -> nozzle
objs['jet_front'].location = (40, 0, ZM)
for o in extra[:3]:
    o.location = (110, 0, ZM)
if prop:
    prop.location = (X_HUB + 130, 0, ZM)
extra[3].location = (145, 0, ZM)
objs['jet_nozzle'].location = (175, 0, ZM)
shot('jet_exploded.png', (170, -620, -120), (150, 0, -195), 45)
print('done ->', OUT)
