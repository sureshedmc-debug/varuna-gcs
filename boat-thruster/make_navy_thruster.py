"""
Build the printable parts of the VARUNA navy thruster (STL) and preview pictures.
    blender -b --factory-startup --python make_navy_thruster.py -- <out folder>
Change sizes in navy_design.py.
"""
import bpy, os, sys
from mathutils import Vector
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import meshlib as M
import navy_design as D

argv = sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else []
OUT = os.path.abspath(argv[0]) if argv else os.path.dirname(os.path.abspath(__file__))
os.makedirs(OUT, exist_ok=True)
bpy.ops.wm.read_factory_settings(use_empty=True)

objs, report = {}, []
for name, (label, build, col) in D.PRINTED.items():
    print('building', name); objs[name] = build()
objs['navy_rotor_LH'] = M.mirror_y(objs['navy_rotor'], 'navy_rotor_LH')
for name, ob in objs.items():
    bad, vol, lo, hi = M.check(ob)
    line = (f'{name}: {len(ob.data.polygons)} triangles, non-manifold edges {bad}, {vol:.1f} cm3 '
            f'(~{vol*1.27:.0f} g PETG solid), {hi[0]-lo[0]:.1f} x {hi[1]-lo[1]:.1f} x {hi[2]-lo[2]:.1f} mm')
    print(line); report.append(line)
    fname = 'navy_rotor_RH' if name == 'navy_rotor' else name
    M.export_stl(ob, os.path.join(OUT, fname + '.stl'))
open(os.path.join(OUT, 'build_report.txt'), 'w').write('\n'.join(report) + '\n')

# ---------------- previews ----------------
sc = bpy.context.scene
sc.render.engine = 'BLENDER_WORKBENCH'
sh = sc.display.shading; sh.light = 'STUDIO'; sh.color_type = 'OBJECT'; sh.show_cavity = True
sc.render.resolution_x, sc.render.resolution_y = 1600, 1000
w = bpy.data.worlds.new('w'); w.color = (0.93, 0.95, 0.97); sc.world = w
objs['navy_rotor_LH'].hide_render = True

col = {n: D.COLOURS[c] for n, (_, _, c) in D.PRINTED.items()}
for n, ob in objs.items():
    if n in col:
        ob.color = (*col[n], 1)
hw = {}
for n, (label, geo, c) in D.hardware().items():
    ob = M.mk(n, geo); ob.color = (*D.COLOURS[c], 1); hw[n] = ob
everything = {**{n: objs[n] for n in D.PRINTED}, **hw}

cam = bpy.data.objects.new('cam', bpy.data.cameras.new('cam')); bpy.context.collection.objects.link(cam)
sc.camera = cam


def shot(fname, loc, target, lens=50):
    cam.data.lens = lens; cam.location = Vector(loc)
    cam.rotation_euler = (Vector(target) - Vector(loc)).to_track_quat('-Z', 'Y').to_euler()
    sc.render.filepath = os.path.join(OUT, fname); bpy.ops.render.render(write_still=True)


shot('navy_preview_assembled.png', (-60, -260, 120), (75, 0, 10), 50)

# cutaway: cut the duct, nozzle and spider in half to show the rotor and bearings
cuts = []
for n in ('navy_duct_spine', 'navy_nozzle', 'navy_spider'):
    src = objs[n]; c = src.copy(); c.data = src.data.copy(); bpy.context.collection.objects.link(c)
    M.boolean(c, M.mk('half', M.box(-20, 200, -90, 0, -90, 90)), 'DIFFERENCE')
    src.hide_render = True; cuts.append(c)
shot('navy_preview_cutaway.png', (70, -230, 40), (75, 0, 8), 50)
for c in cuts:
    c.hide_render = True
for n in ('navy_duct_spine', 'navy_nozzle', 'navy_spider'):
    objs[n].hide_render = False

for n, ob in everything.items():
    ob.location = Vector(D.EXPLODE.get(n, (0, 0, 0)))
shot('navy_preview_exploded.png', (90, -560, 170), (90, 0, 0), 50)

for n, ob in everything.items():
    ob.hide_render = n != 'navy_rotor'
    ob.location = (0, 0, 0)
shot('navy_preview_rotor.png', (180, -70, 60), (94, 0, 0), 65)
print('done ->', OUT)
