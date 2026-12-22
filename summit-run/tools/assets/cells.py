# Compose dense undergrowth cells from CC0 scanned plants (Poly Haven) and render albedo x AO with alpha
import bpy,sys,os,math,random
from mathutils import Vector,Matrix
R='work/ph/';want=[int(c) for c in sys.argv[sys.argv.index('--')+1].split(',')]
# cell: width m, height m, [(model, name filter, scale, count, x spread, y spread)]
C={0:(2.6,2.6,[('shrub_04','',9.5,3,.06,.12),('shrub_04','',8,5,.24,.3),('shrub_04','',5.5,6,.34,.3)]),
   1:(1.5,1.5,[('fern_02','_b',1.5,3,.16,.2),('fern_02','_c',1.35,3,.24,.25),('fern_02','_a',1.2,3,.32,.2)]),
   2:(1.7,1.7,[('nettle_plant','tall',7.5,9,.26,.3),('nettle_plant','medium',8,12,.36,.35),('shrub_sorrel_01','_d',9,5,.36,.3)]),
   3:(1.3,1.3,[('grass_medium_02','_e',2.9,6,.12,.15),('grass_medium_02','_d',2.9,9,.24,.2),('grass_medium_02','_c',2.6,10,.34,.2)]),
   4:(.9,.9,[('grass_medium_02','_d',1.7,9,.32,.25),('grass_medium_02','_b',2.0,9,.36,.25),('dandelion_01','_c',2.6,4,.28,.2),('celandine_01','_c',2.0,4,.32,.2),('celandine_01','_e',1.8,4,.34,.2)]),
   5:(1.4,1.4,[('periwinkle_plant','_03',2.6,4,.26,.3),('periwinkle_plant','_05',3,6,.34,.3),('shrub_03','',2.5,6,.32,.3),('grass_medium_02','_d',2.2,5,.32,.2)]),
   6:(1.0,1.0,[('weed_plant_02','_a',2.4,5,.26,.3),('weed_plant_02','_b',2.4,6,.32,.3),('shrub_sorrel_01','_d',7,9,.36,.3),('shrub_sorrel_01','_a',7,8,.36,.3)]),
   7:(2.2,2.2,[('shrub_02','_c',.8,3,.10,.2),('shrub_02','_a',.8,4,.22,.3),('shrub_04','',6.5,4,.30,.3),('nettle_plant','tall',6.5,6,.36,.3)])}
for ci in want:
    W,H,L=C[ci];random.seed(100+ci);bpy.ops.wm.read_factory_settings(use_empty=True);s=bpy.context.scene;src={}
    for m in {l[0] for l in L}:
        old=set(s.objects);bpy.ops.import_scene.gltf(filepath=f'{R}mod/{m}/{m}.gltf');src[m]=[o for o in s.objects if o not in old and o.type=='MESH' and 'LOD1' not in o.name and 'LOD2' not in o.name]
    bpy.context.view_layer.update();base={}
    for m,os_ in src.items():
        if m=='shrub_04': # one mesh holding several plants: split by loose x gaps
            o=os_[0];bpy.context.view_layer.objects.active=o;o.select_set(True)
            xs=sorted(v.co.x for v in o.data.vertices);cut=[xs[0]-1];g=(.02 if m=='shrub_01' else .006)
            for a,b in zip(xs,xs[1:]):
                if b-a>g: cut.append((a+b)/2)
            cut.append(xs[-1]+1);import bmesh;out=[]
            for a,b in zip(cut,cut[1:]):
                bm=bmesh.new();bm.from_mesh(o.data);bmesh.ops.delete(bm,geom=[v for v in bm.verts if not a<=v.co.x<b],context='VERTS')
                if len(bm.verts)<200: bm.free();continue
                me=o.data.copy();bm.to_mesh(me);bm.free();n=bpy.data.objects.new(m+'_%d'%len(out),me);n.matrix_world=o.matrix_world.copy();out.append(n)
            os_=out;print(m,'parts',len(out))
        for o in os_:
            P=[o.matrix_world@v.co for v in o.data.vertices];zmin=min(p.z for p in P);lowp=[p for p in P if p.z<zmin+.12*(max(q.z for q in P)-zmin)+1e-4];cx=sum(p.x for p in lowp)/len(lowp);cy=sum(p.y for p in lowp)/len(lowp)
            base.setdefault(m,[]).append((o.name,o.data,Matrix.Translation((-cx,-cy,-zmin))@o.matrix_world))
    for o in list(s.objects): bpy.data.objects.remove(o)
    for m,f,sc,n,sx,sy in L:
        opt=[b for b in base[m] if f in b[0]]
        for k in range(n):
            nm,me,M=opt[k%len(opt)] if n>1 else random.choice(opt);o=bpy.data.objects.new('i',me);s.collection.objects.link(o)
            u=(k+.5)/n*2-1 if n>1 else random.uniform(-1,1);x=u*sx*W+random.uniform(-.04,.04)*W;lean=x/W*.35
            o.matrix_world=Matrix.Translation((x,random.uniform(-sy,sy)*W,random.uniform(-.05,.0)*H))@Matrix.Rotation(lean+random.uniform(-.1,.1),4,'Y')@Matrix.Rotation(random.uniform(0,6.28),4,'Z')@Matrix.Scale(sc*random.uniform(.8,1.12),4)@M
    bpy.context.view_layer.update();B=[o.matrix_world@Vector(c) for o in s.objects for c in o.bound_box];zz=max(p.z for p in B);xx=max(abs(p.x) for p in B);W=H=max(xx*2*.96,zz*1.0)
    w=bpy.data.worlds.new('w');s.world=w;w.use_nodes=True;w.node_tree.nodes['Background'].inputs[0].default_value=(1,1,1,1);w.node_tree.nodes['Background'].inputs[1].default_value=1.15
    c=bpy.data.cameras.new('c');c.type='ORTHO';c.ortho_scale=W;c.clip_end=100;o=bpy.data.objects.new('c',c);s.collection.objects.link(o);t=math.radians(14);o.location=(0,-20*math.cos(t),H*.485+20*math.sin(t));o.rotation_euler=(math.pi/2-t,0,0);s.camera=o
    s.render.engine='CYCLES';s.cycles.samples=14;s.cycles.use_denoising=True;s.render.threads_mode='FIXED';s.render.threads=1;s.cycles.max_bounces=2;s.cycles.transparent_max_bounces=10;s.render.film_transparent=True;s.view_settings.view_transform='Standard';s.render.resolution_x=s.render.resolution_y=560;s.render.filepath=R+f'cells/{ci}.png';bpy.ops.render.render(write_still=True)
