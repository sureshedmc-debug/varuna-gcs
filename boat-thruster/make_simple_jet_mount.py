"""
Simple fold-up mount WITH the jet look: the motor holder and the jet cowling are ONE print.

  jet_holder_pipeXX.stl : pipe socket + streamlined nose + motor seat + cover over the motor can
                          + 12 intake bars + cowling round the prop. The motor slides in from the
                          back and screws on from the nose. (the one required print)
  jet_nozzle_simple.stl : optional 2nd print - straightening vanes, tail cone, chevron exit.
                          It has to be separate, otherwise the prop could not be put on.

Hangs on a PVC pipe from a steel door hinge on the back wall, same as simple_mount.

    blender -b --factory-startup --python make_simple_jet_mount.py -- <out folder>

Axes: x = aft, z = up. Motor axis at y = 0, z = ZM. Pipe axis at x = 20 in the part.
"""
import bpy, os, sys, math
import numpy as np
from mathutils import Vector
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import meshlib as M
import navy_design as D

argv = sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else []
HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.abspath(argv[0]) if argv else os.path.join(HERE, 'simple_jet_mount')
os.makedirs(OUT, exist_ok=True)
bpy.ops.wm.read_factory_settings(use_empty=True)

PIPES = {'pipe20': 20.0, 'pipe25': 25.0}
ZM = -200.0
XT = 20.0
X_BASE = 38.0                                 # motor base sits on the holder's back face
X_CANEND = X_BASE + D.MOTOR_LEN               # 68
X_HUB = X_CANEND + D.COLLET_LEN               # 77, prop hub 77..84, nut 84..88
R_DUCT, R_OUT = 32.5, 37.5                    # prop tip 31 -> 1.5 mm gap
X_LIP = 35.5
X_JOINT = (85.5, 91.5)
X_EXIT = 117.5
X_CONE = 89.5
JOINT_ANG = (0, 120, 240)
VANE_ANG = [30 + 60 * k for k in range(6)]
BAR_ANG = [15 + 30 * k for k in range(12)]    # gap straight up for the motor wires
PIN = (2.0, -20.0)
SOCK_TOP, SOCK_BOT = ZM + 45.0, ZM + 12.0


def mv(VF, dz=ZM):
    V, F = VF; V = V.copy(); V[:, 2] += dz
    return V, F


def cyl_x(r, y, z, x0, x1, n=32):
    return M.prism(M.circle(r, y, z, n), 'x', x0, x1)


def radial_cyl(r, x, ang, r0, r1, n=20):
    return mv(M.rot_x(M.prism(M.circle(r, x, 0, n), 'z', r0, r1), math.radians(ang) - math.pi / 2))


def jet_holder(name, od):
    rb = od / 2 + 0.25
    th = np.linspace(0, math.pi / 2, 14)
    nose = [(-20.0, 0.0)] + [(-20.0 + 22.0 * (1 - math.cos(t)), 15.0 * math.sin(t)) for t in th[1:]] \
        + [(X_BASE, 15.0), (X_BASE, 0.0)]
    core = [(36.0, 13.0), (36.0, 15.2), (40.5, 17.0), (69.5, 17.0), (74.5, 16.3), (74.5, 15.3),
            (X_BASE, 15.3), (X_BASE, 13.0)]
    cowl = [(X_LIP, 34.5), (X_LIP + 2, 33.2), (X_LIP + 6, R_DUCT), (X_JOINT[1], R_DUCT), (X_JOINT[1], 35.0),
            (X_JOINT[0], 35.0), (X_JOINT[0], R_OUT), (X_LIP + 8, R_OUT), (X_LIP + 3, 37.0),
            (X_LIP + 0.6, 36.0), (X_LIP, 35.3)]
    parts = [mv(M.revolve_loop(nose, 64)), mv(M.revolve_loop(core, 96)), mv(M.revolve_loop(cowl, 128)),
             M.prism(M.circle(rb + 4.0, XT, 0, 64), 'z', ZM, SOCK_TOP)]
    for a in BAR_ANG:
        t = 2.2 if a in (45, 135, 225, 315) else 1.4
        parts.append(mv(M.radial_plate([(X_BASE, 16.0), (X_BASE, 34.0), (X_BASE + 5.5, 33.0),
                                        (X_BASE + 5.5, 16.0)], t, math.radians(a))))
    ob = M.union_all(name, parts)
    cuts = [M.prism(M.circle(rb, XT, 0, 64), 'z', SOCK_BOT, SOCK_TOP + 1),          # pipe socket
            cyl_x(15.3, 0, ZM, X_BASE, 76.0, 96),                                    # motor bay (clean bore)
            cyl_x(5.0, 0, ZM, X_BASE - 6, X_BASE + 1),                               # shaft end / circlip
            cyl_x(4.0, 0, ZM + 24, XT, X_BASE + 2),                                  # wires: pipe -> intake
            M.box(X_BASE, 76.0, -3.0, 3.0, ZM + 13.0, ZM + 19.0),                    # wire slot over the can
            M.prism(M.circle(1.65, XT, ZM + 32, 24), 'y', -40, 40)]                  # M3 pin through pipe
    for i, a in enumerate((45, 135, 225, 315)):                                      # A2212 base 4 x M3
        r = D.SCREW_R[i % 2]; cy, cz = r * math.cos(math.radians(a)), ZM + r * math.sin(math.radians(a))
        cuts.append(cyl_x(1.65, cy, cz, X_BASE - 6, X_BASE + 1))
        cuts.append(cyl_x(3.2, cy, cz, -30.0, X_BASE - 5))                          # screwdriver access
    cuts += [radial_cyl(1.25, X_JOINT[0] + 3, a, 31.0, 36.0) for a in JOINT_ANG]   # nozzle screw pilots
    return M.cut_all(ob, cuts)


def jet_nozzle():
    shell = [(X_JOINT[0], 35.15), (X_JOINT[1], 35.15), (X_JOINT[1], R_DUCT), (X_EXIT, 30.0),
             (X_EXIT, 32.0), (X_JOINT[1], R_OUT), (X_JOINT[0], R_OUT)]
    cone = [(X_CONE, 0.0), (X_CONE, 10.0), (X_CONE + 8, 9.2), (X_CONE + 16, 7.2), (X_CONE + 24, 4.6),
            (X_CONE + 30, 2.2), (X_CONE + 35, 0.0)]
    parts = [M.revolve_loop(shell, 128), M.revolve_loop(cone, 64)]
    for a in VANE_ANG:
        parts.append(M.radial_plate([(X_CONE, 8.0), (X_CONE, 32.3), (X_JOINT[1], 32.3), (X_JOINT[1], 33.0),
                                     (X_CONE + 24, 30.6), (X_CONE + 24, 3.0)], 1.6, math.radians(a)))
    ob = M.union_all('jet_nozzle_simple', parts)
    cuts = [M.rot_x(M.prism(M.circle(1.7, X_JOINT[0] + 3, 0, 20), 'z', 34.0, 39.0), math.radians(a) - math.pi / 2)
            for a in JOINT_ANG]
    for a in [60 * k for k in range(6)]:
        wedge = M.prism(np.array([(X_EXIT + 1, -4.5), (X_EXIT + 1, 4.5), (X_EXIT - 6, 0.0)]), 'z', 28.0, 34.0)
        cuts.append(M.rot_x(wedge, math.radians(a) - math.pi / 2))
    ob = M.cut_all(ob, cuts)
    ob.data.transform(__import__('mathutils').Matrix.Translation((0, 0, ZM)))
    return ob


objs, report = {}, []
for tag, od in PIPES.items():
    objs[tag] = jet_holder('jet_holder_' + tag, od)
objs['nozzle'] = jet_nozzle()
for ob in objs.values():
    bad, vol, lo, hi = M.check(ob)
    line = (f'{ob.name}: {len(ob.data.polygons)} triangles, non-manifold edges {bad}, {vol:.1f} cm3 '
            f'(~{vol*1.27:.0f} g PETG solid), {hi[0]-lo[0]:.1f} x {hi[1]-lo[1]:.1f} x {hi[2]-lo[2]:.1f} mm')
    print(line); report.append(line)
    M.export_stl(ob, os.path.join(OUT, ob.name + '.stl'))
report.append(f'pipe length: {PIN[1] - SOCK_BOT:.0f} mm')
open(os.path.join(OUT, 'build_report.txt'), 'w').write('\n'.join(report) + '\n')
print(report[-1])

# ---------------- previews (20 mm pipe) ----------------
sc = bpy.context.scene
sc.render.engine = 'BLENDER_WORKBENCH'
sh = sc.display.shading; sh.light = 'STUDIO'; sh.color_type = 'OBJECT'; sh.show_cavity = True
sc.render.resolution_x, sc.render.resolution_y = 1400, 1000
w = bpy.data.worlds.new('w'); w.color = (0.93, 0.95, 0.97); sc.world = w
C = D.COLOURS
objs['pipe25'].hide_render = True
od = PIPES['pipe20']; xp = PIN[0] + 2.0 + od / 2; dx = xp - XT

for (z0, z1), col in (((-150, -100), (0.02, 0.45, 0.12)), ((-100, -50), (0.95, 0.95, 0.93)), ((-50, 0), (1.0, 0.3, 0.02))):
    o = M.mk('wall', M.box(-40, 0, -90, 90, z0, z1)); o.color = (*col, 1)
o = M.mk('water', M.box(-200, 240, 80, 82, -137, -133)); o.color = (0.2, 0.5, 0.95, 1)
steel = (0.72, 0.73, 0.75, 1)
o = M.mk('leaf_a', M.box(0, 2, -37.5, 37.5, PIN[1] - 30, PIN[1])); o.color = steel

piv = bpy.data.objects.new('piv', None); bpy.context.collection.objects.link(piv)
piv.location = (PIN[0], 0, PIN[1]); bpy.context.view_layer.update()
fold = []
o = M.mk('leaf_b', M.box(2, 4, -37.5, 37.5, PIN[1] - 30, PIN[1])); o.color = steel; fold.append(o)
o = M.mk('knuckle', M.prism(M.circle(3.0, PIN[0], PIN[1], 24), 'y', -37.5, 37.5)); o.color = steel; fold.append(o)
o = M.mk('pipe', M.prism(M.circle(od / 2, xp, 0, 48), 'z', SOCK_BOT, PIN[1])); o.color = (0.93, 0.93, 0.9, 1); fold.append(o)
for z in (PIN[1] - 8, PIN[1] - 22):
    o = M.mk('bolt_b', M.merge(cyl_x(2.5, 0, z, 2, xp + od / 2 + 4), cyl_x(4.5, 0, z, xp + od / 2, xp + od / 2 + 4, 6)))
    o.color = (0.3, 0.3, 0.32, 1); fold.append(o)
holder, noz = objs['pipe20'], objs['nozzle']
holder.color = (0.32, 0.35, 0.4, 1); noz.color = (0.15, 0.16, 0.19, 1)
for o in (holder, noz):
    o.location = (dx, 0, 0); fold.append(o)
motor = []
for n, geo, c in (('can', M.cyl_x(13.85, X_BASE + 2, X_CANEND, 64), 'gold'),
                  ('base', M.cyl_x(12.5, X_BASE, X_BASE + 2, 64), 'grey'),
                  ('collet', M.cyl_x(4.5, X_CANEND, X_HUB, 32), 'chrome')):
    o = M.mk(n, geo); o.location = (dx, 0, ZM); o.color = (*C[c], 1); fold.append(o); motor.append(o)
pf = os.path.join(HERE, 'direct_prop', 'direct_prop_M5_RH.stl')
if os.path.exists(pf):
    bpy.ops.wm.stl_import(filepath=pf); p = bpy.context.selected_objects[0]
    p.location = (dx + X_HUB, 0, ZM); p.color = (*C['orange'], 1); fold.append(p); motor.append(p)
bpy.context.view_layer.update()
for o in fold:
    mw = o.matrix_world.copy(); o.parent = piv; o.matrix_world = mw

cam = bpy.data.objects.new('cam', bpy.data.cameras.new('cam')); bpy.context.collection.objects.link(cam)
sc.camera = cam


def shot(fname, loc, target, lens=40):
    cam.data.lens = lens; cam.location = Vector(loc)
    cam.rotation_euler = (Vector(target) - Vector(loc)).to_track_quat('-Z', 'Y').to_euler()
    sc.render.filepath = os.path.join(OUT, fname); bpy.ops.render.render(write_still=True)


shot('jet_mount_side.png', (40, -540, -100), (30, 0, -110), 40)
shot('jet_mount_back_3d.png', (360, -260, -40), (40, 0, -150), 40)
shot('jet_mount_front_3d.png', (-200, -260, -230), (30, 0, -185), 40)

# cutaway of holder + nozzle
cuts = []
for src in (holder, noz):
    c = src.copy(); c.data = src.data.copy(); bpy.context.collection.objects.link(c)
    c.parent = None; c.matrix_world = src.matrix_world.copy()
    c.location = (0, 0, 0); c.rotation_euler = (0, 0, 0); bpy.context.view_layer.update()
    M.boolean(c, M.mk('half', M.box(-60, 200, -90, 0, -300, 0)), 'DIFFERENCE')
    c.location = src.matrix_world.translation; src.hide_render = True; cuts.append(c)
shot('jet_mount_cutaway.png', (60, -400, -170), (50, 0, -195), 45)
for c in cuts:
    c.hide_render = True
holder.hide_render = noz.hide_render = False

piv.rotation_euler = (0, -math.radians(100), 0)
shot('jet_mount_folded.png', (140, -600, 0), (100, 0, -30), 40)
print('done ->', OUT)
