"""
Simplest fold-up motor mount: ONE printed part + one PVC pipe + one steel door hinge.

  motor_holder_pipeXX.stl : the only print. Pushes onto the bottom of the PVC pipe; the A2212
                            screws to its back face; streamlined nose; wire hole into the pipe.
  PVC pipe (the main rod) : hangs from a 75 mm (3") steel butt hinge (door hinge) bolted to the
                            outside of the back wall. Thrust presses the pipe against the wall;
                            lift it and it folds up and back; undo 2 wing nuts and it comes off.

    blender -b --factory-startup --python make_simple_mount.py -- <out folder>

Axes: x = aft, z = up. Back wall outer face x = 0, top z = 0, hull bottom z = -150,
water line about z = -135. Hinge pin at z = -20.
"""
import bpy, os, sys, math
import numpy as np
from mathutils import Vector
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import meshlib as M
import navy_design as D

argv = sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else []
HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.abspath(argv[0]) if argv else os.path.join(HERE, 'simple_mount')
os.makedirs(OUT, exist_ok=True)
bpy.ops.wm.read_factory_settings(use_empty=True)

PIPES = {'pipe20': 20.0, 'pipe25': 25.0}      # PVC pipe outside diameter (mm)
ZM = -200.0                                   # motor shaft, 65 mm under water
PLATE_AFT = 38.0
PIN = (2.0, -20.0)                            # hinge pin (x, z)
LEAF = 30.0                                   # hinge leaf width (pin to edge)
SOCK_TOP = ZM + 45.0
SOCK_BOT = ZM + 12.0                          # bottom of the pipe socket


def move(VF, dx=0.0, dz=0.0):
    V, F = VF; V = V.copy(); V[:, 0] += dx; V[:, 2] += dz
    return V, F


def cyl_x(r, y, z, x0, x1, n=32):
    return M.prism(M.circle(r, y, z, n), 'x', x0, x1)


def holder(name, od):
    """Built with the pipe axis at x = 20 (same pod as motor_mounts, socket sized to the pipe)."""
    xt, rb = 20.0, od / 2 + 0.25
    th = np.linspace(0, math.pi / 2, 14)
    prof = [(-20.0, 0.0)] + [(-20.0 + 22.0 * (1 - math.cos(t)), 15.0 * math.sin(t)) for t in th[1:]] \
        + [(PLATE_AFT, 15.0), (PLATE_AFT, 0.0)]
    ob = M.union_all(name, [move(M.revolve_loop(prof, 64), dz=ZM),
                            M.prism(M.circle(rb + 4.0, xt, 0, 64), 'z', ZM, SOCK_TOP)])
    cuts = [M.prism(M.circle(rb, xt, 0, 64), 'z', SOCK_BOT, SOCK_TOP + 1),        # pipe socket
            cyl_x(5.0, 0, ZM, PLATE_AFT - 6, PLATE_AFT + 1),                        # shaft end / circlip
            cyl_x(4.0, 0, ZM + 24, xt, xt + rb + 8),                                # wire hole into the pipe
            M.prism(M.circle(1.65, xt, ZM + 32, 24), 'y', -40, 40)]                 # M3 pin through pipe
    for i, a in enumerate((45, 135, 225, 315)):                                     # A2212 base 4 x M3
        r = D.SCREW_R[i % 2]; cy, cz = r * math.cos(math.radians(a)), ZM + r * math.sin(math.radians(a))
        cuts.append(cyl_x(1.65, cy, cz, PLATE_AFT - 6, PLATE_AFT + 1))
        cuts.append(cyl_x(3.2, cy, cz, -30.0, PLATE_AFT - 5))                      # screwdriver access
    return M.cut_all(ob, cuts)


objs, report = {}, []
for tag, od in PIPES.items():
    ob = holder('motor_holder_' + tag, od); objs[tag] = ob
    bad, vol, lo, hi = M.check(ob)
    line = (f'{ob.name}: {len(ob.data.polygons)} triangles, non-manifold edges {bad}, {vol:.1f} cm3 '
            f'(~{vol*1.27:.0f} g PETG solid), {hi[0]-lo[0]:.1f} x {hi[1]-lo[1]:.1f} x {hi[2]-lo[2]:.1f} mm')
    print(line); report.append(line)
    M.export_stl(ob, os.path.join(OUT, ob.name + '.stl'))
pipe_len = PIN[1] - SOCK_BOT
report.append(f'pipe length: {pipe_len:.0f} mm (top at the hinge pin, bottom fully in the socket)')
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
od = PIPES['pipe20']; xp = PIN[0] + 2.0 + od / 2          # pipe axis: on the outside of leaf B

for (z0, z1), col in (((-150, -100), (0.02, 0.45, 0.12)), ((-100, -50), (0.95, 0.95, 0.93)), ((-50, 0), (1.0, 0.3, 0.02))):
    o = M.mk('wall', M.box(-40, 0, -90, 90, z0, z1)); o.color = (*col, 1)
o = M.mk('water', M.box(-200, 220, 80, 82, -137, -133)); o.color = (0.2, 0.5, 0.95, 1)
steel = (0.72, 0.73, 0.75, 1)
leaf_a = M.mk('leaf_a', M.box(0, 2, -37.5, 37.5, PIN[1] - LEAF, PIN[1])); leaf_a.color = steel
for y in (-25.0, 25.0):
    o = M.mk('bolt_a', cyl_x(4.5, y, PIN[1] - 15, 2, 3.5, 20)); o.color = (0.3, 0.3, 0.32, 1)

# everything that folds, built around the hinge pin, parented to an empty on the pin
piv = bpy.data.objects.new('piv', None); bpy.context.collection.objects.link(piv)
piv.location = (PIN[0], 0, PIN[1]); bpy.context.view_layer.update()
fold = []
o = M.mk('leaf_b', M.box(2, 4, -37.5, 37.5, PIN[1] - LEAF, PIN[1])); o.color = steel; fold.append(o)
o = M.mk('knuckle', M.prism(M.circle(3.0, PIN[0], PIN[1], 24), 'y', -37.5, 37.5)); o.color = steel; fold.append(o)
pipe = M.mk('pipe', M.prism(M.circle(od / 2, xp, 0, 48), 'z', SOCK_BOT, PIN[1])); pipe.color = (0.93, 0.93, 0.9, 1); fold.append(pipe)
for z in (PIN[1] - 8, PIN[1] - 22):
    o = M.mk('bolt_b', M.merge(cyl_x(2.5, 0, z, 2, xp + od / 2 + 4), cyl_x(4.5, 0, z, xp + od / 2, xp + od / 2 + 4, 6)))
    o.color = (0.3, 0.3, 0.32, 1); fold.append(o)
h = objs['pipe20']; h.location = (xp - 20.0, 0, 0); h.color = (0.15, 0.16, 0.19, 1); fold.append(h)
mx = xp - 20.0
for n, geo, c in (('can', M.cyl_x(13.85, PLATE_AFT + 2, PLATE_AFT + D.MOTOR_LEN, 64), 'gold'),
                  ('base', M.cyl_x(12.5, PLATE_AFT, PLATE_AFT + 2, 64), 'grey'),
                  ('collet', M.cyl_x(4.5, PLATE_AFT + D.MOTOR_LEN, PLATE_AFT + D.MOTOR_LEN + D.COLLET_LEN, 32), 'chrome')):
    o = M.mk(n, geo); o.location = (mx, 0, ZM); o.color = (*C[c], 1); fold.append(o)
pf = os.path.join(HERE, 'direct_prop', 'direct_prop_M5_RH.stl')
if os.path.exists(pf):
    bpy.ops.wm.stl_import(filepath=pf); p = bpy.context.selected_objects[0]
    p.location = (mx + PLATE_AFT + D.MOTOR_LEN + D.COLLET_LEN, 0, ZM); p.color = (*C['orange'], 1); fold.append(p)
bpy.context.view_layer.update()
for o in fold:
    mw = o.matrix_world.copy(); o.parent = piv; o.matrix_world = mw

cam = bpy.data.objects.new('cam', bpy.data.cameras.new('cam')); bpy.context.collection.objects.link(cam)
sc.camera = cam


def shot(fname, loc, target, lens=40):
    cam.data.lens = lens; cam.location = Vector(loc)
    cam.rotation_euler = (Vector(target) - Vector(loc)).to_track_quat('-Z', 'Y').to_euler()
    sc.render.filepath = os.path.join(OUT, fname); bpy.ops.render.render(write_still=True)


shot('simple_running_side.png', (30, -520, -100), (20, 0, -105), 40)
shot('simple_running_3d.png', (330, -300, 40), (10, 0, -100), 40)
piv.rotation_euler = (0, -math.radians(100), 0)
shot('simple_folded.png', (120, -560, -10), (90, 0, -30), 40)
print('done ->', OUT)
