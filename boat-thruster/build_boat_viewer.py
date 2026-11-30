"""
Build the VARUNA boat + two jet thrusters (simple_jet_mount) as a 3D model (GLB) and a single-file
explode / install viewer (boat_thruster_viewer.html).
    blender -b --factory-startup --python build_boat_viewer.py
The boat is the real VARUNA foam tub boat (sizes in mm, x = bow, y = left, z = up); the thruster
parts are the real printable parts from simple_jet_mount/ and direct_prop/.
"""
import bpy, os, sys, math, json, base64, re
import numpy as np
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import meshlib as M
import navy_design as D

ROOT = os.path.dirname(HERE)
THREE = os.path.join(ROOT, 'node_modules', 'three')
OUT_GLB = os.path.join(HERE, 'viewer', 'boat_thruster.glb')
OUT_HTML = os.path.join(HERE, 'boat_thruster_viewer.html')
os.makedirs(os.path.dirname(OUT_GLB), exist_ok=True)
bpy.ops.wm.read_factory_settings(use_empty=True)

COL = dict(D.COLOURS, hull=(0.93, 0.94, 0.96), deck=(0.2, 0.42, 0.75), green=(0.02, 0.45, 0.12),
           brush=(0.15, 0.55, 0.9), battery=(0.15, 0.3, 0.85), esc=(0.55, 0.2, 0.75),
           pix=(0.12, 0.12, 0.14), pi=(0.1, 0.6, 0.25), lid=(0.75, 0.82, 0.9), red=(0.85, 0.15, 0.12), saffron=(1.0, 0.3, 0.02),
           led=(1.0, 0.85, 0.45), netgreen=(0.2, 0.8, 0.3), scoopwhite=(0.9, 0.92, 0.95), yellow=(1.0, 0.82, 0.1))
MATS = {}


def mat(key):
    if key not in MATS:
        m = bpy.data.materials.new(key); m.use_nodes = True
        b = m.node_tree.nodes.get('Principled BSDF')
        b.inputs['Base Color'].default_value = (*COL[key], 1)
        b.inputs['Metallic'].default_value = 0.8 if key in ('steel', 'chrome', 'gold') else 0.0
        b.inputs['Roughness'].default_value = 0.35 if key in ('steel', 'chrome', 'gold') else 0.6
        MATS[key] = m
    return MATS[key]


def smooth(ob, ang=35):
    me = ob.data
    for p in me.polygons:
        p.use_smooth = True
    try:
        me.set_sharp_from_angle(angle=math.radians(ang))
    except Exception:
        pass


def part(name, geo_or_ob, colour, label, step, explode, group='boat', xray=False,
         loc=(0, 0, 0), rot_z=0.0, mount=(0, 0, 0)):
    ob = geo_or_ob if isinstance(geo_or_ob, bpy.types.Object) else M.mk(name, geo_or_ob)
    ob.name = name
    ob.data.materials.clear(); ob.data.materials.append(mat(colour))
    smooth(ob)
    ob.location = loc; ob.rotation_euler = (0, 0, rot_z)
    ob['label'] = label; ob['step'] = step; ob['group'] = group; ob['xray'] = int(xray)
    ob['ex'], ob['ey'], ob['ez'] = map(float, explode)
    ob['mx'], ob['my'], ob['mz'] = map(float, mount)
    return ob


# ------------------------------------------------------------------ boat
# Real VARUNA boat: foam tub 600 x 400 x 150 mm painted orange / white / green with an LED
# strip, divider, green net bin in the front well, electronics at the stern, phone (GPS +
# camera) on a bow frame, hinged mesh scoop ramp at the bow on two yellow gear motors.
L, W, R_OUT, WALL, FLOOR_Z = 600.0, 400.0, 85.0, 40.0, -30.0


def rrect(w, h, r, n=10):
    pts = []
    for (sx, sy, a0) in ((1, 1, 0), (-1, 1, 90), (-1, -1, 180), (1, -1, 270)):
        ccx, ccy = sx * (w / 2 - r), sy * (h / 2 - r)
        for t in np.linspace(math.radians(a0), math.radians(a0 + 90), n):
            pts.append((ccx + r * math.cos(t), ccy + r * math.sin(t)))
    return np.array(pts)


def ring(poly, z):
    return np.array([(x, y, z) for x, y in poly])


def outer(inset=0.0):
    return rrect(L - 2 * inset, W - 2 * inset, R_OUT - inset)


INNER = rrect(L - 2 * WALL, W - 2 * WALL, R_OUT - WALL)


def band(rings, z_cut0, z_cut1):
    ob = M.mk('band', M.ring_loft(rings))
    return M.cut_all(ob, [M.prism(INNER, 'z', z_cut0, z_cut1)])


def cyl_z(r, cx, cy, z0, z1, n=40):
    return M.prism(M.circle(r, cx, cy, n), 'z', z0, z1)


def net_box(x0, x1, y0, y1, z0, z1, step=22, t=1.6):
    rods = []
    for y in np.arange(y0, y1 + 0.1, step):
        rods += [M.box(x0, x1, y - t / 2, y + t / 2, z0, z0 + t),
                 M.box(x0, x0 + t, y - t / 2, y + t / 2, z0, z1), M.box(x1 - t, x1, y - t / 2, y + t / 2, z0, z1)]
    for x in np.arange(x0, x1 + 0.1, step):
        rods += [M.box(x - t / 2, x + t / 2, y0, y1, z0, z0 + t),
                 M.box(x - t / 2, x + t / 2, y0, y0 + t, z0, z1), M.box(x - t / 2, x + t / 2, y1 - t, y1, z0, z1)]
    for z in np.arange(z0, z1 + 0.1, step):
        rods += [M.box(x0, x1, y0, y0 + t, z, z + t), M.box(x0, x1, y1 - t, y1, z, z + t),
                 M.box(x0, x0 + t, y0, y1, z, z + t), M.box(x1 - t, x1, y0, y1, z, z + t)]
    rods += [M.box(x0 - 3, x1 + 3, y0 - 3, y0 + 3, z1 - 4, z1), M.box(x0 - 3, x1 + 3, y1 - 3, y1 + 3, z1 - 4, z1),
             M.box(x0 - 3, x0 + 3, y0, y1, z1 - 4, z1), M.box(x1 - 3, x1 + 3, y0, y1, z1 - 4, z1)]
    return M.merge(*rods)


HINGE = (308.0, 70.0); SCOOP_ANG = math.radians(35)


def scoop_tf(VF):
    """Ramp built lying along +x from the hinge, then tilted down into the water."""
    V, F = VF; V = np.asarray(V, float).copy(); u, w = V[:, 0].copy(), V[:, 2].copy()
    c, s = math.cos(SCOOP_ANG), math.sin(SCOOP_ANG)
    V[:, 0] = HINGE[0] + u * c + w * s; V[:, 2] = HINGE[1] - u * s + w * c
    return V, F


def scoop_ramp():
    ps = [M.box(0, 240, 126, 134, -4, 4), M.box(0, 240, -134, -126, -4, 4), M.box(232, 240, -134, 134, -4, 4),
          M.box(0, 8, -134, 134, -4, 4)]
    ps += [M.box(0, 236, y - 0.8, y + 0.8, -1, 1) for y in np.arange(-126, 127, 18)]
    ps += [M.box(u - 0.8, u + 0.8, -128, 128, -1, 1) for u in np.arange(8, 236, 18)]
    return scoop_tf(M.merge(*ps))


S1, S2, S3, S4, S5, S6 = 1, 2, 3, 4, 5, 6
o = outer
part('hull_green', band([ring(o(18), -60), ring(o(0), -42), ring(o(0), -10)], FLOOR_Z, -9), 'green',
     'Foam hull - green band (bottom)', S1, (0, 0, 0), xray=True)
part('hull_white', band([ring(o(0), -10), ring(o(0), 40)], FLOOR_Z - 1, 41), 'hull',
     'Foam hull - white band', S1, (0, 0, 0), xray=True)
part('hull_orange', band([ring(o(0), 40), ring(o(0), 82), ring(o(8), 90)], 39, 91), 'saffron',
     'Foam hull - orange band (top rim)', S1, (0, 0, 0), xray=True)
led = M.mk('led', M.ring_loft([ring(rrect(L + 3, W + 3, R_OUT + 1.5), 36), ring(rrect(L + 3, W + 3, R_OUT + 1.5), 41)]))
part('led_strip', M.cut_all(led, [M.prism(outer(-0.2), 'z', 30, 50)]), 'led', 'LED strip (all round)', S1, (0, 0, 0))
part('floor', M.prism(INNER, 'z', FLOOR_Z, FLOOR_Z + 1.5), 'hull', 'Foam hull - floor', S1, (0, 0, 0))
part('divider', M.box(-82, -58, -160, 160, FLOOR_Z, 85), 'hull', 'Foam divider (dry stern / wet bin)', S1, (0, 0, 160))

part('net_bin', net_box(-45, 245, -145, 145, -26, 80), 'netgreen', 'Net bin for plastic', S2, (0, 0, 230), xray=True)

part('hinge_rod', M.prism(M.circle(4, HINGE[0], HINGE[1], 24), 'y', -150, 150), 'steel', 'Scoop hinge rod', S3, (60, 0, 60))
part('scoop_ramp', scoop_ramp(), 'scoopwhite', 'Mesh scoop ramp', S3, (170, 0, 60))
for s, yy in (('left', 150), ('right', -150)):
    part(f'scoop_motor_{s}', M.merge(M.box(292, 322, yy - 12, yy + 12, 55, 85),
                                     M.prism(M.circle(5, HINGE[0], HINGE[1], 20), 'y', yy - 18, yy + 18)),
         'yellow', f'Scoop gear motor ({s})', S3, (60, 70 if yy > 0 else -70, 60))

part('e_plate', M.box(-262, -86, -150, 150, FLOOR_Z, FLOOR_Z + 4), 'hull', 'Electronics tray', S4, (0, 0, 150))
part('battery', M.box(-245, -140, -35, 35, FLOOR_Z + 4, FLOOR_Z + 40), 'battery', 'Custom LiPo battery', S4, (0, 0, 260))
part('esc_left', M.box(-130, -95, 60, 95, FLOOR_Z + 4, FLOOR_Z + 16), 'esc', 'ESC (left thruster)', S4, (0, 0, 300))
part('esc_right', M.box(-130, -95, -95, -60, FLOOR_Z + 4, FLOOR_Z + 16), 'esc', 'ESC (right thruster)', S4, (0, 0, 300))
part('pixhawk', M.box(-245, -195, 55, 135, FLOOR_Z + 4, FLOOR_Z + 20), 'pix', 'Pixhawk flight controller', S5, (0, 0, 340))
part('raspberry_pi', M.merge(M.box(-245, -180, -135, -78, FLOOR_Z + 4, FLOOR_Z + 6),
                             M.box(-232, -200, -125, -88, FLOOR_Z + 6, FLOOR_Z + 20)), 'pi', 'Raspberry Pi', S5, (0, 0, 380))

part('phone_frame', M.merge(cyl_z(4, 280, 70, 90, 232, 20), cyl_z(4, 280, -70, 90, 232, 20),
                            M.box(274, 286, -78, 78, 226, 234)), 'scoopwhite', 'Phone frame on the bow', S6, (0, 0, 180))
part('phone', M.merge(M.box(287, 296, -80, 80, 150, 224), M.prism(M.circle(6, 45, 210, 24), 'x', 296, 299)),
     'pix', 'Phone: GPS + camera (Boat Link)', S6, (60, 0, 260))

# ------------------------------------------------------------------ jet thrusters (simple_jet_mount)
# One printed jet holder per side on a PVC pipe, hung from a steel door hinge on the stern wall.
# Built in the mount's own coordinates (x = aft, wall outer face x = 0, wall top z = 0) and turned
# 180 deg about z onto the stern: world = (-300 - x, yc - y, 90 + z).
from mathutils import Matrix
JM = os.path.join(HERE, 'simple_jet_mount')
ZM, XT, X_BASE = -200.0, 20.0, 38.0
X_CANEND = X_BASE + D.MOTOR_LEN; X_HUB = X_CANEND + D.COLLET_LEN
PIN = (2.0, -20.0); OD = 20.0; XP = PIN[0] + 2.0 + OD / 2; DX = XP - XT; SOCK_BOT = ZM + 12.0
LOC_Z = 90.0; STERN_X = -L / 2
MOUNT = (-200, 0, -40)                       # where each thruster waits until step 11
FOLD_PIVOT = (STERN_X - PIN[0], LOC_Z + PIN[1])


def shift(VF, dx=0.0, dz=0.0):
    V, F = VF; V = np.asarray(V, float).copy(); V[:, 0] += dx; V[:, 2] += dz
    return V, F


def stl(path, dx=0.0, dz=0.0):
    bpy.ops.wm.stl_import(filepath=path); ob = bpy.context.selected_objects[0]
    ob.data.transform(Matrix.Translation((dx, 0, dz)))
    return ob


def moved(VF, dy, dz):
    V, F = VF; V = np.asarray(V, float).copy(); V[:, 1] += dy; V[:, 2] += dz
    return V, F


def wex(ex, ey, ez):                         # explode given in mount axes -> world
    return (-ex, -ey, ez)


for side, yc in (('L', 100.0), ('R', -100.0)):
    sname = 'left' if side == 'L' else 'right'
    hand = 'LH' if side == 'L' else 'RH'

    def put(n, geo, c, lab, step, ex, mount=MOUNT, fold=True, xray=False):
        ob = part(f'{n}_{side}', geo, c, f'{lab} - {sname} thruster', step, wex(*ex), group=f'thruster_{side}',
                  xray=xray, loc=(STERN_X, yc, LOC_Z), rot_z=math.pi, mount=mount)
        ob['fold'] = int(fold); ob['px'], ob['py'], ob['pz'] = FOLD_PIVOT[0], yc, FOLD_PIVOT[1]
        return ob

    put('jet_holder', stl(os.path.join(JM, 'jet_holder_pipe20.stl'), DX), 'grey',
        'Jet holder (1 print: nose, motor cover, intake bars, cowling)', 7, (0, 0, 0), xray=True)
    put('motor', shift(M.merge(M.cyl_x(13.85, X_BASE + 2, X_CANEND, 48), M.cyl_x(12.5, X_BASE, X_BASE + 2, 48)), DX, ZM),
        'gold',
        'A2212 motor (slides in from the back, 4 x M3 from the nose)', 7, (140, 0, 0))
    put('motor_screws', M.merge(*[M.prism(M.circle(1.5, r * math.cos(math.radians(a)), ZM + r * math.sin(math.radians(a)), 12),
                                          'x', X_BASE - 8 + DX, X_BASE + 3 + DX)
                                  for a, r in zip((45, 135, 225, 315), (D.SCREW_R[0], D.SCREW_R[1]) * 2)]),
        'steel', '4 x M3x8 motor screws', 7, (-90, 0, 0))
    put('collet', shift(M.cyl_x(4.5, X_CANEND, X_HUB, 24), DX, ZM), 'chrome', 'M5 prop adapter (collet)', 8, (150, 0, 0))
    put('prop', stl(os.path.join(HERE, 'direct_prop', f'direct_prop_M5_{hand}.stl'), DX + X_HUB, ZM), 'orange',
        f'Direct prop M5 {hand} ({"left" if hand == "LH" else "right"})', 8, (190, 0, 0))
    put('prop_nut', shift(M.prism(D.hexagon(8.0), 'x', X_HUB + 7.2, X_HUB + 11), DX, ZM), 'steel',
        'M5 nut + washer', 8, (220, 0, 0))
    put('jet_nozzle', stl(os.path.join(JM, 'jet_nozzle_simple.stl'), DX), 'black',
        'Jet nozzle (vanes, tail cone, chevron exit)', 9, (250, 0, 0), xray=True)
    put('pipe', M.prism(M.circle(OD / 2, XP, 0, 40), 'z', SOCK_BOT, PIN[1]), 'scoopwhite',
        'PVC pipe 20 mm x 168 mm', 10, (0, 0, 160))
    put('pipe_pin', M.merge(M.prism(M.circle(1.5, XP, ZM + 32, 12), 'y', -18, 18),
                            M.box(XP - 3, XP + 3, 18, 21, ZM + 29, ZM + 35)),
        'steel', 'M3x30 bolt through holder + pipe', 10, (0, 90, 0))
    # hinge: leaf A + knuckle stay on the wall, leaf B swings with the pipe
    put('hinge_fixed', M.merge(M.box(0, 2, -37.5, 37.5, PIN[1] - 30, PIN[1]),
                               M.prism(M.circle(3.0, PIN[0], PIN[1], 20), 'y', -37.5, 37.5)), 'steel',
        '75 mm steel door hinge (fixed leaf)', 11, (120, 0, 0), mount=(0, 0, 0), fold=False)
    wall_bolt = M.merge(M.cyl_x(2.5, -46, 2, 12), M.cyl_x(6.0, -44, -40, 16))
    put('wall_bolts', M.merge(*[moved(wall_bolt, y, PIN[1] - 15) for y in (-22.0, 22.0)]),
        'steel', '2 x M5x50 bolts through the stern wall', 11, (160, 0, 0), mount=(0, 0, 0), fold=False)
    put('hinge_leaf', M.box(2, 4, -37.5, 37.5, PIN[1] - 30, PIN[1]), 'steel',
        '75 mm steel door hinge (swinging leaf)', 11, (120, 0, 0), mount=(0, 0, 0))
    wing = M.merge(M.cyl_x(2.5, 2, XP + OD / 2 + 4, 12), M.box(XP + OD / 2, XP + OD / 2 + 4, -9, 9, -3, 3))
    put('wing_bolts', M.merge(*[moved(wing, 0, z) for z in (PIN[1] - 8, PIN[1] - 22)]),
        'steel', '2 x M5x35 bolts + wing nuts (pipe to hinge)', 11, (90, 0, 0))

# ------------------------------------------------------------------ export
bpy.ops.export_scene.gltf(filepath=OUT_GLB, export_format='GLB', export_extras=True, export_apply=True,
                          export_yup=True, export_cameras=False, export_lights=False)
tris = sum(len(o.data.polygons) for o in bpy.data.objects if o.type == 'MESH')
print('GLB', OUT_GLB, os.path.getsize(OUT_GLB) // 1024, 'KB', tris, 'triangles', len(bpy.data.objects), 'parts')


def data_url(text):
    return 'data:text/javascript;base64,' + base64.b64encode(text.encode('utf-8')).decode()


three = open(os.path.join(THREE, 'build', 'three.module.min.js'), encoding='utf-8').read()
orbit = open(os.path.join(THREE, 'examples', 'jsm', 'controls', 'OrbitControls.js'), encoding='utf-8').read()
gltf = open(os.path.join(THREE, 'examples', 'jsm', 'loaders', 'GLTFLoader.js'), encoding='utf-8').read()
bgu = open(os.path.join(THREE, 'examples', 'jsm', 'utils', 'BufferGeometryUtils.js'), encoding='utf-8').read()
gltf = re.sub(r"""(['"])\.\./utils/BufferGeometryUtils\.js\1""", "'bgu'", gltf)
assert "'bgu'" in gltf
imports = {'three': data_url(three), 'orbit': data_url(orbit), 'gltf': data_url(gltf), 'bgu': data_url(bgu)}
glb64 = base64.b64encode(open(OUT_GLB, 'rb').read()).decode()
tpl = open(os.path.join(HERE, 'viewer', 'viewer_template.html'), encoding='utf-8').read()
html = tpl.replace('__IMPORTMAP__', json.dumps({'imports': imports})).replace('__GLB__', glb64)
open(OUT_HTML, 'w', encoding='utf-8').write(html)
print('HTML', OUT_HTML, os.path.getsize(OUT_HTML) // 1024, 'KB')
