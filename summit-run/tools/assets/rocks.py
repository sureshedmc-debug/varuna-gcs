import bpy,sys,json,math
from mathutils import Vector
R='work/ph/';out=[]
for m,keep in(('rock_moss_set_01',('rock01','rock02','rock04','rock06')),('rock_moss_set_02',('rock08','rock11','rock12','rock13'))):
    bpy.ops.wm.read_factory_settings(use_empty=True);bpy.ops.import_scene.gltf(filepath=f'{R}mod/{m}/{m}.gltf')
    for o in [o for o in bpy.context.scene.objects if o.type=='MESH' and any(k in o.name for k in keep)]:
        row=[]
        for target in(700,160):
            q=o.copy();q.data=o.data.copy();bpy.context.scene.collection.objects.link(q);n=sum(len(p.vertices)-2 for p in q.data.polygons);d=q.modifiers.new('d','DECIMATE');d.ratio=target/n;dg=bpy.context.evaluated_depsgraph_get();me=q.evaluated_get(dg).to_mesh();me.calc_loop_triangles();uv=me.uv_layers.active.data
            M=o.matrix_world;P=[M@v.co for v in me.vertices];lo=[min(p[i] for p in P) for i in range(3)];hi=[max(p[i] for p in P) for i in range(3)];cx=(lo[0]+hi[0])/2;cy=(lo[1]+hi[1])/2;S=max(hi[0]-lo[0],hi[1]-lo[1])
            idx={};V=[];I=[];src=o.data;NM=M.to_3x3().inverted().transposed()
            for t in me.loop_triangles:
                for l in t.loops:
                    vi=me.loops[l].vertex_index;u=uv[l].uv;k=(vi,round(u.x,4),round(u.y,4))
                    if k not in idx:
                        p=P[vi];nn=(NM@me.vertices[vi].normal).normalized();idx[k]=len(V);V.append([round((p.x-cx)/S,4),round((p.z-lo[2])/S,4),round(-(p.y-cy)/S,4),round(nn.x,3),round(nn.z,3),round(-nn.y,3),round(u.x,4),round(u.y,4)])
                    I.append(idx[k])
            row.append({'v':V,'i':I})
        out.append({'n':o.name,'set':0 if m.endswith('01') else 1,'lod':row});print(o.name,[len(r['i'])//3 for r in row],[len(r['v']) for r in row])
    for i in bpy.data.images: print(m,i.name,i.size[:])
json.dump(out,open(R+'nat/rocks.json','w'))
