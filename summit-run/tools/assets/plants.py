import bpy,sys,os,math
from mathutils import Vector
R='work/ph/';names=sys.argv[sys.argv.index('--')+1].split(',')
for n in names:
    bpy.ops.wm.read_factory_settings(use_empty=True);s=bpy.context.scene
    bpy.ops.import_scene.gltf(filepath=f'{R}mod/{n}/{n}.gltf')
    ms=[o for o in s.objects if o.type=='MESH'];bpy.context.view_layer.update()
    x=0;info=[]
    for o in sorted(ms,key=lambda o:o.name):
        P=[o.matrix_world@Vector(c) for c in o.bound_box];lo=Vector([min(p[i] for p in P) for i in range(3)]);hi=Vector([max(p[i] for p in P) for i in range(3)]);d=hi-lo
        info.append((o.name,len(o.data.polygons),[round(v,2) for v in d]));o.location+=Vector((x-lo.x,-(lo.y+hi.y)/2,-lo.z));x+=d.x*1.05
    print(n,len(ms),info[:8]);H=max(i[2][2] for i in info);W=max(x,H*2.6)
    w=bpy.data.worlds.new('w');s.world=w;w.use_nodes=True;w.node_tree.nodes['Background'].inputs[0].default_value=(1,1,1,1)
    c=bpy.data.cameras.new('c');c.type='ORTHO';c.ortho_scale=W*1.04;o=bpy.data.objects.new('c',c);s.collection.objects.link(o);o.location=(x/2,-20,H/2+4);o.rotation_euler=(math.radians(78.7),0,0);s.camera=o
    s.render.engine='CYCLES';s.cycles.samples=12;s.cycles.use_denoising=True;s.render.threads_mode='FIXED';s.render.threads=2;s.cycles.max_bounces=3;s.cycles.transparent_max_bounces=12;s.render.film_transparent=True;s.view_settings.view_transform='Standard';s.render.resolution_x=640;s.render.resolution_y=246;s.render.filepath=R+'pv_'+n+'.png';bpy.ops.render.render(write_still=True)
