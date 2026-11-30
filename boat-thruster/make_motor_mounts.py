"""
Two stronger A2212 motor mounts for the back wall (transom) of the VARUNA foam boat.
Both use a store-bought 20 mm tube as the leg (PVC electrical conduit or aluminium) and the
same printed motor pod, so the printed parts only take short, low-stress loads.

  A  Kick-up clamp   : clamps over the top of the back wall (no holes in the boat). The leg
                       hangs on a pivot. Forward thrust presses the leg against a flat stop on
                       the bracket; if the motor hits a stick or the bottom it swings up instead
                       of breaking. Optional M4 lock pin holds it down for reverse.
  B  Slide-in sleeve : a plate with two collars bolted to the back wall. The leg drops in from
                       the top and a clamp collar with a key sets the depth and keeps the motor
                       pointing straight back. Lift it out to remove.

    blender -b --factory-startup --python make_motor_mounts.py -- <out folder>

Axes: x = aft (away from the boat), y = sideways, z = up.
Back wall: outer face x = 0, inner face x = -40, top z = 0, hull bottom z = -150,
water line about z = -135 (light foam boat floats ~15 mm deep).
"""
import bpy, os, sys, math
import numpy as np
from mathutils import Vector
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import meshlib as M
import navy_design as D

argv = sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else []
HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.abspath(argv[0]) if argv else os.path.join(HERE, 'motor_mounts')
os.makedirs(OUT, exist_ok=True)
bpy.ops.wm.read_factory_settings(use_empty=True)

WALL = 40.0
Z_HULL, Z_WATER = -150.0, -135.0
XT = 20.0                 # tube axis (aft of the wall)
ZM = -200.0               # motor shaft: 65 mm under water, prop top 34 mm under water
R_TUBE = 10.0             # 20 mm OD tube
R_BORE = 10.25            # printed socket hole for the tube
PLATE_AFT = 38.0          # motor base face on the pod (motor can points aft)


def move(VF, dx=0.0, dy=0.0, dz=0.0):
    V, F = VF; V = V.copy(); V[:, 0] += dx; V[:, 1] += dy; V[:, 2] += dz
    return V, F


def cyl_z(r, x, y, z0, z1, n=64):
    return M.prism(M.circle(r, x, y, n), 'z', z0, z1)


def cyl_y(r, x, z, y0=-40.0, y1=40.0, n=32):
    return M.prism(M.circle(r, x, z, n), 'y', y0, y1)


def cyl_x(r, y, z, x0, x1, n=32):
    return M.prism(M.circle(r, y, z, n), 'x', x0, x1)


# ---------------- shared motor pod ----------------
def motor_pod():
    """Torpedo pod on the bottom of the tube. Motor screws to the aft face; screwdriver goes in
    through 4 access holes from the nose. Wires leave through the hole above the motor."""
    th = np.linspace(0, math.pi / 2, 14)
    prof = [(-20.0, 0.0)] + [(-20.0 + 22.0 * (1 - math.cos(t)), 15.0 * math.sin(t)) for t in th[1:]] \
        + [(PLATE_AFT, 15.0), (PLATE_AFT, 0.0)]
    body = move(M.revolve_loop(prof, 64), dz=ZM)
    ob = M.union_all('motor_pod', [body, cyl_z(14.0, XT, 0, ZM, ZM + 45)])
    cuts = [cyl_z(R_BORE, XT, 0, ZM + 12, ZM + 46),                               # tube socket
            cyl_x(5.0, 0, ZM, PLATE_AFT - 6, PLATE_AFT + 1),                       # shaft end / circlip
            cyl_x(4.0, 0, ZM + 24, XT, 40.0),                                      # wire exit, above motor
            cyl_y(1.65, XT, ZM + 32)]                                              # M3 pin through the tube
    for i, a in enumerate((45, 135, 225, 315)):                                    # A2212 base 4 x M3
        r = D.SCREW_R[i % 2]; cy, cz = r * math.cos(math.radians(a)), ZM + r * math.sin(math.radians(a))
        cuts.append(cyl_x(1.65, cy, cz, PLATE_AFT - 6, PLATE_AFT + 1))
        cuts.append(cyl_x(3.2, cy, cz, -30.0, PLATE_AFT - 5))                     # screwdriver access
    return M.cut_all(ob, cuts)


# ---------------- design A: kick-up clamp ----------------
PIV = (XT, -48.0)          # pivot (M6)
LOCK = (XT, -61.0)         # optional reverse lock (M4)
A_SOCK = (-112.0, -70.0)   # leg-top socket z range; its front face is the thrust stop
EAR_Y = (12.5, 19.0)
ear_poly = [(6, -34), (22, -35), (30, -40), (33, -48), (30, -58), (26, -66), (20, -69), (10, -66), (6, -60)]


def a_bracket():
    parts = [M.box(0, 6, -25, 25, A_SOCK[0], 8),                 # outer plate (stop face at x = 6)
             M.box(-58, 6, -25, 25, 0, 8),                       # bridge over the wall top
             M.box(-58, -50, -25, 25, -55, 8)]                   # inner jaw
    for s in (-1, 1):
        y0, y1 = sorted((s * EAR_Y[0], s * EAR_Y[1]))
        parts.append(M.prism(ear_poly, 'y', y0, y1))
    ob = M.union_all('A_clamp_bracket', parts)
    return M.cut_all(ob, [cyl_y(3.2, *PIV), cyl_y(2.2, *LOCK),
                          cyl_x(3.1, 0, -28, -60, -49),                               # M6 thumb screw
                          M.prism(M.circle(10.0 / math.sqrt(3), 0, -28, 6), 'x', -59, -54)])  # M6 nut trap


def a_pad():
    ob = M.mk('A_clamp_pad', cyl_x(16.0, 0, 0, 0, 5, 64))
    return M.cut_all(ob, [cyl_x(3.3, 0, 0, 3, 6)])


def a_leg_top():
    hy = EAR_Y[0] - 0.5
    parts = [M.prism(M.circle(11.0, *PIV, 64), 'y', -hy, hy),
             M.box(XT - 11, XT + 11, -hy, hy, A_SOCK[1] - 2, PIV[1]),
             cyl_z(14.0, XT, 0, *A_SOCK)]
    ob = M.union_all('A_leg_top', parts)
    return M.cut_all(ob, [cyl_y(3.2, *PIV), cyl_y(2.2, *LOCK),
                          cyl_z(R_BORE, XT, 0, A_SOCK[0] - 1, A_SOCK[1] - 4),
                          cyl_x(4.0, 0, A_SOCK[1] - 10, XT, XT + 20),              # wires out, aft side
                          cyl_y(1.65, XT, A_SOCK[0] + 14)])                       # M3 pin through the tube


# ---------------- design B: slide-in sleeve ----------------
B_PLATE = (-110.0, -22.0)
UP, LO = (-37.0, -22.0), (-110.0, -95.0)
B_BOLTS = [(y, z) for y in (-19.0, 19.0) for z in (-30.0, -102.0)]


def b_sleeve():
    parts = [M.box(0, 6, -25, 25, *B_PLATE), cyl_z(15.0, XT, 0, *UP), cyl_z(15.0, XT, 0, *LO)]
    for s in (-1, 1):
        y0, y1 = sorted((s * 11.0, s * 15.0))
        parts.append(M.box(6, XT, y0, y1, LO[0], UP[1]))               # side ribs join the collars
    ob = M.union_all('B_sleeve', parts)
    cuts = [cyl_z(R_BORE + 0.1, XT, 0, LO[0] - 1, UP[1] + 1),
            M.box(XT + 8, XT + 17, -3.2, 3.2, UP[1] - 4.5, UP[1] + 1)]  # key notch (aft)
    cuts += [cyl_x(2.7, y, z, -1, 7) for y, z in B_BOLTS]
    return M.cut_all(ob, cuts)


def b_backplate():
    ob = M.mk('B_backplate', M.box(-WALL - 4, -WALL, -25, 25, *B_PLATE))
    return M.cut_all(ob, [cyl_x(2.7, y, z, -WALL - 5, -WALL + 1) for y, z in B_BOLTS])


def b_collar():
    z0, z1 = UP[1], UP[1] + 12
    parts = [cyl_z(17.0, XT, 0, z0, z1),
             M.box(XT - 7, XT + 7, -26, -12, z0, z1),                            # clamp lugs
             M.box(XT + 9, XT + 15, -2.8, 2.8, z0 - 4, z0 + 1)]                 # key into the notch
    ob = M.union_all('B_depth_collar', parts)
    return M.cut_all(ob, [cyl_z(R_BORE, XT, 0, z0 - 5, z1 + 1),
                          M.box(XT - 1, XT + 1, -27, -9, z0 - 1, z1 + 1),         # slit
                          cyl_x(2.2, -21, (z0 + z1) / 2, XT - 8, XT + 8),         # M4 clamp bolt
                          M.prism(M.circle(7.0 / math.sqrt(3), -21, (z0 + z1) / 2, 6), 'x', XT + 4, XT + 8)])


parts = {'motor_pod': motor_pod(),
         'A_clamp_bracket': a_bracket(), 'A_clamp_pad': a_pad(), 'A_leg_top': a_leg_top(),
         'B_sleeve': b_sleeve(), 'B_backplate': b_backplate(), 'B_depth_collar': b_collar()}
report = []
for name, ob in parts.items():
    bad, vol, lo, hi = M.check(ob)
    line = (f'{name}: {len(ob.data.polygons)} triangles, non-manifold edges {bad}, {vol:.1f} cm3 '
            f'(~{vol*1.27:.0f} g PETG solid), {hi[0]-lo[0]:.1f} x {hi[1]-lo[1]:.1f} x {hi[2]-lo[2]:.1f} mm')
    print(line); report.append(line)
    M.export_stl(ob, os.path.join(OUT, name + '.stl'))
TUBE_A = (A_SOCK[1] - 4) - (ZM + 12)
TUBE_B = 200.0
report.append(f'tube A: 20 mm OD, cut to {TUBE_A:.0f} mm.  tube B: 20 mm OD, cut to {TUBE_B:.0f} mm (trim after setting depth)')
open(os.path.join(OUT, 'build_report.txt'), 'w').write('\n'.join(report) + '\n')
print(report[-1])

# ---------------- previews ----------------
sc = bpy.context.scene
sc.render.engine = 'BLENDER_WORKBENCH'
sh = sc.display.shading; sh.light = 'STUDIO'; sh.color_type = 'OBJECT'; sh.show_cavity = True
sc.render.resolution_x, sc.render.resolution_y = 1400, 1000
w = bpy.data.worlds.new('w'); w.color = (0.93, 0.95, 0.97); sc.world = w
C = D.COLOURS
for n, ob in parts.items():
    ob.color = (0.12, 0.13, 0.15, 1) if n != 'motor_pod' else (0.2, 0.22, 0.26, 1)

wall = []
for (z0, z1), col in (((Z_HULL, -100), (0.02, 0.45, 0.12)), ((-100, -50), (0.95, 0.95, 0.93)), ((-50, 0), (1.0, 0.3, 0.02))):
    o = M.mk('wall', M.box(-WALL, 0, -90, 90, z0, z1)); o.color = (*col, 1); wall.append(o)
o = M.mk('water', M.box(-200, 200, 80, 82, Z_WATER - 2, Z_WATER + 2)); o.color = (0.2, 0.5, 0.95, 1)


def motor_set(tube_z0, tube_z1, tag):
    objs = []
    t = M.mk('tube' + tag, cyl_z(R_TUBE, XT, 0, tube_z0, tube_z1, 48)); t.color = (0.75, 0.76, 0.78, 1); objs.append(t)
    pod = parts['motor_pod'].copy(); pod.data = parts['motor_pod'].data; bpy.context.collection.objects.link(pod); objs.append(pod)
    for n, geo, c in (('can', M.cyl_x(D.CAN_R, PLATE_AFT + 2, PLATE_AFT + D.MOTOR_LEN, 64), 'gold'),
                      ('base', M.cyl_x(12.5, PLATE_AFT, PLATE_AFT + 2, 64), 'grey'),
                      ('collet', M.cyl_x(4.5, PLATE_AFT + D.MOTOR_LEN, PLATE_AFT + D.MOTOR_LEN + D.COLLET_LEN, 32), 'chrome')):
        o = M.mk(n + tag, geo); o.location = (0, 0, ZM); o.color = (*C[c], 1); objs.append(o)
    pf = os.path.join(HERE, 'direct_prop', 'direct_prop_M5_RH.stl')
    if os.path.exists(pf):
        bpy.ops.wm.stl_import(filepath=pf); p = bpy.context.selected_objects[0]
        p.location = (PLATE_AFT + D.MOTOR_LEN + D.COLLET_LEN, 0, ZM); p.color = (*C['orange'], 1); objs.append(p)
    return objs


set_a = motor_set(ZM + 12, A_SOCK[1] - 4, 'A')
set_b = motor_set(ZM + 12, ZM + 12 + TUBE_B, 'B')
parts['motor_pod'].hide_render = True
pad = parts['A_clamp_pad']; pad.location = (-55, 0, -28)
pad.rotation_euler = (0, math.pi, 0); pad.location = (-45, 0, -28)

cam = bpy.data.objects.new('cam', bpy.data.cameras.new('cam')); bpy.context.collection.objects.link(cam)
sc.camera = cam


def shot(fname, loc, target, lens=40):
    cam.data.lens = lens; cam.location = Vector(loc)
    cam.rotation_euler = (Vector(target) - Vector(loc)).to_track_quat('-Z', 'Y').to_euler()
    sc.render.filepath = os.path.join(OUT, fname); bpy.ops.render.render(write_still=True)


A_objs = [parts['A_clamp_bracket'], pad, parts['A_leg_top']] + set_a
B_objs = [parts['B_sleeve'], parts['B_backplate'], parts['B_depth_collar']] + set_b


def show(objs):
    for ob in bpy.context.scene.objects:
        if ob.type == 'MESH' and ob.name.split('.')[0] not in ('wall', 'water'):
            ob.hide_render = ob not in objs


show(A_objs)
shot('A_kickup_clamp_side.png', (40, -520, -90), (10, 0, -100), 40)
shot('A_kickup_clamp_3d.png', (330, -330, 40), (0, 0, -100), 40)
# kicked up after hitting something: swing the leg 70 deg aft about the pivot
piv = bpy.data.objects.new('piv', None); bpy.context.collection.objects.link(piv)
piv.location = (PIV[0], 0, PIV[1])
bpy.context.view_layer.update()
for o in [parts['A_leg_top']] + set_a:
    mw = o.matrix_world.copy(); o.parent = piv; o.matrix_world = mw
piv.rotation_euler = (0, -math.radians(70), 0)
shot('A_kickup_clamp_kicked.png', (60, -520, -60), (60, 0, -80), 40)

show(B_objs)
shot('B_slide_sleeve_side.png', (40, -520, -90), (10, 0, -100), 40)
shot('B_slide_sleeve_3d.png', (330, -330, 60), (0, 0, -90), 40)
print('done ->', OUT)
