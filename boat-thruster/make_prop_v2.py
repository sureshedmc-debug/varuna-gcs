"""
VARUNA prop v2: more push per amp from the same 2212 2200 KV motor and 30 A ESC.

Why: in water the old 15-blade flat-plate prop (P/D 1.0) holds the 2200 KV motor to
~2,500 RPM, so nearly all of the current turns into heat. This prop is easier to turn
(lower pitch) and has real hydrofoil blades (curved, rounded nose, thin trailing edge),
so the motor spins faster and turns more of the same current into thrust.

  62 mm (fits the jet cowling: 1.5 mm tip gap), 5 blades, pitch 43 mm (P/D 0.70),
  wide Kaplan-style tips for a ducted prop, 3 % camber, NACA thickness, blade area ratio ~0.7.
  Blades stay inside x = 0..10.8 mm so they clear the nozzle's vanes (x = 12.5).

  M5  : 6 mm clamping hub on the M5 prop adapter + a sleeve round the nut (the nut gets
        the full thread); same position on the motor as direct_prop_M5.
  3mm : bare 3.17 mm shaft, press fit + epoxy.

Same rotation as the old prop: it must push water AWAY from the motor (curved blades work
badly backwards - if it pulls, swap two motor wires). RH for one side, LH for the other.

    blender -b --factory-startup --python make_prop_v2.py -- <out folder>
"""
import bpy, os, sys, math
import numpy as np
from mathutils import Vector
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import meshlib as M
import navy_design as D

argv = sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else []
HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.abspath(argv[0]) if argv else os.path.join(HERE, 'prop_v2')
os.makedirs(OUT, exist_ok=True)
bpy.ops.wm.read_factory_settings(use_empty=True)

R_TIP = 31.0              # 62 mm: the jet cowling's 32.5 mm bore leaves a 1.5 mm gap
R_HUB = 10.0
R_ROOT = 9.4              # blade roots start just inside the hub
N_BLADES = 5
PITCH = 43.4              # P/D 0.70
CAMBER = 0.03             # max camber / chord
X_MAX = 10.8              # blades must stay below this (nozzle vanes start at 12.5)
X_MIN = 0.3               # and above the build plate / adapter face


def chord(q):             # root 12 mm -> wide 26 mm tip (Kaplan shape for a ducted prop)
    return 12.0 + 14.0 * q ** 0.8


def thick(q):             # max thickness: strong root, thin tip
    return 2.6 - 1.4 * q


def naca_half(t, c, tmax):
    tau = tmax / c
    y = 5 * tau * c * (0.2969 * np.sqrt(t) - 0.1260 * t - 0.3516 * t ** 2 + 0.2843 * t ** 3 - 0.1036 * t ** 4)
    return np.maximum(y, 0.32)            # ~0.65 mm trailing edge: printable


def blade_sections():
    """Camber lines of one blade (u = along the circle, x = along the shaft), xc chosen later."""
    m = 24
    t = 0.5 * (1 - np.cos(np.linspace(0, np.pi, m + 1)))      # 0 = leading edge .. 1 = trailing edge
    secs = []
    for r in np.linspace(R_ROOT, R_TIP, 20):
        q = (r - R_ROOT) / (R_TIP - R_ROOT)
        c, tm = chord(q), thick(q)
        beta = math.atan(PITCH / (2 * math.pi * r))
        s = (t - 0.5) * c
        yc = 4 * CAMBER * c * t * (1 - t)
        # chord along (cos b, sin b) as the old prop (same spin); camber bulges to the suction
        # side (sin b, -cos b): the side facing upstream, toward the motor
        cu = s * math.cos(beta) + yc * math.sin(beta)
        cx = s * math.sin(beta) - yc * math.cos(beta)
        lu, lx = M.section(cu, cx, naca_half(t, c, tm))
        secs.append((r, lu, lx, c, beta))
    return secs, m


SECS, MM = blade_sections()
lo = min(lx.min() for _, _, lx, _, _ in SECS)
hi = max(lx.max() for _, _, lx, _, _ in SECS)
assert hi - lo <= X_MAX - X_MIN, f"blades {hi - lo:.1f} mm deep, only {X_MAX - X_MIN:.1f} mm of room"
XC = X_MIN - lo                       # shift: lowest blade point at X_MIN


def blades():
    out = []
    for b in range(N_BLADES):
        th0 = 2 * math.pi * b / N_BLADES
        out.append(M.loft([(r, th0, lu, lx + XC) for (r, lu, lx, _, _) in SECS], MM))
    return M.merge(*out)


# name: (hub loop) - (x, radius) pairs revolved round the shaft
B_TOP = hi + XC                       # top of the blades
SLEEVE = max(10.5, B_TOP)
VARIANTS = {
    # solid clamping hub 0..6 on the M5 adapter, sleeve 6..SLEEVE (inside r 7) round nut + socket
    'prop_v2_M5': [(0, 2.6), (6.0, 2.6), (6.0, 7.0), (SLEEVE, 7.0), (SLEEVE, R_HUB), (0, R_HUB)],
    'prop_v2_3mm': [(0, 1.55), (SLEEVE, 1.55), (SLEEVE, R_HUB), (0, R_HUB)],
}

objs, report = {}, []
report.append(f"62 mm, {N_BLADES} blades, pitch {PITCH} mm (P/D {PITCH / (2 * R_TIP):.2f}), camber {CAMBER:.0%}, "
              f"blades x {X_MIN:.1f}..{B_TOP:.1f} mm (nozzle vanes at 12.5)")
area = sum(c for (_, _, _, c, _) in SECS) / len(SECS) * (R_TIP - R_ROOT) * N_BLADES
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
    ob.hide_render = n != 'prop_v2_M5_RH'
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
