"""
Fold-up, removable transom mount for one A2212 motor + direct-mount prop (like a small outboard).

  transom_bracket : bolts to the OUTSIDE of the boat's back wall, above the water. Two ears
                    with a hinge-pin hole and two lock holes (DOWN = running, UP = folded).
  transom_backplate: goes on the INSIDE of the foam wall so the bolts don't crush the foam.
  motor_leg       : streamlined leg. Top knuckle hangs on the hinge pin between the ears,
                    bottom plate takes the motor (A2212 4 x M3 base holes), prop faces aft.

Hinge pin and lock pin are both M5 bolts with wing nuts: pull the lock pin to fold the leg up,
pull the hinge pin to take the whole leg + motor off for transport.

    blender -b --factory-startup --python make_transom_mount.py -- <out folder>

Local axes: x = aft (away from the boat), y = sideways, z = up. Hinge pin at the origin,
transom outer face at x = -20.
"""
import bpy, os, sys, math
import numpy as np
from mathutils import Vector
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import meshlib as M
import navy_design as D

argv = sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else []
HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.abspath(argv[0]) if argv else os.path.join(HERE, 'transom_mount')
os.makedirs(OUT, exist_ok=True)
bpy.ops.wm.read_factory_settings(use_empty=True)

XF = -20.0            # transom outer face
WALL = 40.0           # foam wall thickness of the real boat
LEG = 160.0           # hinge pin -> motor shaft (motor fully under water, below the hull bottom)
ZM = -LEG             # motor axis height
T_LEG = 14.0          # leg thickness (fits the 15 mm gap between the ears)
EAR_IN, EAR_OUT = 7.5, 12.5
R_M5 = 2.7            # M5 clearance
LOCK_DOWN = (0.0, -18.0)
LOCK_UP = (18.0, 0.0)  # where LOCK_DOWN on the leg ends up after folding 90 deg aft
BOLTS = [(y, z) for y in (-19.0, 19.0) for z in (28.0, -20.0)]   # transom bolts (y, z)
PLATE_X = (10.0, 14.0)  # motor plate; motor base face on x = 14, can points aft


def pin_y(x, z, r, y0=-40, y1=40):
    return M.prism(M.circle(r, x, z, 32), 'y', y0, y1)


# ---------------- bracket ----------------
ear = [(XF, 11.0), (0.0, 11.0), (11.0, 9.5), (21.0, 5.5), (24.5, 0.0), (21.0, -5.5),
       (6.0, -18.0), (3.0, -23.5), (0.0, -24.5), (XF, -24.5)]


def bracket():
    parts = [M.box(XF, XF + 5, -25, 25, -32, 42)]
    for s in (-1, 1):
        y0, y1 = sorted((s * EAR_IN, s * EAR_OUT))
        parts.append(M.prism(ear, 'y', y0, y1))
    ob = M.union_all('transom_bracket', parts)
    cuts = [pin_y(0, 0, R_M5), pin_y(*LOCK_DOWN, R_M5), pin_y(*LOCK_UP, R_M5)]
    cuts += [M.prism(M.circle(R_M5, y, z, 32), 'x', XF - 1, XF + 6) for y, z in BOLTS]
    return M.cut_all(ob, cuts)


def backplate():
    ob = M.mk('transom_backplate', M.box(XF - WALL - 4, XF - WALL, -25, 25, -32, 42))
    return M.cut_all(ob, [M.prism(M.circle(R_M5, y, z, 32), 'x', XF - WALL - 5, XF - WALL + 1) for y, z in BOLTS])


# ---------------- leg ----------------
def foil(x0=-13.0, chord=26.0, half=T_LEG / 2, n=28):
    """Symmetric streamlined section (round nose forward, thin tail aft) in the x-y plane."""
    t = 0.5 * (1 - np.cos(np.linspace(0, np.pi, n)))
    yt = (0.2969 * np.sqrt(t) - 0.126 * t - 0.3516 * t**2 + 0.2843 * t**3 - 0.1036 * t**4)
    yt = np.maximum(yt / yt.max() * half, 1.0)
    top = np.stack([x0 + chord * t, yt], 1)
    bot = np.stack([x0 + chord * t[::-1], -yt[::-1]], 1)[1:-1]
    return np.concatenate([top, bot])


def leg():
    hy = T_LEG / 2
    parts = [M.prism(M.circle(10.0, 0, 0, 64), 'y', -hy, hy),                       # hinge knuckle
             M.prism(foil(), 'z', ZM + 12, -4.0),                                    # streamlined leg
             M.box(-13.0, PLATE_X[1], -hy, hy, ZM + 12, ZM + 26),                    # leg -> plate block
             M.prism(M.circle(16.0, 0, ZM, 64), 'x', *PLATE_X),                       # motor plate
             M.box(PLATE_X[0], PLATE_X[1], -12, 12, ZM, ZM + 26)]                     # plate up to block
    ob = M.union_all('motor_leg', parts)
    cuts = [pin_y(0, 0, R_M5), pin_y(*LOCK_DOWN, R_M5),
            M.prism(M.circle(5.0, 0, ZM, 40), 'x', PLATE_X[0] - 1, PLATE_X[1] + 1)]    # shaft end / circlip
    for i, a in enumerate((45, 135, 225, 315)):                                         # A2212 base, 4 x M3
        r = D.SCREW_R[i % 2]; cy, cz = r * math.cos(math.radians(a)), ZM + r * math.sin(math.radians(a))
        cuts.append(M.prism(M.circle(1.65, cy, cz, 24), 'x', PLATE_X[0] - 1, PLATE_X[1] + 1))
        cuts.append(M.prism(M.circle(2.9, cy, cz, 24), 'x', PLATE_X[0] - 1, PLATE_X[0] + 1.5))
    for z in (-50.0, -95.0):                                                           # zip-tie slots for wires
        cuts.append(M.box(-8.5, -5.0, -hy - 1, hy + 1, z - 3, z + 3))
    return M.cut_all(ob, cuts)


objs = {'transom_bracket': bracket(), 'transom_backplate': backplate(), 'motor_leg': leg()}
report = []
for name, ob in objs.items():
    bad, vol, lo, hi = M.check(ob)
    line = (f'{name}: {len(ob.data.polygons)} triangles, non-manifold edges {bad}, {vol:.1f} cm3 '
            f'(~{vol*1.27:.0f} g PETG solid), {hi[0]-lo[0]:.1f} x {hi[1]-lo[1]:.1f} x {hi[2]-lo[2]:.1f} mm')
    print(line); report.append(line)
    M.export_stl(ob, os.path.join(OUT, name + '.stl'))
open(os.path.join(OUT, 'build_report.txt'), 'w').write('\n'.join(report) + '\n')

# ---------------- previews ----------------
sc = bpy.context.scene
sc.render.engine = 'BLENDER_WORKBENCH'
sh = sc.display.shading; sh.light = 'STUDIO'; sh.color_type = 'OBJECT'; sh.show_cavity = True
sc.render.resolution_x, sc.render.resolution_y = 1400, 1000
w = bpy.data.worlds.new('w'); w.color = (0.93, 0.95, 0.97); sc.world = w
C = D.COLOURS
objs['transom_bracket'].color = (*C['black'], 1)
objs['transom_backplate'].color = (*C['black'], 1)
objs['motor_leg'].color = (0.15, 0.17, 0.2, 1)

# boat back wall (foam: green / white / orange bands) - picture only
wall = []
for (z0, z1), col in (((-110, -60), (0.02, 0.45, 0.12)), ((-60, 0), (0.95, 0.95, 0.93)), ((0, 55), (1.0, 0.3, 0.02))):
    o = M.mk('wall', M.box(XF - WALL, XF, -70, 70, z0, z1)); o.color = (*col, 1); wall.append(o)
water = M.mk('water', M.box(-150, 260, 75, 77, -97, -93)); water.color = (0.2, 0.5, 0.95, 1)   # waterline mark

# motor + prop + pins, built in leg coordinates and parented to the leg so they fold with it
prop = None
pf = os.path.join(HERE, 'direct_prop', 'direct_prop_M5_RH.stl')
if os.path.exists(pf):
    bpy.ops.wm.stl_import(filepath=pf); prop = bpy.context.selected_objects[0]
    prop.location = (PLATE_X[1] + D.MOTOR_LEN + D.COLLET_LEN, 0, ZM); prop.color = (*C['orange'], 1)
mot = []
for n, geo, c in (('can', M.cyl_x(D.CAN_R, PLATE_X[1] + 2, PLATE_X[1] + D.MOTOR_LEN, 64), 'gold'),
                  ('base', M.cyl_x(12.5, PLATE_X[1], PLATE_X[1] + 2, 64), 'grey'),
                  ('collet', M.cyl_x(4.5, PLATE_X[1] + D.MOTOR_LEN, PLATE_X[1] + D.MOTOR_LEN + D.COLLET_LEN, 32), 'chrome'),
                  ('nut', M.prism(D.hexagon(8.0), 'x', PLATE_X[1] + D.MOTOR_LEN + D.COLLET_LEN + 7,
                                  PLATE_X[1] + D.MOTOR_LEN + D.COLLET_LEN + 11), 'steel')):
    o = M.mk(n, geo); o.location = (0, 0, ZM); o.color = (*C[c], 1); mot.append(o)
pins = []
for n, (x, z) in (('hinge_pin', (0, 0)), ('lock_pin', LOCK_DOWN)):
    o = M.mk(n, M.merge(pin_y(x, z, 2.5, -17, 17), M.prism(M.circle(4.5, x, z, 24), 'y', -20, -17),
                         M.prism(np.array([(x - 9, z - 2.5), (x + 9, z - 2.5), (x + 9, z + 2.5), (x - 9, z + 2.5)]), 'y', 13, 17)))
    o.color = (*C['steel'], 1); pins.append(o)
leg_ob = objs['motor_leg']
for o in mot + ([prop] if prop else []):
    o.parent = leg_ob

cam = bpy.data.objects.new('cam', bpy.data.cameras.new('cam')); bpy.context.collection.objects.link(cam)
sc.camera = cam


def shot(fname, loc, target, lens=45):
    cam.data.lens = lens; cam.location = Vector(loc)
    cam.rotation_euler = (Vector(target) - Vector(loc)).to_track_quat('-Z', 'Y').to_euler()
    sc.render.filepath = os.path.join(OUT, fname); bpy.ops.render.render(write_still=True)


shot('preview_running.png', (300, -330, 20), (10, 0, -75), 45)
shot('preview_running_side.png', (60, -420, -70), (20, 0, -75), 45)

leg_ob.rotation_euler = (0, -math.pi / 2, 0)                  # fold aft and up
pins[1].location = (LOCK_UP[0] - LOCK_DOWN[0], 0, LOCK_UP[1] - LOCK_DOWN[1])
shot('preview_folded.png', (330, -330, 60), (70, 0, -30), 45)

leg_ob.rotation_euler = (0, 0, 0)                              # taken off for transport
leg_ob.location = (90, 0, -20); pins[0].location = (30, -60, 20); pins[1].location = (45, -60, 20)
shot('preview_removed.png', (330, -330, 40), (40, 0, -80), 45)
print('done ->', OUT)
