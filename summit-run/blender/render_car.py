"""Preview renders from car.blend: python render_car.py --out DIR view1,view2 [WxH] [samples]"""
import bpy,sys,math,os
from mathutils import Vector
a=sys.argv;OUT=a[a.index('--out')+1];views=a[a.index('--out')+2].split(',');W,H=map(int,(a[a.index('--out')+3] if len(a)>a.index('--out')+3 else '640x360').split('x'));SP=int(a[-1]) if a[-1].isdigit() else 24
bpy.ops.wm.open_mainfile(filepath=os.path.join(OUT,'car.blend'));s=bpy.context.scene
V={'f34':((-3.6,4.6,1.25),(0,.25,.55),45),'r34':((3.7,-4.7,1.6),(0,-.3,.6),45),'side':((7.5,0,.85),(0,0,.62),42),'front':((0,7,.8),(0,0,.6),50),'rear':((0,-7,.9),(0,0,.65),50),'top':((0.01,0,9),(0,0,0),50),'cab':((-.36,-.42,1.06),(-.33,1.5,.92),18),'fz':((-1.9,3.2,.95),(-.45,1.6,.45),45),'wheel':((2.6,2.0,.6),(.8,1.2,.4),60),'rz':((1.8,-3.7,1.1),(.3,-2,.8),45)}
w=bpy.data.worlds.new('w');s.world=w;w.use_nodes=True;nt=w.node_tree;bg=nt.nodes['Background'];t=nt.nodes.new('ShaderNodeTexGradient');c=nt.nodes.new('ShaderNodeTexCoord');m=nt.nodes.new('ShaderNodeMapping');r=nt.nodes.new('ShaderNodeValToRGB')
m.inputs['Rotation'].default_value=(0,math.pi/2,0);nt.links.new(c.outputs['Generated'],m.inputs[0]);nt.links.new(m.outputs[0],t.inputs[0]);nt.links.new(t.outputs[0],r.inputs[0]);nt.links.new(r.outputs[0],bg.inputs[0]);m.inputs['Location'].default_value=(.5,0,0);e=r.color_ramp.elements;e[0].color=(.05,.055,.06,1);e[0].position=.47;e[1].color=(.55,.62,.72,1);e[1].position=.56;bg.inputs[1].default_value=.9
bpy.ops.mesh.primitive_plane_add(size=60);bpy.ops.object.light_add(type='AREA',location=(3,2,5));l=bpy.context.object;l.data.energy=420;l.data.size=4;l.rotation_euler=(-.35,.5,0)
g=bpy.data.materials.new('g');g.use_nodes=True;g.node_tree.nodes['Principled BSDF'].inputs[0].default_value=(.12,.12,.13,1);s.objects[-2 if s.objects[-1].type=='LIGHT' else -1].data.materials.append(g)
s.render.engine='CYCLES';s.cycles.samples=SP;s.cycles.use_denoising=True;s.cycles.max_bounces=6;s.render.resolution_x=W;s.render.resolution_y=H;s.render.threads_mode='FIXED';s.render.threads=2;s.view_settings.view_transform='AgX'
for v in views:
    p,q,f=V[v];cd=bpy.data.cameras.new(v);cd.lens=f;o=bpy.data.objects.new(v,cd);s.collection.objects.link(o);o.location=p;o.rotation_euler=(Vector(q)-Vector(p)).to_track_quat('-Z','Y').to_euler();cd.clip_start=.02;s.camera=o;s.render.filepath=os.path.join(OUT,v+'.png');bpy.ops.render.render(write_still=True)
