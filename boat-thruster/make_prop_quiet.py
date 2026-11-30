"""
VARUNA quiet prop: as strong as prop_v2 (same push per amp), but smoother and quieter.

  62 mm (fits the jet cowling, 1.5 mm tip gap), 4 blades, 30 deg skew-back (submarine-style
  scimitar blades), pitch 52 mm at 0.7R (P/D 0.84) unloaded to P/D 0.66 at the tip,
  NACA a=0.8 camber + NACA 16 thickness (flat pressure: cavitation starts later).
  Why quieter:
   - 4 blades vs the 6 nozzle vanes and 12 intake bars: an even count never lines up into a
     side-shaking force (the 5-blade prop does, once per blade pass) -> less hum through the hull.
   - skew: each blade slides past a bar/vane gradually instead of all at once.
   - unloaded tips: weaker tip vortex in the 1.5 mm gap, the first place a ducted prop hisses.

    blender -b --factory-startup --python make_prop_quiet.py -- <out folder>
"""
import bpy, os, sys, math
import numpy as np
from mathutils import Vector
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import meshlib as M
import navy_design as D

argv = sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else []
HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.abspath(argv[0]) if argv else os.path.join(HERE, 'prop_quiet')
os.makedirs(OUT, exist_ok=True)
bpy.ops.wm.read_factory_settings(use_empty=True)

R_TIP = 31.0
R_HUB = 10.0
R_ROOT = 9.4
N_BLADES = 4
P07 = 0.84 * 2 * R_TIP        # pitch at 0.7 R
SKEW = math.radians(30)       # tip skew-back
X_MAX = 10.8
X_MIN = 0.3


def pitch(x):                 # x = r / R: a little less at the root, unloaded tip
    if x < 0.7:
        return P07 * (1 - 0.06 * (0.7 - x) / 0.4)
    return P07 * (1 - 0.22 * ((x - 0.7) / 0.3) ** 1.5)


def camber(x):
    return 0.03 if x < 0.8 else 0.03 - 0.01 * (x - 0.8) / 0.2


def chord(q):
    return 11.8 + 19.2 * q


def thick(q):
    return 3.0 - 1.8 * q


def naca16_half(t, tm):
    y = np.where(t <= 0.5, 0.989665 * np.sqrt(t) - 0.23925 * t - 0.041 * t ** 2 - 0.5594 * t ** 3,
                 0.01 + 2.325 * (1 - t) - 3.42 * (1 - t) ** 2 + 1.46 * (1 - t) ** 3) * tm
    return np.maximum(y, 0.32)


def a08(t):
    a = 0.8
    g = -1 / (1 - a) * (a * a * (0.5 * math.log(a) - 0.25) + 0.25)
    h = 1 / (1 - a) * (0.5 * (1 - a) ** 2 * math.log(1 - a) - 0.25 * (1 - a) ** 2) + g
    zl = lambda z: np.where(np.abs(z) > 1e-12, 0.5 * z * z * np.log(np.abs(z) + 1e-300), 0.0)
    xl = np.where(t > 1e-12, t * np.log(np.maximum(t, 1e-300)), 0.0)
    y = (zl(a - t) - zl(1 - t) + 0.25 * (1 - t) ** 2 - 0.25 * (a - t) ** 2) / (1 - a) - xl + g - h * t
    return y / a08_max


_tt = np.linspace(0, 1, 2001); a08_max = 1.0; a08_max = float(a08(_tt).max())


def blade_sections():
    m = 24
    t = 0.5 * (1 - np.cos(np.linspace(0, np.pi, m + 1)))
    secs = []
    for r in np.linspace(R_ROOT, R_TIP, 22):
        q = (r - R_ROOT) / (R_TIP - R_ROOT); x = r / R_TIP
        c, tm = chord(q), thick(q)
        beta = math.atan(pitch(x) / (2 * math.pi * r))
        s = (t - 0.5) * c
        yc = camber(x) * c * a08(t)
        cu = s * math.cos(beta) + yc * math.sin(beta)
        cx = s * math.sin(beta) - yc * math.cos(beta)
        lu, lx = M.section(cu, cx, naca16_half(t, tm))
        secs.append((r, lu, lx, c, beta, SKEW * q ** 1.8))
    return secs, m


SECS, MM = blade_sections()
lo = min(lx.min() for _, _, lx, _, _, _ in SECS)
hi = max(lx.max() for _, _, lx, _, _, _ in SECS)
assert hi - lo <= X_MAX - X_MIN, f"blades {hi - lo:.1f} mm deep, only {X_MAX - X_MIN:.1f} mm of room"
XC = X_MIN - lo                       # shift: lowest blade point at X_MIN


def blades():
    out = []
    for b in range(N_BLADES):
        th0 = 2 * math.pi * b / N_BLADES
        out.append(M.loft([(r, th0 + sk, lu, lx + XC) for (r, lu, lx, _, _, sk) in SECS], MM))
    return M.merge(*out)


# name: (hub loop) - (x, radius) pairs revolved round the shaft
B_TOP = hi + XC                       # top of the blades
SLEEVE = max(10.5, B_TOP)
VARIANTS = {
    # solid clamping hub 0..6 on the M5 adapter, sleeve 6..SLEEVE (inside r 7) round nut + socket
    'prop_quiet_M5': [(0, 2.6), (6.0, 2.6), (6.0, 7.0), (SLEEVE, 7.0), (SLEEVE, R_HUB), (0, R_HUB)],
    'prop_quiet_3mm': [(0, 1.55), (SLEEVE, 1.55), (SLEEVE, R_HUB), (0, R_HUB)],
}

objs, report = {}, []
report.append(f"62 mm, {N_BLADES} blades, pitch {P07:.1f} mm at 0.7R (P/D {P07 / (2 * R_TIP):.2f}) -> {pitch(1):.1f} at tip, skew {math.degrees(SKEW):.0f} deg, "
              f"blades x {X_MIN:.1f}..{B_TOP:.1f} mm (nozzle vanes at 12.5)")
area = sum(c for (_, _, _, c, _, _) in SECS) / len(SECS) * (R_TIP - R_ROOT) * N_BLADES
report.append(f"blade area ratio {area / (math.pi * R_TIP ** 2):.2f}; chord {chord(0):.0f} -> {chord(1):.0f} mm; "
              f"thickness {thick(0):.1f} -> {thick(1):.1f} mm; pitch angle {math.degrees(SECS[0][4]):.0f} -> "
              f"{math.degrees(SECS[-1][4]):.0f} deg")
for name, loop in VARIANTS.items():
    print('building', name)
    hub = M.revolve_loop(loop, 96)
    rh = M.union_all(name + '_RH', [hub, blades()])
    lh = M.mirror_y(rh, name + '_LH')
    for ob in (rh, lh):
        bad, vol, a, b = M.check(ob)
        line = (f'{ob.name}: {len(ob.data.polygons)} triangles, non-manifold edges {bad}, {vol:.1f} cm3 '
                f'(~{vol * 1.27:.0f} g PETG solid), {b[0] - a[0]:.1f} x {b[1] - a[1]:.1f} x {b[2] - a[2]:.1f} mm')
        print(line); report.append(line)
        M.export_stl(ob, os.path.join(OUT, ob.name + '.stl'))
        objs[ob.name] = ob
open(os.path.join(OUT, 'build_report.txt'), 'w').write('\n'.join(report) + '\n')

# ---------------- previews ----------------
sc = bpy.context.scene
sc.render.engine = 'BLENDER_WORKBENCH'
sh = sc.display.shading; sh.light = 'STUDIO'; sh.color_type = 'OBJECT'; sh.show_cavity = True
sc.render.resolution_x, sc.render.resolution_y = 1400, 1000
w = bpy.data.worlds.new('w'); w.color = (0.93, 0.95, 0.97); sc.world = w
for n, ob in objs.items():
    ob.hide_render = n != 'prop_quiet_M5_RH'
    ob.color = (*D.COLOURS['orange'], 1)

X_FACE = -D.COLLET_LEN
can = M.mk('can', M.cyl_x(D.CAN_R, X_FACE - D.MOTOR_LEN, X_FACE - 2, 64)); can.color = (*D.COLOURS['gold'], 1)
base = M.mk('base', M.cyl_x(D.CAN_R - 1, X_FACE - D.MOTOR_LEN - 4, X_FACE - D.MOTOR_LEN, 64)); base.color = (*D.COLOURS['grey'], 1)
collet = M.mk('collet', M.cyl_x(4.5, X_FACE - 2, 0, 32)); collet.color = (*D.COLOURS['chrome'], 1)
thread = M.mk('thread', M.cyl_x(2.5, 0, D.THREAD_LEN, 24)); thread.color = (*D.COLOURS['steel'], 1)
nut = M.mk('nut', M.prism(D.hexagon(8.0), 'x', 6.0, 10.0)); nut.color = (*D.COLOURS['steel'], 1)

cam = bpy.data.objects.new('cam', bpy.data.cameras.new('cam')); bpy.context.collection.objects.link(cam)
sc.camera = cam


def shot(fname, loc, target, lens=55):
    cam.data.lens = lens; cam.location = Vector(loc)
    cam.rotation_euler = (Vector(target) - Vector(loc)).to_track_quat('-Z', 'Y').to_euler()
    sc.render.filepath = os.path.join(OUT, fname); bpy.ops.render.render(write_still=True)


shot('preview_on_motor.png', (110, -150, 70), (-12, 0, 0), 55)
for o in (can, base, collet, thread, nut):
    o.hide_render = True
shot('preview_prop_front.png', (130, -40, 30), (5, 0, 0), 60)
shot('preview_prop_side.png', (0, -170, 0), (5, 0, 0), 60)
print('done ->', OUT)
