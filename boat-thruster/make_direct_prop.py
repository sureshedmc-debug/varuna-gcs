"""
Direct-mount thruster prop: the same 15-blade, 62 mm rotor as the navy thruster
(the flat many-blade prop from the video), but with a short hub that goes straight
on the 2212 motor - no coupler, no rod, no bearings.

  M5 version  : slides on the motor's own M5 prop adapter (or M5 threaded shaft)
                and is clamped by the motor's own nut, like an air prop.
  3mm version : for a bare 3.17 mm shaft (no adapter) - tight fit, glued.

    blender -b --factory-startup --python make_direct_prop.py -- <out folder>
"""
import bpy, os, sys, math
import numpy as np
from mathutils import Vector
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import meshlib as M
import navy_design as D

argv = sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else []
HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.abspath(argv[0]) if argv else os.path.join(HERE, 'direct_prop')
os.makedirs(OUT, exist_ok=True)
bpy.ops.wm.read_factory_settings(use_empty=True)

R_HUB = 10.0          # 20 mm hub: room for the M5 washer / nut to sit flat
R_ROOT = 9.5

# name: (hub length mm, bore radius mm, blade centre x)
VARIANTS = {
    'direct_prop_M5': (7.0, 2.6, 3.5),    # 5.2 mm hole: slides on M5 thread, motor nut clamps it
    'direct_prop_3mm': (10.0, 1.55, 5.0), # 3.1 mm hole: press on a 3.17 mm shaft + epoxy
}


def blades(xc):
    m = 20
    t = 0.5 * (1 - np.cos(np.linspace(0, np.pi, m + 1)))
    out = []
    for b in range(D.N_BLADES):
        secs = []
        for r in np.linspace(R_ROOT, D.R_TIP, 18):
            q = (r - R_ROOT) / (D.R_TIP - R_ROOT)
            c = 9.0 + 5.0 * q                       # wider at the tip, like the video
            thk = 1.8 - 0.3 * q                     # flat plates
            beta = math.atan(D.PITCH / (2 * math.pi * r))
            s = (t - 0.5) * c
            half = np.maximum(thk / 2 * np.minimum(1, np.minimum(np.sqrt(t / 0.05), np.sqrt((1 - t) / 0.05))), 0.2 * t)
            lu, lx = M.section(s * math.cos(beta), xc + s * math.sin(beta), half)
            secs.append((r, 2 * math.pi * b / D.N_BLADES, lu, lx))
        out.append(M.loft(secs, m))
    return M.merge(*out)


objs, report = {}, []
for name, (hub_len, bore, xc) in VARIANTS.items():
    print('building', name)
    hub = M.revolve_loop([(0, bore), (hub_len, bore), (hub_len, R_HUB), (0, R_HUB)], 96)
    rh = M.union_all(name + '_RH', [hub, blades(xc)])
    lh = M.mirror_y(rh, name + '_LH')
    for ob in (rh, lh):
        bad, vol, lo, hi = M.check(ob)
        line = (f'{ob.name}: {len(ob.data.polygons)} triangles, non-manifold edges {bad}, {vol:.1f} cm3 '
                f'(~{vol*1.27:.0f} g PETG solid), {hi[0]-lo[0]:.1f} x {hi[1]-lo[1]:.1f} x {hi[2]-lo[2]:.1f} mm, '
                f'hole {2*bore:.1f} mm')
        print(line); report.append(line)
        M.export_stl(ob, os.path.join(OUT, ob.name + '.stl'))
        objs[ob.name] = ob
open(os.path.join(OUT, 'build_report.txt'), 'w').write('\n'.join(report) + '\n')

# ---------------- preview: prop on the motor ----------------
sc = bpy.context.scene
sc.render.engine = 'BLENDER_WORKBENCH'
sh = sc.display.shading; sh.light = 'STUDIO'; sh.color_type = 'OBJECT'; sh.show_cavity = True
sc.render.resolution_x, sc.render.resolution_y = 1400, 1000
w = bpy.data.worlds.new('w'); w.color = (0.93, 0.95, 0.97); sc.world = w
for n, ob in objs.items():
    ob.hide_render = n != 'direct_prop_M5_RH'
    ob.color = (*D.COLOURS['orange'], 1)

# simple 2212 motor + prop adapter + nut, for the picture only
X_FACE = -D.COLLET_LEN                     # prop sits on the adapter's flat face at x = 0
can = M.mk('can', M.cyl_x(D.CAN_R, X_FACE - D.MOTOR_LEN, X_FACE - 2, 64)); can.color = (*D.COLOURS['gold'], 1)
base = M.mk('base', M.cyl_x(D.CAN_R - 1, X_FACE - D.MOTOR_LEN - 4, X_FACE - D.MOTOR_LEN, 64)); base.color = (*D.COLOURS['grey'], 1)
collet = M.mk('collet', M.cyl_x(4.5, X_FACE - 2, 0, 32)); collet.color = (*D.COLOURS['chrome'], 1)
thread = M.mk('thread', M.cyl_x(2.5, 0, D.THREAD_LEN, 24)); thread.color = (*D.COLOURS['steel'], 1)
nut = M.mk('nut', M.prism(D.hexagon(8.0), 'x', 7.0, 11.0)); nut.color = (*D.COLOURS['steel'], 1)

cam = bpy.data.objects.new('cam', bpy.data.cameras.new('cam')); bpy.context.collection.objects.link(cam)
sc.camera = cam


def shot(fname, loc, target, lens=55):
    cam.data.lens = lens; cam.location = Vector(loc)
    cam.rotation_euler = (Vector(target) - Vector(loc)).to_track_quat('-Z', 'Y').to_euler()
    sc.render.filepath = os.path.join(OUT, fname); bpy.ops.render.render(write_still=True)


shot('preview_on_motor.png', (110, -150, 70), (-12, 0, 0), 55)
for o in (can, base, collet, thread, nut):
    o.hide_render = True
shot('preview_prop_front.png', (130, -40, 30), (3, 0, 0), 60)
print('done ->', OUT)
