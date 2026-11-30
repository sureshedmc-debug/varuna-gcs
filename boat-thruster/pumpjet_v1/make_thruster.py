"""
VARUNA boat thruster: a 3D-printable pump-jet (ducted rotor + straightening stator)
for a 2212 outrunner (the gold A2212 class, 28 mm can, 3.17 mm shaft with the
usual collet prop adapter and M5 thread).

Run with Blender (it does the solid booleans and the STL export):
    blender -b --factory-startup --python make_thruster.py -- <out folder> [--no-render]

All sizes are millimetres. Measure your motor and change the MOTOR block if it differs.
Water flows from the inlet (x = 0, motor end) to the exit (x = 100); thrust pushes
the thruster towards the inlet. Design by VARUNA AI (Aditya Gautam & Samar Garg).
"""
import bpy, bmesh, math, os, sys
import numpy as np
from mathutils import Vector, Matrix

argv = sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else []
OUT = os.path.abspath(argv[0]) if argv and not argv[0].startswith('--') else os.path.dirname(os.path.abspath(__file__))
RENDER = '--no-render' not in argv
os.makedirs(OUT, exist_ok=True)

# ---------------- MOTOR (measure yours) ----------------
CAN_R = 14.0          # can radius (28 mm can)
MOTOR_LEN = 30.0      # motor base (mount face) to the front of the can
SCREW_R = (8.0, 9.5)  # base holes: 16 mm pair and 19 mm pair (M3)
COLLET_D = 10.5       # recess for the collet adapter body (its widest part + 0.3)
COLLET_LEN = 9.0      # how far the collet body sticks out before the M5 thread
SHAFT_BORE = 5.3      # M5 thread clearance
NUT_AF = 8.1          # M5 nylock across flats (+0.1)
NUT_DEPTH = 5.3

# ---------------- LAYOUT ----------------
X_PLATE_F, X_PLATE_R = 22.0, 26.0          # motor plate (motor bolts to its rear face)
X_CAN = X_PLATE_R + MOTOR_LEN              # front of the can (56)
X_HUB0, X_HUB1 = X_CAN + 1.0, 76.0         # rotor hub
X_STAT0, X_EXIT = 77.0, 100.0              # stator insert / duct exit
R_THROAT = 22.75                           # duct radius around the rotor
TIP_GAP = 0.75                             # rotor tip clearance (print tolerance)
R_TIP = R_THROAT - TIP_GAP                 # rotor radius 22.0 -> 44 mm rotor
R_STEP = 24.2                              # duct bore where the stator insert sits
SLEEVE_IN, SLEEVE_OUT = 22.85, 24.05

# ---------------- ROTOR ----------------
Z_BLADES = 5
PITCH = 44.0              # P/D = 1.0
SKEW_TIP = math.radians(25)
CAMBER = 0.03
CHORD_ROOT, CHORD_TIP = 13.0, 17.0      # wide Kaplan-style tips for a ducted rotor
THK_ROOT, THK_TIP, THK_TE = 2.6, 1.3, 0.4
X_BLADE = 66.5

# ---------------- STATOR ----------------
Z_VANES = 7               # 5 rotor / 7 stator: no two blades line up at once (quieter)
VANE_THK = 1.8
VANE_CHORD = 13.4

SEG = 180


# ======================= mesh helpers =======================
def revolve_loop(pts, n=SEG):
    pts = np.asarray(pts, float); m = len(pts)
    V = np.zeros((n * m, 3))
    for k, a in enumerate(np.linspace(0, 2 * np.pi, n, endpoint=False)):
        V[k*m:(k+1)*m, 0] = pts[:, 0]
        V[k*m:(k+1)*m, 1] = pts[:, 1] * np.cos(a)
        V[k*m:(k+1)*m, 2] = pts[:, 1] * np.sin(a)
    F = [(k*m+i, k*m+(i+1) % m, ((k+1) % n)*m+(i+1) % m, ((k+1) % n)*m+i)
         for k in range(n) for i in range(m)]
    return V, F


def revolve_axis(pts, n=SEG):
    """pts[0] and pts[-1] are on the axis (r = 0)."""
    a0, a1 = pts[0], pts[-1]
    mid = np.asarray(pts[1:-1], float); m = len(mid)
    V = np.zeros((n * m + 2, 3))
    for k, a in enumerate(np.linspace(0, 2 * np.pi, n, endpoint=False)):
        V[k*m:(k+1)*m, 0] = mid[:, 0]
        V[k*m:(k+1)*m, 1] = mid[:, 1] * np.cos(a)
        V[k*m:(k+1)*m, 2] = mid[:, 1] * np.sin(a)
    A, B = n * m, n * m + 1
    V[A] = (a0[0], 0, 0); V[B] = (a1[0], 0, 0)
    F = []
    for k in range(n):
        k2 = (k + 1) % n
        F += [(k*m+i, k*m+i+1, k2*m+i+1, k2*m+i) for i in range(m - 1)]
        F.append((A, k2*m, k*m))
        F.append((B, k*m+m-1, k2*m+m-1))
    return V, F


def prism(poly, axis, lo, hi):
    poly = np.asarray(poly, float); k = len(poly)
    def p3(a, p):
        return (a, p[0], p[1]) if axis == 'x' else (p[0], a, p[1]) if axis == 'y' else (p[0], p[1], a)
    V = np.array([p3(lo, p) for p in poly] + [p3(hi, p) for p in poly])
    F = [tuple(range(k))[::-1], tuple(range(k, 2 * k))]
    F += [(i, (i+1) % k, k+(i+1) % k, k+i) for i in range(k)]
    return V, F


def circle(r, cx=0.0, cy=0.0, n=48):
    a = np.linspace(0, 2 * np.pi, n, endpoint=False)
    return np.stack([cx + r * np.cos(a), cy + r * np.sin(a)], 1)


def naca_half(t, thk, te):
    yt = 5 * thk * (0.2969*np.sqrt(t) - 0.1260*t - 0.3516*t**2 + 0.2843*t**3 - 0.1015*t**4)
    return yt + 0.5 * te * t


def section(cl_u, cl_x, half):
    du, dx = np.gradient(cl_u), np.gradient(cl_x)
    L = np.hypot(du, dx); nu, nx = -dx / L, du / L
    m = len(cl_u) - 1
    lu = np.concatenate([cl_u + half*nu, (cl_u - half*nu)[m:0:-1]])
    lx = np.concatenate([cl_x + half*nx, (cl_x - half*nx)[m:0:-1]])
    return lu, lx


def loft(secs, m):
    """secs: [(r, theta0, loop_u, loop_x)], loops of 2m+1 points (u = arc length on the cylinder)."""
    N = 2 * m + 1
    V = np.concatenate([np.stack([lx, r*np.cos(th0 + lu/r), r*np.sin(th0 + lu/r)], 1)
                        for (r, th0, lu, lx) in secs])
    K = len(secs); F = []
    for k in range(K - 1):
        F += [(k*N+j, k*N+(j+1) % N, (k+1)*N+(j+1) % N, (k+1)*N+j) for j in range(N)]
    def cap(k, rev):
        o = k * N
        fs = [(o, o+1, o+2*m)] + [(o+i, o+i+1, o+2*m-i, o+2*m+1-i) for i in range(1, m)]
        return [f[::-1] for f in fs] if rev else fs
    return V, F + cap(0, False) + cap(K - 1, True)


def merge(*parts):
    Vs, Fs, off = [], [], 0
    for V, F in parts:
        Vs.append(V); Fs += [tuple(i + off for i in f) for f in F]; off += len(V)
    return np.concatenate(Vs), Fs


def mk(name, VF):
    V, F = VF
    me = bpy.data.meshes.new(name)
    me.from_pydata([tuple(map(float, v)) for v in V], [], [tuple(f) for f in F])
    me.validate(); me.update()
    bm = bmesh.new(); bm.from_mesh(me)
    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-5)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bmesh.ops.triangulate(bm, faces=bm.faces)
    bm.to_mesh(me); bm.free()
    ob = bpy.data.objects.new(name, me)
    bpy.context.collection.objects.link(ob)
    return ob


def boolean(a, b, op):
    for solver in ('MANIFOLD', 'EXACT'):
        mod = a.modifiers.new('b', 'BOOLEAN'); mod.operation = op; mod.object = b
        try:
            mod.solver = solver
        except TypeError:
            a.modifiers.remove(mod); continue
        dg = bpy.context.evaluated_depsgraph_get()
        me = bpy.data.meshes.new_from_object(a.evaluated_get(dg))
        a.modifiers.remove(mod)
        if len(me.polygons) > 0:
            old = a.data; a.data = me; bpy.data.meshes.remove(old); break
        bpy.data.meshes.remove(me)
        print(f'  {op} with {solver} gave nothing, trying the next solver')
    bpy.data.objects.remove(b, do_unlink=True)


def check(ob):
    bm = bmesh.new(); bm.from_mesh(ob.data)
    bad = sum(1 for e in bm.edges if not e.is_manifold)
    vol = bm.calc_volume(signed=False)
    bb = np.array([v.co[:] for v in bm.verts]); bm.free()
    return bad, vol / 1000.0, bb.min(0), bb.max(0)


def mirror_y(src, name):
    me = src.data.copy(); me.transform(Matrix.Scale(-1, 4, (0, 1, 0)))
    bm = bmesh.new(); bm.from_mesh(me); bmesh.ops.reverse_faces(bm, faces=bm.faces)
    bm.to_mesh(me); bm.free()
    ob = bpy.data.objects.new(name, me); bpy.context.collection.objects.link(ob)
    return ob


def ease(a, b, x0, x1, x):
    s = np.clip((x - x0) / (x1 - x0), 0, 1)
    return a + (b - a) * (1 - np.cos(np.pi * s)) / 2


# ======================= parts =======================
def duct_inner(x):
    if x < 20: return ease(26.2, 23.3, 0, 20, x)
    if x < 52: return ease(23.3, R_THROAT, 20, 52, x)
    return R_THROAT


def duct_outer(x):
    if x < 18: return 28.0 + 2.5 * math.sin(math.pi / 2 * x / 18)
    if x < 40: return 30.5
    return ease(30.5, 26.0, 40, X_EXIT, x)


def build_duct():
    xs = np.linspace(0, X_STAT0, 78)
    loop = [(x, duct_inner(x)) for x in xs] + [(X_STAT0, R_STEP), (X_EXIT, R_STEP)]
    loop += [(x, duct_outer(x)) for x in np.linspace(X_EXIT, 0, 101)]
    duct = mk('duct', revolve_loop(loop))

    # nose cone (jet-engine spinner) + motor plate, one solid; cone stays under 45 deg to print
    nose = [(0, 0), (0, 1.5)]
    for x in np.linspace(0.5, X_PLATE_F, 30):
        s = x / X_PLATE_F
        nose.append((x, 1.5 + 13.5 * (0.7 * s + 0.3 * (1 - (1 - s) ** 2))))
    nose += [(X_PLATE_R, 15.0), (X_PLATE_R, 0)]
    boolean(duct, mk('nose', revolve_axis(nose)), 'UNION')

    # three swept struts (leading edge at 45 deg so they print without support);
    # the top one is thick and carries the motor wires up into the pylon
    m = 24
    t = 0.5 * (1 - np.cos(np.linspace(0, np.pi, m + 1)))
    struts = []
    for ang, wire in ((90, True), (210, False), (330, False)):
        secs = []
        for r in np.linspace(11.0, 26.0, 16):
            xle = 5 + (24.5 - r) * 1.04
            xte = 34.0 if wire else X_PLATE_R
            cl_x = xle + t * (xte - xle); cl_u = np.zeros_like(t)
            half = 4.5 * np.sqrt(np.minimum(t / 0.15, 1.0)) if wire else naca_half(t, 3.6, 0.6)
            lu, lx = section(cl_u, cl_x, half)
            secs.append((r, math.radians(ang), lu, lx))
        struts.append(loft(secs, m))
    boolean(duct, mk('struts', merge(*struts)), 'UNION')

    # mounting pylon on top, 45 deg chamfer underneath
    pyl = [(10, 25.5), (60, 25.5), (60, 44.5), (24.5, 44.5), (10, 30)]
    boolean(duct, mk('pylon', prism(pyl, 'y', -9, 9)), 'UNION')

    cuts = [
        prism(circle(15.2, 0, 0, 96), 'x', X_PLATE_R, X_HUB0 + 2),     # room for the spinning can
        prism(circle(4.5, 0, 0, 40), 'x', X_PLATE_R - 2.5, X_PLATE_R + 0.1),  # shaft clip / bearing boss
        prism(circle(2.7, 29.5, 0, 40), 'z', 15.0, 46),               # wire channel (3 x 18 AWG)
        prism(circle(2.8, 40, 0, 40), 'z', 35.0, 46),                 # M4 heat-set insert
        prism(circle(2.8, 54, 0, 40), 'z', 35.0, 46),                 # M4 heat-set insert
        prism([(-20, -80), (0, -80), (0, 80), (-20, 80)], 'y', -80, 80),  # flat print face at x = 0
    ]
    for i, a in enumerate((45, 135, 225, 315)):
        r = SCREW_R[i % 2]; cy, cz = r * math.cos(math.radians(a)), r * math.sin(math.radians(a))
        cuts.append(prism(circle(1.65, cy, cz, 32), 'x', 14, X_PLATE_R + 0.1))   # M3 clearance
        cuts.append(prism(circle(3.2, cy, cz, 32), 'x', -1, X_PLATE_F))          # head counterbore
    for c in cuts:
        boolean(duct, mk('cut', c), 'DIFFERENCE')
    return duct


def build_rotor():
    hub = [(X_HUB0, 13.8), (X_HUB1, 11.0), (X_HUB1, SHAFT_BORE / 2), (X_HUB0 + COLLET_LEN, SHAFT_BORE / 2),
           (X_HUB0 + COLLET_LEN, COLLET_D / 2), (X_HUB0, COLLET_D / 2)]
    rotor = mk('rotor', revolve_loop(hub, 144))
    hexa = circle(NUT_AF / math.sqrt(3), 0, 0, 6)
    boolean(rotor, mk('nut', prism(hexa, 'x', X_HUB1 - NUT_DEPTH, X_HUB1 + 0.5)), 'DIFFERENCE')

    m = 28
    t = 0.5 * (1 - np.cos(np.linspace(0, np.pi, m + 1)))
    blades = []
    rh = 12.5
    for b in range(Z_BLADES):
        secs = []
        for r in np.linspace(11.0, R_TIP, 26):
            q = max(0.0, (r - 11.0) / (R_TIP - 11.0))
            c = CHORD_ROOT + (CHORD_TIP - CHORD_ROOT) * q
            thk = THK_ROOT + (THK_TIP - THK_ROOT) * q
            beta = math.atan(PITCH / (2 * math.pi * r))
            s = (t - 0.5) * c
            yc = 4 * CAMBER * c * t * (1 - t)
            cl_u = s * math.cos(beta) + yc * math.sin(beta)
            cl_x = X_BLADE + s * math.sin(beta) - yc * math.cos(beta)
            lu, lx = section(cl_u, cl_x, naca_half(t, thk, THK_TE))
            skew = SKEW_TIP * max(0.0, (r - rh) / (R_TIP - rh)) ** 2
            secs.append((r, 2 * math.pi * b / Z_BLADES + skew, lu, lx))
        blades.append(loft(secs, m))
    boolean(rotor, mk('blades', merge(*blades)), 'UNION')
    return rotor


def build_stator():
    stator = mk('stator', revolve_loop([(X_STAT0, SLEEVE_IN), (X_EXIT, SLEEVE_IN),
                                        (X_EXIT, SLEEVE_OUT), (X_STAT0, SLEEVE_OUT)]))
    cone = [(X_STAT0, 0), (X_STAT0, 11.0), (81.0, 11.0)]
    cone += [(x, 11.0 - 9.8 * (x - 81) / 23) for x in np.linspace(82, 104, 12)]
    cone.append((104.5, 0))
    boolean(stator, mk('cone', revolve_axis(cone, 144)), 'UNION')

    m = 24
    t = 0.5 * (1 - np.cos(np.linspace(0, np.pi, m + 1)))
    vanes = []
    for v in range(Z_VANES):
        secs = []
        for r in np.linspace(6.5, 23.6, 14):
            a_in = math.radians(30 - 10 * (r - 6.5) / 17.1)     # rotor swirl, more at the hub
            a = a_in * (1 - t)
            dt = np.diff(t, prepend=0.0)
            cl_u = -np.cumsum(np.sin(a) * dt) * VANE_CHORD
            cl_x = X_STAT0 - 0.4 + np.cumsum(np.cos(a) * dt) * VANE_CHORD
            lu, lx = section(cl_u, cl_x, naca_half(t, VANE_THK, 0.5))
            secs.append((r, 2 * math.pi * v / Z_VANES, lu, lx))
        vanes.append(loft(secs, m))
    boolean(stator, mk('vanes', merge(*vanes)), 'UNION')
    boolean(stator, mk('trim', prism([(-80, -80), (80, -80), (80, 80), (-80, 80)], 'x', X_STAT0 - 20, X_STAT0)), 'DIFFERENCE')
    return stator


# ======================= build + export =======================
bpy.ops.wm.read_factory_settings(use_empty=True)
parts = {}
print('building duct ...');   parts['thruster_duct'] = build_duct()
print('building rotor ...');  parts['thruster_rotor_RH'] = build_rotor()
print('building stator ...'); parts['thruster_stator_RH'] = build_stator()
parts['thruster_rotor_LH'] = mirror_y(parts['thruster_rotor_RH'], 'thruster_rotor_LH')
parts['thruster_stator_LH'] = mirror_y(parts['thruster_stator_RH'], 'thruster_stator_LH')

report = []
for name, ob in parts.items():
    bad, vol, lo, hi = check(ob)
    line = (f'{name}: {len(ob.data.polygons)} triangles, non-manifold edges {bad}, '
            f'volume {vol:.1f} cm3 (~{vol*1.27:.0f} g PETG solid), '
            f'size {hi[0]-lo[0]:.1f} x {hi[1]-lo[1]:.1f} x {hi[2]-lo[2]:.1f} mm')
    print(line); report.append(line)
    bpy.ops.object.select_all(action='DESELECT')
    ob.select_set(True); bpy.context.view_layer.objects.active = ob
    bpy.ops.wm.stl_export(filepath=os.path.join(OUT, name + '.stl'), export_selected_objects=True,
                          global_scale=1.0, ascii_format=False, apply_modifiers=True)
with open(os.path.join(OUT, 'build_report.txt'), 'w') as f:
    f.write('\n'.join(report) + '\n')

# ======================= preview renders =======================
if RENDER:
    sc = bpy.context.scene
    sc.render.engine = 'BLENDER_WORKBENCH'
    sh = sc.display.shading
    sh.light = 'STUDIO'; sh.color_type = 'OBJECT'; sh.show_cavity = True
    try:
        sh.show_shadows = True
    except Exception:
        pass
    sc.render.resolution_x, sc.render.resolution_y = 1600, 1000
    w = bpy.data.worlds.new('w'); w.color = (0.92, 0.94, 0.97); sc.world = w

    def colour(ob, c): ob.color = (*c, 1.0)
    NAVY, ORANGE, STEEL, GOLD = (0.13, 0.19, 0.30), (0.95, 0.42, 0.08), (0.72, 0.76, 0.80), (0.86, 0.66, 0.16)

    motor = mk('motor', merge(
        prism(circle(13.5, 0, 0, 64), 'x', X_PLATE_R, X_PLATE_R + 3),
        prism(circle(CAN_R, 0, 0, 64), 'x', X_PLATE_R + 3, X_CAN),
        prism(circle(4.6, 0, 0, 32), 'x', X_CAN, X_HUB0 + COLLET_LEN),
        prism(circle(2.4, 0, 0, 24), 'x', X_HUB0 + COLLET_LEN, X_HUB1 + 0.8)))
    colour(motor, GOLD)
    for ob in parts.values():
        ob.hide_render = True

    cut = parts['thruster_duct'].copy(); cut.data = parts['thruster_duct'].data.copy()
    bpy.context.collection.objects.link(cut)
    boolean(cut, mk('half', prism([(-10, -90), (120, -90), (120, 0), (-10, 0)], 'z', -90, 90)), 'DIFFERENCE')
    rot = parts['thruster_rotor_RH'].copy(); bpy.context.collection.objects.link(rot)
    sta = parts['thruster_stator_RH'].copy(); sta.data = parts['thruster_stator_RH'].data.copy()
    bpy.context.collection.objects.link(sta)
    boolean(sta, mk('half', prism([(-10, -90), (120, -90), (120, 0), (-10, 0)], 'z', -90, 90)), 'DIFFERENCE')
    for ob, c in ((cut, NAVY), (rot, ORANGE), (sta, STEEL)):
        colour(ob, c); ob.hide_render = False

    cam = bpy.data.objects.new('cam', bpy.data.cameras.new('cam')); bpy.context.collection.objects.link(cam)
    sc.camera = cam

    def shot(fname, loc, target, lens=50):
        cam.data.lens = lens
        cam.location = Vector(loc)
        cam.rotation_euler = (Vector(target) - Vector(loc)).to_track_quat('-Z', 'Y').to_euler()
        sc.render.filepath = os.path.join(OUT, fname)
        bpy.ops.render.render(write_still=True)

    shot('preview_cutaway.png', (40, -200, 70), (52, 0, 4))
    # whole thruster from the front (inlet) and from the back (exit)
    cut.hide_render = True
    sta.hide_render = True
    sta2 = parts['thruster_stator_RH'].copy(); bpy.context.collection.objects.link(sta2)
    colour(sta2, STEEL); sta2.hide_render = False; sta = sta2
    full = parts['thruster_duct'].copy(); bpy.context.collection.objects.link(full); colour(full, NAVY)
    full.hide_render = False
    shot('preview_front.png', (-150, -150, 95), (50, 0, 6), 55)
    shot('preview_rear.png', (230, -140, 80), (55, 0, 4), 55)
    # exploded
    rot.location.x += 45; sta.location.x += 95
    full.hide_render = True; cut.hide_render = False
    shot('preview_exploded.png', (60, -300, 120), (95, 0, 0), 50)
    # rotor alone
    for ob in (cut, sta, motor):
        ob.hide_render = True
    rot.location.x -= 45
    shot('preview_rotor.png', (X_BLADE + 95, -55, 45), (X_BLADE, 0, 0), 70)
print('done ->', OUT)
