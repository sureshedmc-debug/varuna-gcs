"""EMBER PASS - 992 GT3 RS style car, built from scratch in Blender (bpy 5.x, headless).
   python build_car.py --out DIR [--render] [--export]
Blender axes: +X right, +Y forward, +Z up, origin on the ground at mid-wheelbase. Units: metres."""
import bpy, bmesh, sys, math, numpy as np, os, json, struct
from mathutils import Vector, Matrix
from mathutils.bvhtree import BVHTree
ARG=sys.argv; OUT=ARG[ARG.index('--out')+1] if '--out' in ARG else '.'
WB=2.457; YF,YR=WB/2,-WB/2; RF,RR=.350,.367; TF,TR=.800,.785
bpy.ops.wm.read_factory_settings(use_empty=True)
scene=bpy.context.scene; COL=scene.collection

# ---------------------------------------------------------------- materials
MATS={}
def mat(n,c,r=.5,m=0,**k):
    M=bpy.data.materials.new(n); M.use_nodes=True; b=M.node_tree.nodes['Principled BSDF']
    b.inputs['Base Color'].default_value=(*c,1); b.inputs['Roughness'].default_value=r; b.inputs['Metallic'].default_value=m
    if 'coat' in k: b.inputs['Coat Weight'].default_value=k['coat']; b.inputs['Coat Roughness'].default_value=.03
    if 'em' in k: b.inputs['Emission Color'].default_value=(*c,1); b.inputs['Emission Strength'].default_value=k['em']
    if 'tr' in k: b.inputs['Transmission Weight'].default_value=k['tr']; b.inputs['Alpha'].default_value=k.get('a',1)
    MATS[n]=M
for a in [('paint',(.82,.83,.84),.28,0,dict(coat=1)),('carbon',(.02,.02,.022),.35,.1,dict(coat=1)),('black',(.018,.018,.02),.55),('mesh',(.006,.006,.007),.8),('rubber',(.022,.022,.024),.88),
 ('wheel',(.52,.018,.022),.28,.55),('metal',(.62,.62,.64),.28,1),('disc',(.34,.34,.36),.32,.9),('caliper',(.75,.02,.02),.35,0,dict(coat=1)),('glass',(.05,.06,.065),.02,0,dict(tr=.9,a=.45)),('lens',(.9,.92,.95),.02,0,dict(tr=1,a=.2)),
 ('ledw',(1,.97,.9),.3,0,dict(em=2)),('ledr',(.8,.01,.01),.3,0,dict(em=1.6)),('alcantara',(.03,.03,.032),.95),('leather',(.045,.045,.048),.6),('red',(.62,.012,.02),.4),('tach',(.02,.02,.02),.4),('screen',(.01,.012,.015),.15),('mirror',(.8,.82,.85),.02,1),('frit',(.008,.008,.009),.15),('chrome',(.75,.75,.77),.12,1)]:
    mat(*a[:3],*(a[3:4] or [0]),**(a[4] if len(a)>4 else {}))

# ---------------------------------------------------------------- spline surface helpers
def nspline(t,P,q):
    """natural cubic spline through P (n,k) at knots t, evaluated at q"""
    n=len(t);h=np.diff(t);A=np.zeros((n,n));B=np.zeros((n,P.shape[1]));A[0,0]=A[-1,-1]=1
    for i in range(1,n-1):
        A[i,i-1]=h[i-1];A[i,i]=2*(h[i-1]+h[i]);A[i,i+1]=h[i];B[i]=6*((P[i+1]-P[i])/h[i]-(P[i]-P[i-1])/h[i-1])
    M=np.linalg.solve(A,B);i=np.clip(np.searchsorted(t,q)-1,0,n-2);H=h[i][:,None];a=(t[i+1]-q)[:,None];b=(q-t[i])[:,None]
    return (M[i]*a**3+M[i+1]*b**3)/(6*H)+(P[i]/H-M[i]*H/6)*a+(P[i+1]/H-M[i+1]*H/6)*b
def grid_surface(P,nu,nv,vk=None,dens=None):
    """P[station][line]=(x,y,z) on-surface points -> dense C2 grid (nv,nu,3)"""
    P=np.array(P,float);S,L,_=P.shape
    d=np.linalg.norm(np.diff(P,axis=1),axis=2).mean(0);u=np.r_[0,np.cumsum(d)]
    v=np.array(vk,float) if vk is not None else np.r_[0,np.cumsum(np.linalg.norm(np.diff(P,axis=0),axis=2).max(1))]
    qu=np.linspace(0,u[-1],nu);qv=np.linspace(v[0],v[-1],nv) if dens is None else np.interp(np.linspace(0,1,nv),dens[0],np.interp(dens[1],[0,1],[v[0],v[-1]]))
    a=np.stack([nspline(u,P[s],qu) for s in range(S)]);return np.stack([nspline(v,a[:,j],qv) for j in range(nu)],1)
def new_obj(name,verts,faces,m,smooth=True,mats=None,fm=None):
    me=bpy.data.meshes.new(name);me.from_pydata([tuple(map(float,v)) for v in verts],[],[tuple(int(i) for i in f) for f in faces]);me.validate()
    for k in (mats or [m]): me.materials.append(MATS[k])
    if fm is not None: me.polygons.foreach_set('material_index',fm)
    me.polygons.foreach_set('use_smooth',[smooth]*len(me.polygons));me.update()
    o=bpy.data.objects.new(name,me);COL.objects.link(o);return o
def grid_faces(nv,nu,off=0,flip=False):
    f=[]
    for j in range(nv-1):
        for i in range(nu-1):
            a=off+j*nu+i;q=(a,a+1,a+nu+1,a+nu);f.append(q[::-1] if flip else q)
    return f
def bvh(o):
    bm=bmesh.new();bm.from_mesh(o.data);t=BVHTree.FromBMesh(bm);bm.free();return t
def orient(o,ref=None,out=True):
    bm=bmesh.new();bm.from_mesh(o.data);bmesh.ops.recalc_face_normals(bm,faces=bm.faces);bm.to_mesh(o.data);bm.free()
def mirror(o,name=None):
    me=o.data.copy();me.transform(Matrix.Scale(-1,4,(1,0,0)));me.flip_normals();n=bpy.data.objects.new(name or o.name+'_L',me);COL.objects.link(n);return n
def solidify(o,t,off=-1):
    m=o.modifiers.new('s','SOLIDIFY');m.thickness=t;m.offset=off;apply(o)
def bevel(o,w,seg=2):
    m=o.modifiers.new('b','BEVEL');m.width=w;m.segments=seg;m.limit_method='ANGLE';m.angle_limit=.6;apply(o)
def apply(o):
    dg=bpy.context.evaluated_depsgraph_get();me=bpy.data.meshes.new_from_object(o.evaluated_get(dg));o.modifiers.clear();o.data=me
def box(name,c,s,m,bev=.006,rot=None):
    x,y,z=[k/2 for k in s];v=[(a*x,b*y,d*z) for a in(-1,1) for b in(-1,1) for d in(-1,1)]
    o=new_obj(name,v,[(0,1,3,2),(4,6,7,5),(0,4,5,1),(2,3,7,6),(0,2,6,4),(1,5,7,3)],m,True)
    if bev: bevel(o,bev)
    M=Matrix.Translation(c)
    if rot: M=M@Matrix.Rotation(rot[0],4,'X')@Matrix.Rotation(rot[1],4,'Y')@Matrix.Rotation(rot[2],4,'Z')
    o.data.transform(M);return o
def tube(name,pts,r,m,n=10,res=6,rs=None,closed=False):
    P=np.array(pts,float)
    if len(P)>2 and res>1:
        t=np.r_[0,np.cumsum(np.linalg.norm(np.diff(P,axis=0),axis=1))];P=nspline(t,P,np.linspace(0,t[-1],(len(P)-1)*res+1))
    V=[];F=[];up=np.array([0,0,1.]);k=len(P)
    for i in range(k):
        T=P[min(i+1,k-1)]-P[max(i-1,0)];T/=np.linalg.norm(T);a=np.cross(T,up if abs(T[2])<.95 else [0,1,0]);a/=np.linalg.norm(a);b=np.cross(T,a)
        R=r if rs is None else np.interp(i/(k-1),np.linspace(0,1,len(rs)),rs)
        for j in range(n): c=2*math.pi*j/n;V.append(P[i]+R*(math.cos(c)*a+math.sin(c)*b))
    for i in range(k-1):
        for j in range(n): F.append((i*n+j,i*n+(j+1)%n,(i+1)*n+(j+1)%n,(i+1)*n+j))
    F+= [tuple(range(n))[::-1],tuple(range((k-1)*n,k*n))];return new_obj(name,V,F,m)
def lathe(name,prof,m,n=64,axis='x',mats=None,seg=None):
    """profile [(offset along axis, radius)]"""
    V=[];F=[];fm=[]
    for j in range(n):
        c=2*math.pi*j/n
        for (a,r) in prof: V.append((a,r*math.cos(c),r*math.sin(c)))
    k=len(prof)
    for j in range(n):
        for i in range(k-1): F.append((j*k+i,j*k+i+1,((j+1)%n)*k+i+1,((j+1)%n)*k+i));fm.append(seg[i] if seg else 0)
    return new_obj(name,V,F,m,True,mats,fm)
def join(name,obs):
    bpy.ops.object.select_all(action='DESELECT')
    for o in obs:o.select_set(True)
    bpy.context.view_layer.objects.active=obs[0];bpy.ops.object.join();obs[0].name=name;return obs[0]

# ---------------------------------------------------------------- BODY: half, on-surface stations
# Y, centre z, z@.33, valley z@.55, crest(x,z), shoulder(x,z), widest(x,z), low(x,z), sill(x,z)
ST=[
(2.262,.395,.395,.392,(.60,.384),(.72,.360),(.80,.305),(.815,.210),(.78,.145)),
(2.246,.505,.505,.503,(.62,.494),(.752,.462),(.846,.372),(.856,.220),(.815,.130)),
(2.180,.592,.593,.598,(.645,.606),(.786,.574),(.886,.440),(.884,.240),(.842,.122)),
(2.010,.655,.659,.676,(.665,.720),(.815,.676),(.914,.500),(.904,.258),(.862,.118)),
(1.740,.712,.717,.744,(.685,.806),(.842,.752),(.936,.548),(.918,.278),(.875,.118)),
(1.390,.770,.776,.800,(.702,.858),(.857,.796),(.945,.596),(.926,.300),(.881,.118)),
(1.000,.832,.834,.836,(.712,.860),(.853,.793),(.936,.605),(.912,.320),(.872,.118)),
(.620,.905,.900,.880,(.722,.870),(.838,.800),(.908,.622),(.888,.340),(.862,.118)),
(.100,.925,.920,.900,(.732,.880),(.830,.808),(.886,.636),(.870,.340),(.860,.118)),
(-.440,.935,.930,.915,(.744,.896),(.842,.822),(.898,.640),(.878,.340),(.864,.118)),
(-.850,.945,.944,.935,(.760,.914),(.872,.836),(.940,.642),(.906,.340),(.870,.120)),
(-1.250,.960,.957,.945,(.764,.908),(.892,.820),(.952,.625),(.924,.355),(.885,.135)),
(-1.650,.930,.928,.915,(.738,.872),(.874,.780),(.944,.595),(.922,.370),(.885,.165)),
(-2.000,.868,.867,.860,(.700,.832),(.830,.742),(.912,.572),(.902,.385),(.866,.215)),
(-2.200,.822,.821,.815,(.660,.792),(.785,.708),(.872,.560),(.866,.405),(.835,.275)),
(-2.290,.745,.744,.738,(.625,.718),(.745,.652),(.835,.545),(.832,.425),(.800,.325)),
]
def wrap(Y,x):
    f=max(0,min(1,(Y-1.25)/1.0));r=max(0,min(1,(-1.45-Y)/.85));return Y-.345*f*f*(abs(x)/.84)**3.1+.24*r*r*(abs(x)/.84)**2.8
P=[]
for s in ST:
    Y=s[0];ln=[(0,s[1]),(.33,s[2]),(.55,s[3])]+list(s[4:])
    P.append([(x,wrap(Y,x),z) for x,z in ln])
NU,NV=74,250
dens=([0,.10,.90,1],[0,.045,.965,1])
G=grid_surface(P,NU,NV,dens=dens)
# flared arches: push the skin outwards around each wheel, as the wide-body panels do
def flare(p):
    x,y,z=p;d=0
    for yc,R,rz,a in((YF,.395,RF,.012),(YR,.415,RR,.012)):
        r=math.hypot(y-yc,z-rz);d+=a*math.exp(-((r-R)/.055)**2)*(1 if z>.2 else max(0,(z-.1)/.1))
    return d*max(0,min(1,(x-.80)/.08))
G=G.reshape(-1,3)
for i in range(len(G)): G[i,0]=max(0,G[i,0]+flare(G[i]))
FV=[tuple(v) for v in G];FF=grid_faces(NV,NU)
for row,zb,bul in((0,.140,.016),((NV-1)*NU,.325,-.030)): # close the nose and tail between the outline ring and its lower edge
    ring=G[row:row+NU];wi=int(np.argmax(ring[:,0]));o0=len(FV);nt=14
    for j in range(nt):
        t=j/(nt-1)
        for i in range(wi+1):
            x,y,z=ring[i];FV.append((x*(1-.05*t),y+bul*math.sin(math.pi*min(1,t*1.15)*.87)+(-.03*t if bul>0 else .04*t*t),z+(zb-z)*t))
    FF+=grid_faces(nt,wi+1,o0)
full=new_obj('bodyref',FV,FF,'paint');bm=bmesh.new();bm.from_mesh(full.data);bmesh.ops.remove_doubles(bm,verts=bm.verts,dist=2e-4);bm.to_mesh(full.data);bm.free();orient(full);BT=bvh(full)
def side(y,z,far=2.0):
    h=BT.ray_cast(Vector((far,y,z)),Vector((-1,0,0)));return h[0],h[1]
def top(x,y,t=None):
    h=(t or BT).ray_cast(Vector((x,y,3)),Vector((0,0,-1)));return h[0],h[1]
def front(x,z,s=1):
    h=BT.ray_cast(Vector((x,4*s,z)),Vector((0,-s,0)));return h[0],h[1]
def fixn(n,ref): return n if n.dot(Vector(ref))>0 else -n

# signed-distance regions used to cut the skin, each in one projection plane
def circ(yc,zc,R): return lambda a,b: math.hypot(a-yc,b-zc)-R
def poly(pts,rad=0):
    P_=np.array(pts,float)
    def f(a,b):
        d=1e9;ins=False;n=len(P_)
        for i in range(n):
            p,q=P_[i],P_[(i+1)%n];e=q-p;w=np.array([a,b])-p;t=max(0,min(1,w@e/(e@e)));d=min(d,np.hypot(*(w-e*t)))
            if (p[1]>b)!=(q[1]>b) and a<(q[0]-p[0])*(b-p[1])/(q[1]-p[1])+p[0]: ins=not ins
        return (-d if ins else d)-rad
    return f
class Skin:
    def __init__(s,o): s.bm=bmesh.new();s.bm.from_mesh(o.data)
    def cut(s,plane,sd,keep=False,mark=None,limit=None,depth=.03):
        """Split the skin along the region outline, then delete it, split it off (keep) or re-material it (mark)."""
        ax={'side':(1,2),'top':(0,1),'front':(0,2),'rear':(0,2)}[plane];bm=s.bm
        ok=lambda v:(limit is None or limit(v));dist=lambda c:sd(c[ax[0]],c[ax[1]])
        D={v:dist(v.co) for v in bm.verts if ok(v)}
        for v,d in list(D.items()): # vertices almost on the outline slide onto it to avoid slivers
            if abs(d)<.004:
                q=min((e.other_vert(v) for e in v.link_edges if e.other_vert(v) in D and D[e.other_vert(v)]*d<0),key=lambda w:abs(D[w]),default=None)
                if q is not None and abs(d)<.22*(abs(d)+abs(D[q])): v.co=v.co.lerp(q.co,abs(d)/(abs(d)+abs(D[q])));D[v]=0
        new=set(v for v in D if D[v]==0)
        for e in list(bm.edges):
            v,w=e.verts
            if v in D and w in D and D[v]*D[w]<0:
                A,B=v.co.copy(),w.co.copy();lo,hi=0.,1.;sg=D[v]
                for _ in range(12):
                    m=(lo+hi)/2
                    if dist(A.lerp(B,m))*sg>0: lo=m
                    else: hi=m
                _,n=bmesh.utils.edge_split(e,v,lo);n.co=A.lerp(B,(lo+hi)/2);D[n]=0;new.add(n)
        for f in list(bm.faces):
            c=[v for v in f.verts if v in new]
            if len(c)==2 and not any(e.verts[0] in c and e.verts[1] in c for e in f.edges):
                try: bmesh.utils.face_split(f,c[0],c[1])
                except ValueError: pass
        fs=[f for f in bm.faces if all(v in D for v in f.verts) and sum(D[v] for v in f.verts)<-1e-5 and max(D[v] for v in f.verts)<.006]
        if mark is not None:
            for f in fs:f.material_index=mark
            return
        piece=None
        if keep:
            bm.faces.index_update();ids={f.index for f in fs};piece=bm.copy();piece.faces.ensure_lookup_table();bmesh.ops.delete(piece,geom=[f for i,f in enumerate(piece.faces) if i not in ids],context='FACES')
        old={e for e in bm.edges if e.is_boundary};bmesh.ops.delete(bm,geom=fs,context='FACES');nw=[e for e in bm.edges if e.is_boundary and e not in old]
        if depth: s.rim(bm,nw,depth)
        if piece:
            c=sum((v.co for v in piece.verts),Vector())/len(piece.verts)
            for v in piece.verts: # 3 mm shut line
                if v.is_boundary: d=(c-v.co);d.x=0;v.co+=d.normalized()*.0035
            s.rim(piece,[e for e in piece.edges if e.is_boundary],depth*.8)
        return piece
    @staticmethod
    def rim(bm,edges,depth):
        bm.normal_update();nm={v:v.normal.copy() for e in edges for v in e.verts};r=bmesh.ops.extrude_edge_only(bm,edges=edges);nv=[g for g in r['geom'] if isinstance(g,bmesh.types.BMVert)]
        for v in nv:
            b=min(nm,key=lambda k:(k.co-v.co).length_squared);v.co=v.co-nm[b]*depth
def finish(bm,name,m='paint'):
    me=bpy.data.meshes.new(name);bm.to_mesh(me);me.materials.append(MATS[m]);me.polygons.foreach_set('use_smooth',[True]*len(me.polygons));o=bpy.data.objects.new(name,me);COL.objects.link(o)
    e=o.modifiers.new('es','EDGE_SPLIT');e.split_angle=math.radians(38);apply(o);return o
orient(full)
sk=Skin(full);R=[] # R collects right-hand parts to mirror
wide=lambda v:v.co.x>.5
sk.cut('side',circ(YF,RF,.392),limit=wide,depth=.05);sk.cut('side',circ(YR,RR,.408),limit=wide,depth=.05)
VENT=[(.862,.215),(.840,.44),(.76,.575),(.655,.612),(.700,.44),(.735,.215)]
sk.cut('side',poly(VENT,.008),limit=wide,depth=.07)
SCOOP=[(-.62,.735),(-.735,.745),(-.775,.60),(-.70,.52),(-.63,.60)]
sk.cut('side',poly(SCOOP,.012),limit=wide,depth=.06)
DOOR=[(.545,.86),(.56,.60),(.53,.30),(.46,.205),(-.36,.205),(-.47,.31),(-.52,.55),(-.50,.86),(-.49,.95),(.52,.95)]
door=sk.cut('side',poly(DOOR,.01),keep=True,limit=lambda v:v.co.x>.70,depth=.03)
HX,HZ,HA,HB=.690,.690,.112,.122
HL=lambda a,b:(math.hypot((a-HX)/HA,(b-HZ)/HB)-1)*.115
sk.cut('front',HL,limit=lambda v:v.co.y>1.45 and v.co.x>.4,depth=.02)
sk.cut('front',poly([(-.1,.430),(.43,.430),(.515,.375),(.46,.175),(-.1,.175)],.012),limit=lambda v:v.co.y>1.9 and v.co.x<.6,depth=.06)
sk.cut('front',poly([(.590,.400),(.775,.375),(.82,.28),(.795,.175),(.545,.175)],.012),limit=lambda v:v.co.y>1.5 and v.co.x>.45,depth=.06)
sk.cut('top',poly([(.10,1.16),(.38,1.20),(.42,1.50),(.13,1.56)],.02),limit=lambda v:v.co.z>.6,depth=.05)
sk.cut('rear',poly([(-.1,.345),(.70,.345),(.76,.46),(.70,.50),(-.1,.50)],.01),limit=lambda v:v.co.y<-1.9 and v.co.x<.8,depth=.04)
# centre of the skin under the glasshouse is open so the cabin is visible
sk.cut('top',poly([(-.1,.66),(.66,.56),(.69,-.5),(.60,-1.02),(-.1,-1.08)]),limit=lambda v:v.co.z>.7,depth=.0)
HOOD=poly([(-.2,.56),(.62,.56),(.585,1.30),(.505,1.86),(.30,1.955),(-.2,1.97)],.0)
sk.cut('top',HOOD,mark=1,limit=lambda v:v.co.z>.5)
body=finish(sk.bm,'body');body.data.materials.append(MATS['carbon'])
R.append(body)
doorR=finish(door,'door')

def patch(plane,f,nu,nv,off,m,name='patch',tree=None,frame=None,smooth=True):
    """f(s,t)->(a,b) in projection plane; sits 'off' above the skin. frame: width fraction with black border"""
    V=[];fm=[]
    for j in range(nv):
        for i in range(nu):
            a,b=f(i/(nu-1),j/(nv-1))
            if plane=='side': h=(tree or BT).ray_cast(Vector((2,a,b)),Vector((-1,0,0)));ref=(1,0,.2)
            elif plane=='top': h=(tree or BT).ray_cast(Vector((a,b,3)),Vector((0,0,-1)));ref=(0,0,1)
            else: sg=1 if plane=='front' else -1;h=(tree or BT).ray_cast(Vector((a,4*sg,b)),Vector((0,-sg,0)));ref=(0,sg,.2)
            p=h[0] if h[0] is not None else (V and Vector(V[-1])) or Vector((0,0,0));n=fixn(h[1],ref) if h[1] is not None else Vector((0,0,0));V.append(p+n*off)
    F=grid_faces(nv,nu);ms=[m]
    if frame:
        ms=[m,'frit'];
        for j in range(nv-1):
            for i in range(nu-1): fm.append(1 if (i<frame[0] or i>=nu-1-frame[1] or j<frame[2] or j>=nv-1-frame[3]) else 0)
    o=new_obj(name,V,F,m,smooth,ms,fm or None);orient_to(o,ref);return o
def orient_to(o,ref):
    s=sum((p.normal.dot(Vector(ref))*p.area for p in o.data.polygons))
    if s<0:o.data.flip_normals()

# arch lips
for yc,rz,Rr in((YF,RF,.392),(YR,RR,.408)):
    pts=[]
    for k in range(41):
        a=math.radians(-24+228*k/40);y,z=yc+Rr*math.cos(a),rz+Rr*math.sin(a)
        if z<.15: continue
        q=side(yc+(Rr+.004)*math.cos(a),rz+(Rr+.004)*math.sin(a))[0]
        if q: pts.append((q.x-.004,y,z))
    R.append(tube('lip',pts,.0085,'paint',8,1))
    # wheel housing liner
    V=[];F=[]
    for k in range(25):
        a=math.radians(-15+210*k/24)
        for x in(.50,.90): V.append((x,yc+(Rr+.012)*math.cos(a),rz+(Rr+.012)*math.sin(a)))
    for k in range(24): F.append((2*k,2*k+1,2*k+3,2*k+2))
    F.append(tuple(range(0,50,2)));R.append(new_obj('liner',V,F,'mesh'))
# side vent: blades
R.append(box('ventback',(.80,.775,.40),(.02,.30,.46),'mesh',0))
for z in(.30,.40,.50): R.append(box('blade',(.875,.755+(.5-z)*.1,z),(.05,.15,.012),'black',.003,(0,.25,0)))
R.append(box('scoopback',(.855,-.70,.63),(.02,.22,.28),'mesh',0))

# ---------------------------------------------------------------- GLASSHOUSE
# Y, centre z, roof mid(x,z), roof edge(x,z), window mid(x,z), base(x,z)
GH=[(.800,.880,(.34,.874),(.60,.850),(.685,.835),(.72,.80)),
(.620,.990,(.33,.980),(.575,.948),(.690,.888),(.742,.82)),
(.360,1.122,(.31,1.110),(.548,1.072),(.690,.960),(.752,.84)),
(.100,1.222,(.30,1.210),(.535,1.168),(.680,1.020),(.758,.85)),
(-.160,1.268,(.295,1.256),(.528,1.212),(.674,1.048),(.760,.86)),
(-.420,1.274,(.29,1.262),(.518,1.216),(.668,1.052),(.762,.87)),
(-.720,1.246,(.28,1.234),(.500,1.186),(.655,1.036),(.760,.88)),
(-1.020,1.184,(.27,1.172),(.478,1.124),(.630,1.000),(.745,.88)),
(-1.320,1.096,(.27,1.086),(.468,1.044),(.605,.955),(.715,.86)),
(-1.620,1.000,(.28,.992),(.480,.960),(.600,.900),(.690,.83)),
(-1.880,.922,(.29,.917),(.500,.895),(.600,.850),(.670,.79)),
(-2.080,.862,(.30,.858),(.510,.840),(.600,.800),(.650,.75))]
GP=[[(0,g[0],g[1])]+[(x,g[0]-.10*max(0,min(1,(g[0]+.1)/.7))*(x/.6)**2.2+(.05*max(0,min(1,(-1.4-g[0])/.6))*(x/.6)**2),z) for x,z in g[2:]] for g in GH]
GG=grid_surface(GP,46,150).reshape(-1,3);GG[:,0]=np.maximum(GG[:,0],0)
gref=new_obj('ghref',GG,grid_faces(150,46),'paint');orient(gref);GT=bvh(gref)
gs=Skin(gref);_o=(side,top)
def side(y,z,far=2.0):
    h=GT.ray_cast(Vector((far,y,z)),Vector((-1,0,0)));return h[0],h[1]
def top(x,y,t=None):
    h=(t or GT).ray_cast(Vector((x,y,3)),Vector((0,0,-1)));return h[0],h[1]
def zl(y): return .905+.05*max(0,(-.35-y))+.0*y
def zh(y): return float(np.interp(y,[-1.06,-.98,-.85,-.65,-.40,-.1,.15,.35,.52,.60],[.965,1.005,1.065,1.125,1.168,1.172,1.128,1.052,.960,.915]))
SW=[(y,zl(y)) for y in np.linspace(-1.05,.585,24)]+[(y,zh(y)) for y in np.linspace(.585,-1.05,30)]
gs.cut('side',poly(SW),limit=lambda v:v.co.x>.42,depth=.016)
wsw=lambda y:float(np.interp(y,[.16,.45,.74],[.470,.535,.590]))
ws_lo=lambda x:.735-.085*(x/.6)**2;ws_hi=lambda x:.150-.050*(x/.5)**2
WS=[(-.1,ws_lo(0))]+[(x,ws_lo(x)) for x in np.linspace(0,.59,14)]+[(x,ws_hi(x)) for x in np.linspace(.472,0,12)]+[(-.1,ws_hi(0))]
gs.cut('top',poly(WS),limit=lambda v:v.co.z>.86,depth=.016)
rw_hi=lambda x:-.735+.04*(x/.45)**2;rw_lo=lambda x:-1.315+.05*(x/.45)**2
RW=[(-.1,rw_hi(0))]+[(x,rw_hi(x)) for x in np.linspace(0,.435,10)]+[(x,rw_lo(x)) for x in np.linspace(.40,0,10)]+[(-.1,rw_lo(0))]
gs.cut('top',poly(RW),limit=lambda v:v.co.z>.9,depth=.016)
gs.cut('top',poly([(-.1,.135),(.30,.115),(.468,.055),(.455,-.70),(-.1,-.72)]),mark=1,limit=lambda v:v.co.z>1.0)
gs.cut('top',poly([(-.1,-1.37),(.43,-1.33),(.45,-1.90),(.40,-1.97),(-.1,-1.99)]),mark=1,limit=lambda v:v.co.z>.7)
gh=finish(gs.bm,'gh');gh.data.materials.append(MATS['carbon'])
R.append(gh)
# glazing; panes overlap the openings with a black ceramic border
E=.012
def swf(y0,y1):
    def f(s,t): y=y0+(y1-y0)*s;a,b=zl(y)-E,zh(y)+E;return y,a+(b-a)*t
    return f
gdoor=patch('side',swf(.605,-.455),44,14,.002,'glass','gdoor',GT,(1,1,1,1))
R.append(patch('side',swf(-.475,-1.07),26,12,.002,'glass','gquarter',GT,(1,2,1,1)))
bp=patch('side',lambda s,t:(-.445-.04*s,zl(-.46)-.02+(zh(-.46)-zl(-.46)+.04)*t),4,10,.004,'black','bpillar',GT);R.append(bp)
R.append(patch('top',lambda s,t:((wsw(ws_lo(0)+(ws_hi(0)-ws_lo(0))*t)+E)*s,(ws_lo(s*.58)+E)*(1-t)+(ws_hi(s*.47)-E)*t),30,30,.002,'glass','windscreen',GT,(0,1,1,1)))
R.append(patch('top',lambda s,t:((.448-.03*t)*s,(rw_hi(s*.44)+E)*(1-t)+(rw_lo(s*.40)-E)*t),20,22,.002,'glass','rearglass',GT,(0,1,1,1)))
# cabin lining: inner skin
L_=GG.copy();c=np.array([0,-.3,.75]);L_=(L_-c)*np.array([.965,.985,.955])+c
lref=new_obj('lin',L_,grid_faces(150,46),'alcantara');lin=Skin(lref)
def side(y,z,far=2.0):
    h=GT.ray_cast(Vector((far,y,z)),Vector((-1,0,0)));return (h[0]+Vector((-.024,0,0)) if h[0] else None),h[1]
def top(x,y,t=None):
    h=GT.ray_cast(Vector((x,y,3)),Vector((0,0,-1)));return (h[0]+Vector((0,0,-.022)) if h[0] else None),h[1]
lin.cut('side',poly(SW,.004),limit=lambda v:v.co.x>.40,depth=0);lin.cut('top',poly(WS,.004),limit=lambda v:v.co.z>.84,depth=0);lin.cut('top',poly(RW,.004),limit=lambda v:v.co.z>.88,depth=0)
bmesh.ops.delete(lin.bm,geom=[f for f in lin.bm.faces if f.calc_center_median().y<-1.45 or f.calc_center_median().z<.80],context='FACES')
lo=finish(lin.bm,'lining','alcantara');orient_to(lo,(0,0,-1));R.append(lo)
side,top=_o

# ---------------------------------------------------------------- lights
def ell(k,r0=0.0):
    def f(s,t): a=2*math.pi*s;r=(r0+(1-r0)*t)*k;return HX+HA*r*math.cos(a),HZ+HB*r*math.sin(a)
    return f
R.append(patch('front',ell(1.0),40,8,.004,'lens','lens'))
buck=[];cx=Vector((HX,1.72,HZ))
for r,d in((1.0,.006),(.93,.05),(.5,.085),(0.001,.09)):
    for k in range(32):
        a=2*math.pi*k/32;q=front(HX+HA*r*math.cos(a),HZ+HB*r*math.sin(a))[0];buck.append((q.x,q.y-d,q.z))
F=[(j*32+i,j*32+(i+1)%32,(j+1)*32+(i+1)%32,(j+1)*32+i) for j in range(3) for i in range(32)];b=new_obj('bucket',buck,F,'frit');orient_to(b,(0,1,0));R.append(b)
for r0,r1,d0,d1,m_ in((.985,.90,.006,.012,'chrome'),(.90,.84,.012,.030,'black')): # bezel and inner step
    V=[]
    for r,d in((r0,d0),(r1,d1)):
        for k in range(48):
            a=2*math.pi*k/48;q=front(HX+HA*r*math.cos(a),HZ+HB*r*math.sin(a))[0];V.append((q.x,q.y-d,q.z))
    b=new_obj('bezel',V,[(i,(i+1)%48,48+(i+1)%48,48+i) for i in range(48)],m_);orient_to(b,(0,1,0));R.append(b)
for dx,dz in((-.040,.046),(.042,.044),(-.040,-.040),(.042,-.042)):
    q=front(HX+dx,HZ+dz)[0];M_=Matrix.Translation((q.x,q.y-.040,q.z))@Matrix.Rotation(math.pi/2,4,'Z')
    for nm,prof,mt in(('cup',[(.016,.036),(.004,.033),(-.012,.026)],'chrome'),('ringl',[(.012,.0335),(.015,.031),(.012,.0285)],'ledw'),('proj',[(.012,.001),(.010,.010),(.004,.018),(-.006,.023),(-.014,.025)],'frit')):
        o=lathe(nm,prof,mt,24);o.data.transform(M_);orient_to(o,(0,1,0)) if nm!='proj' else None;R.append(o)
R.append(patch('front',lambda s,t:(.560+.235*s,.455+.013*t-.030*s*s),18,4,.004,'ledw','drl'))
R.append(patch('rear',lambda s,t:(.80*s,.690+.013*t),40,4,.006,'ledr','tail'))
R.append(patch('rear',lambda s,t:(.60+.215*s,.668+.013*t),20,4,.004,'ledr','tail2'))
R.append(patch('rear',lambda s,t:(.832*s,.655+.056*t),40,8,.0015,'frit','tailband'))

# ---------------------------------------------------------------- aero and trim
def plate(name,outline,z,th,m,bev=.004):
    n=len(outline);V=[(x,y,z) for x,y in outline]+[(x,y,z+th) for x,y in outline]
    F=[tuple(range(n))[::-1],tuple(range(n,2*n))]+[(i,(i+1)%n,n+(i+1)%n,n+i) for i in range(n)];o=new_obj(name,V,F,m,True);orient(o)
    if bev:bevel(o,bev)
    return o
lip=[(x,wrap(2.262,x)+.055-.02*(x/.8)**2) for x in np.linspace(0,.80,16)]
R.append(plate('splitter',lip+[(.90,1.72),(.90,1.60),(.0,1.60)],.085,.022,'carbon'))
R.append(box('canard',(.86,1.80,.30),(.10,.16,.008),'carbon',.002,(.18,-.12,.35)))
R.append(plate('skirt',[(.80,.82),(.925,.80),(.935,0),(.935,-.70),(.905,-.80),(.80,-.80)],.085,.03,'carbon'))
R.append(plate('floor',[(0,2.1),(.70,1.95),(.80,1.6),(.55,1.6),(.55,.80),(.86,.80),(.86,-.80),(.55,-.80),(.55,-1.65),(.80,-1.65),(.78,-2.05),(0,-2.05)],.095,.012,'mesh',0))
R.append(box('mouth',(.24,2.03,.275),(.56,.02,.26),'mesh',0));R.append(box('mouth2',(.66,1.80,.255),(.34,.02,.24),'mesh',0,(0,0,-.35)))
for z in(.235,.305): R.append(box('slat',(.23,2.17,z),(.50,.045,.010),'black',.003,(0,0,-.05)))
R.append(box('radback',(.26,1.36,.655),(.42,.46,.02),'mesh',0,(-.19,0,0)))
for k in range(4): R.append(box('radfin',(.255,1.235+k*.085,.735-k*.0165),(.32,.012,.05),'black',.002,(.75,0,0)))
for k in range(6): # fender louvres
    y=1.44-k*.085;R.append(patch('top',lambda s,t,y=y:(.665+.155*s,y+.040*t),10,4,.004,'mesh','louvre'));q=top(.742,y+.05)[0];R.append(patch('top',lambda s,t,y=y:(.66+.165*s,y+.038+.026*t),10,4,.012,'paint','louvrefin'))
for x in(.30,): R.append(box('rooffin',(x,-.52,1.250),(.008,.40,.035),'carbon',.002,(.045,0,0)))
for k in range(5): R.append(patch('top',lambda s,t,k=k:(.36*s,-1.42-k*.075-.036*t),14,4,.005,'mesh','lid',GT))
# ducktail and rear bumper detail
R.append(tube('duck',[(0,-2.075,.892),(.30,-2.07,.890),(.55,-2.03,.876),(.70,-1.94,.852),(.79,-1.80,.815)],.016,'carbon',8,5,[.017,.016,.009]))
for dx in(.0,): R.append(box('plate',(0.0,-2.300,.56),(.26,.012,.10),'black',.003))
R.append(box('rearback',(.34,-2.16,.425),(.70,.02,.18),'mesh',0))
TILT=.262
for x in(.20,.37,.54,.70): R.append(box('strake',(x,-2.13,.215),(.010,.46,.105),'carbon',.002,(-TILT,0,0)))
df=plate('diffuser',[(0,-1.80),(.74,-1.80),(.78,-2.10),(.73,-2.36),(0,-2.40)],0,.016,'carbon');df.data.transform(Matrix.Translation((0,-1.80,.165))@Matrix.Rotation(-TILT,4,'X')@Matrix.Translation((0,1.80,0)));R.append(df)
R.append(box('difback',(.37,-2.17,.33),(.74,.02,.15),'black',0))
ex=lathe('exh',[(-.10,.058),(-.004,.058),(.004,.055),(.0,.049),(-.16,.046),(-.16,.0)],'chrome',28);ex.data.transform(Matrix.Translation((.088,-2.372,.432))@Matrix.Rotation(-math.pi/2,4,'Z'));R.append(ex)
# mirrors belong to the doors
m1=lathe('mir',[(-.075,.0),(-.07,.035),(-.045,.062),(0,.075),(.04,.077),(.055,.072)],'paint',24);m1.data.transform(Matrix.Translation((.965,.44,.945))@Matrix.Rotation(-math.pi/2,4,'Z')@Matrix.Diagonal((1.0,1.55,.92,1)))
orient(m1)
m2=new_obj('mirg',[(.965+.108*math.cos(a),.386,.945+.062*math.sin(a)) for a in np.linspace(0,2*math.pi,25)[:-1]],[tuple(range(24))],'mirror',False);orient_to(m2,(0,-1,0))
m3=tube('mirs',[(.80,.42,.885),(.86,.43,.905),(.93,.44,.915)],.012,'carbon',8,4)
dpanel=patch('side',lambda s,t:(.50-.95*s,.24+.62*t),14,10,-.045,'leather','dcard');dpanel.data.flip_normals()
dpull=box('dpull',(.79,.02,.62),(.03,.30,.05),'red',.008);hand=patch('side',lambda s,t:(-.30-.15*s,.735+.028*t),10,4,.006,'paint','handle')
frame=tube('dframe',[(q.x-.004,y,z) for y,z,q in ((y,zh(y)+.008,GT.ray_cast(Vector((2,y,zh(y)+.008)),Vector((-1,0,0)))[0]) for y in np.linspace(.56,-.46,16)) if q],.007,'black',6,1)
DR=join('door_R',[doorR,gdoor,m1,m2,m3,dpanel,dpull,hand,frame]);DL=mirror(DR,'door_L')

# ---------------------------------------------------------------- INTERIOR (left-hand drive: driver at x<0)
I=[]
fl=[(-.70,.95,.16),(.70,.95,.16),(.70,-1.0,.16),(-.70,-1.0,.16)];I.append(new_obj('cabfloor',fl+[(x,y,.45 if y>0 else .75) for x,y,z in fl],[(0,3,2,1),(0,1,5,4),(2,3,7,6)],'alcantara'))
for s in(-1,1): I.append(box('tun',(s*.71,-.05,.35),(.03,1.7,.46),'alcantara',0))
dash=[]
for x in np.linspace(-.72,.72,37):
    hood=.050*math.exp(-((x+.36)/.17)**4);w=.0
    prof=[(.80,.855),(.66,.880+hood*.2),(.50,.893+hood*.8),(.42,.888+hood),(.375,.865+hood),(.365,.820),(.380,.760),(.355,.735),(.375,.66),(.46,.56),(.55,.45)]
    dash.append([(x,y-.06*(x/.72)**2*0,z-.035*(abs(x)/.72)**3) for y,z in prof])
D=grid_surface(dash,34,73).reshape(-1,3);do=new_obj('dash',D,grid_faces(73,34),'leather');orient_to(do,(0,-1,.6));I.append(do)
I.append(box('dashtrim',(.16,.352,.775),(.92,.012,.040),'carbon',.003));I.append(box('dashred',(.16,.349,.752),(.92,.006,.004),'red',0))
def dial(x,z,r,m,y=.365,name='dial'):
    V=[(x+r*math.cos(a),y+.012*math.sin(a)*(r/.05)*.3,z+r*math.sin(a)) for a in np.linspace(0,2*math.pi,33)[:-1]];o=new_obj(name,V,[tuple(range(32))],m,False);orient_to(o,(0,-1,0));return o
CX=-.36
I.append(dial(CX,.872,.058,'tach',.352,'tachface'));I.append(tube('tring',[(CX+.060*math.cos(k*math.pi/16),.351,.872+.060*math.sin(k*math.pi/16)) for k in range(33)],.0035,'chrome',6,1))
q=[(-.17,-.030),(.17,-.030),(.17,.030),(-.17,.030)]
for a,b in((-.165,-.066),(.066,.165)):
    o=new_obj('sidescr',[(CX+a,.356,.845),(CX+b,.356,.845),(CX+b,.353,.893),(CX+a,.353,.893)],[(0,1,2,3)],'screen',False);orient_to(o,(0,-1,0));I.append(o)
o=new_obj('centre',[(-.135,.348,.800),(.135,.348,.800),(.135,.345,.905),(-.135,.345,.905)],[(0,1,2,3)],'screen',False);orient_to(o,(0,-1,0));I.append(o);I.append(box('cbez',(0,.362,.852),(.29,.024,.122),'black',.006))
for x in(-.62,-.19,.19,.62):
    I.append(box('vent',(x,.352,.808),(.105,.016,.030),'mesh',.003))
    for k in range(3): I.append(box('vs',(x,.343,.799+k*.009),(.10,.008,.0025),'chrome' if k==1 else 'black',0))
I.append(box('console',(0,-.02,.42),(.24,.95,.34),'leather',.03));I.append(box('ctop',(0,.02,.595),(.20,.72,.012),'carbon',.004));I.append(tube('shift',[(0,.10,.60),(0,.095,.65)],.020,'leather',14,1,[.016,.024]));I.append(box('hb',(0,-.12,.612),(.05,.10,.02),'black',.005))
for x in(-.36,.36): # fixed-back carbon buckets
    prof=[(.12,.30),(.02,.265),(-.18,.255),(-.34,.275),(-.42,.36),(-.50,.60),(-.565,.85),(-.60,1.02),(-.615,1.10)];wd=[.20,.215,.225,.225,.225,.235,.205,.135,.105];bo=[.055,.085,.095,.10,.12,.115,.085,.035,.02]
    g=[]
    for (y,z),w,b in zip(prof,wd,bo):
        g.append([(x+w*k+0,y+(b*abs(k)**2.6 if z>.33 else 0),z+(b*abs(k)**2.6 if z<=.45 else 0)) for k in np.linspace(-1,1,9)])
    s=grid_surface(g,18,30).reshape(-1,3);so=new_obj('seat',s,grid_faces(30,18),'alcantara');orient_to(so,(0,1,.8));I.append(so);bk=so.copy();bk.data=so.data.copy();bk.data.transform(Matrix.Translation((0,-.028,-.02)));bk.data.materials[0]=MATS['carbon'];bk.data.flip_normals();COL.objects.link(bk);I.append(bk)
    for sx in(-.075,.075): I.append(tube('belt',[(x+sx,-.60,.93),(x+sx,-.52,.80),(x+sx*.8,-.38,.50),(x+sx*.3,-.28,.36)],.014,'red',6,4))
cage=[[(.60,-.60,.20),(.62,-.62,.85),(.50,-.66,1.135),(.25,-.68,1.185),(0,-.68,1.19)],[(.56,-.64,1.05),(.52,-1.0,.92),(.48,-1.25,.75)],[(.56,-.62,.95),(0,-.80,.60),(-.45,-1.1,.55)]]
for c_ in cage:
    for s in(1,-1): I.append(tube('cage',[(s*a,b,z) for a,b,z in c_],.019,'black',8,5))
I.append(box('bulk',(0,-1.12,.60),(1.24,.02,.62),'alcantara',0));I.append(box('rvm',(0,.20,1.125),(.20,.02,.055),'black',.008));o=new_obj('rvmg',[(-.095,.188,1.100),(.095,.188,1.100),(.095,.188,1.150),(-.095,.188,1.150)],[(0,1,2,3)],'mirror',False);orient_to(o,(0,-1,0));I.append(o)
for x,z in((-.44,.30),(-.33,.30)): I.append(box('pedal',(x,.60,z),(.06,.012,.10),'metal',.004,(-.4,0,0)))
interior=join('interior',I)
# steering wheel: local origin at hub, axis tilted; exported as a pivoting node
sw=[]
rim=[]
for k in range(49):
    a=2*math.pi*k/48;r=.178-(.020*max(0,-math.sin(a)-.72)/.28 if math.sin(a)<-.72 else 0);rim.append((r*math.cos(a),0,r*math.sin(a)))
sw.append(tube('rim',rim,.0155,'alcantara',12,1))
sw.append(lathe('hub',[(-.035,.0),(-.034,.045),(-.022,.058),(.03,.060)],'leather',28));sw[-1].data.transform(Matrix.Rotation(math.pi/2,4,'Z'))
for a,w in((0,.034),(math.pi,.034),(-math.pi/2,.030)):
    for off in((.012,-.012) if a==-math.pi/2 else (0,)):
        c,s=math.cos(a),math.sin(a);sw.append(box('spk',((.110)*c+off*1.6*(a==-math.pi/2),-.004,.110*s-.004),(.115 if abs(c)>.5 else .014,.010,w if abs(c)>.5 else .115),'carbon',.003))
for x in(-.072,.072): sw.append(lathe('knob',[(-.03,.0),(-.03,.012),(-.012,.014)],'chrome',16));sw[-1].data.transform(Matrix.Translation((x,-.002,-.042 if x>0 else .036))@Matrix.Rotation(math.pi/2,4,'Z'))
for s in(-1,1): sw.append(box('paddle',(s*.105,.030,.045),(.085,.006,.055),'carbon',.003))
steer=join('steering',sw)

# ---------------------------------------------------------------- WING
W=[]
def foil(name,x0,x1,yc,zc,chord,ang,cam,th,m,droop=0,n=22):
    V=[];F=[];pr=[]
    for k in range(25):
        t=k/24;s=.5*(1-math.cos(math.pi*t));y=.5-s;hh=th*(1.48*math.sqrt(s)-.63*s-1.76*s*s+1.42*s**3-.51*s**4);pr.append((y,-cam*4*s*(1-s),hh*2.5))
    loop=[(y,c+h) for y,c,h in pr]+[(y,c-h) for y,c,h in pr[-2:0:-1]];K=len(loop)
    for i in range(n+1):
        x=x0+(x1-x0)*i/n;dz=-droop*(abs(x)/x1)**3
        for a,b in loop: ya,za=a*chord,b*chord;V.append((x,yc+ya*math.cos(ang)-za*math.sin(ang),zc+dz+ya*math.sin(ang)+za*math.cos(ang)))
    for i in range(n):
        for k in range(K): F.append((i*K+k,i*K+(k+1)%K,(i+1)*K+(k+1)%K,(i+1)*K+k))
    F+=[tuple(range(K)),tuple(range(n*K,(n+1)*K))[::-1]];o=new_obj(name,V,F,m);orient(o);return o
W.append(foil('mainplane',-.86,.86,-2.02,1.255,.30,-.10,.05,.10,'carbon',.035))
flap=foil('flap',-.855,.855,0,0,.155,-.42,.05,.10,'carbon',0)
ep=[(-1.84,1.265),(-1.87,1.305),(-2.05,1.345),(-2.30,1.365),(-2.335,1.33),(-2.30,1.17),(-2.20,1.105),(-1.98,1.13),(-1.88,1.20)]
for s in(-1,1):
    n=len(ep);V=[(s*.862,y,z) for y,z in ep]+[(s*.872,y,z) for y,z in ep];o=new_obj('endplate',V,[tuple(range(n)),tuple(range(n,2*n))[::-1]]+[(i,(i+1)%n,n+(i+1)%n,n+i) for i in range(n)],'carbon');orient(o);bevel(o,.003);W.append(o)
    # swan neck: rises ahead of the plane, arcs over and hangs it from above
    c=[(-1.70,.900),(-1.685,1.02),(-1.70,1.16),(-1.76,1.262),(-1.85,1.312),(-1.95,1.312),(-2.03,1.285)];wd=[.085,.062,.046,.040,.036,.032,.024]
    c=np.array(c);t=np.r_[0,np.cumsum(np.linalg.norm(np.diff(c,axis=0),axis=1))];q=np.linspace(0,t[-1],25);cc=nspline(t,c,q);w=np.interp(q,t,wd);T=np.gradient(cc,axis=0);T/=np.linalg.norm(T,axis=1)[:,None];N=np.stack([-T[:,1],T[:,0]],1)
    V=[]
    for x in(s*.392,s*.404):
        for k in range(25): V.append((x,*(cc[k]+N[k]*w[k])));V.append((x,*(cc[k]-N[k]*w[k])))
    F=[];o_=50
    for k in range(24): a=2*k;F+=[(a,a+1,a+3,a+2),(o_+a,o_+a+2,o_+a+3,o_+a+1),(a,a+2,o_+a+2,o_+a),(a+1,o_+a+1,o_+a+3,a+3)]
    F+=[(0,o_,o_+1,1),(48,49,o_+49,o_+48)];o=new_obj('swan',V,F,'carbon');orient(o);W.append(o)
wing=join('wing',W);flap.name='flap'

# ---------------------------------------------------------------- WHEELS (hub at origin, +x outboard)
def wheel(name,R_,rim,w,n=10):
    h=w/2;sw_=R_-rim;O=[]
    tp=[(-h*.86,rim-.004),(-h*.97,rim+sw_*.22),(-h,rim+sw_*.5),(-h*.965,rim+sw_*.80),(-h*.90,R_-.008),(-h*.80,R_-.002)]
    tr=[]
    for k in(-.52,-.18,.18,.52): tr+=[(h*(k-.035),R_),(h*(k-.03),R_-.007),(h*(k+.03),R_-.007),(h*(k+.035),R_)]
    tp=tp+tr+[(-a,b) for a,b in tp[::-1]];O.append(lathe('tyre',tp,'rubber',72))
    O.append(lathe('barrel',[(-h*.86,rim+.004),(-h*.88,rim-.012),(-h*.7,rim-.022),(h*.35,rim-.030),(h*.72,rim-.018),(h*.86,rim-.006),(h*.90,rim+.004),(h*.86,rim+.010)],'wheel',72))
    O.append(lathe('hubc',[(h*.10,.075),(h*.42,.070),(h*.52,.058),(h*.54,.040)],'wheel',36));O.append(lathe('lock',[(h*.50,.040),(h*.66,.038),(h*.70,.032),(h*.70,.018),(h*.60,.016),(h*.60,.001)],'black',12));O.append(lathe('lockr',[(h*.655,.0388),(h*.69,.036)],'red',24))
    for i in range(n):
        for s in(-1,1):
            a0=2*math.pi*i/n;pts=[];
            for t in np.linspace(0,1,7):
                r=.058+(rim-.020-.058)*t;da=s*(.055+.115*max(0,t-.30)/.70)*(1 if t>.0 else 1);x=h*(.44+.36*t**1.6)-.012*math.sin(math.pi*t)
                pts.append((x,r,a0+da,.0125-.004*math.sin(math.pi*t)+.003*t,.030-.012*t))
            V=[]
            for x,r,a,hw,d in pts:
                c,sn=math.cos(a),math.sin(a)
                for xx,ww in((x,-hw*.55),(x-.004,-hw),(x-d,-hw*.8),(x-d,hw*.8),(x-.004,hw),(x,hw*.55)): V.append((xx,r*c-ww*sn,r*sn+ww*c))
            F=[(j*6+k,j*6+(k+1)%6,(j+1)*6+(k+1)%6,(j+1)*6+k) for j in range(6) for k in range(6)];o=new_obj('spoke',V,F,'wheel');orient(o);O.append(o)
    ob=join(name,O);e=ob.modifiers.new('e','EDGE_SPLIT');e.split_angle=math.radians(35);apply(ob);return ob
def brake(name,rd,x,ang):
    O=[lathe('disc',[(x-.017,rd*.52),(x-.017,rd),(x+.017,rd),(x+.017,rd*.52),(x-.017,rd*.52)],'disc',56),lathe('bell',[(x+.018,rd*.56),(x+.030,rd*.50),(x+.045,rd*.30),(x+.045,.02)],'black',32)]
    V=[];F=[];k=13
    for i in range(k):
        a=ang+(i/(k-1)-.5)*1.05;e=1-.25*abs(i/(k-1)-.5)**3*8*.5
        for xx,rr in((x-.055,rd*.70),(x-.060,rd*1.0),(x-.03,rd*1.085*e+.0),(x+.035,rd*1.085*e),(x+.058,rd*1.0),(x+.055,rd*.66)): V.append((xx,rr*math.cos(a),rr*math.sin(a)))
    F=[(j*6+q,j*6+(q+1)%6,(j+1)*6+(q+1)%6,(j+1)*6+q) for j in range(k-1) for q in range(6)]+[tuple(range(6)),tuple(range((k-1)*6,k*6))];o=new_obj('cal',V,F,'caliper');orient(o);O.append(o);return join(name,O)
wF=wheel('wheel_F',RF,.262,.275);wRr=wheel('wheel_R',RR,.274,.335);bF=brake('brake_F',.204,-.030,math.pi*.97);bR=brake('brake_R',.195,-.045,.12)

for o in(full,gref,lref): bpy.data.objects.remove(o)
right=join('shellR',R);left=mirror(right,'shellL');shell=join('body',[right,left])
bm=bmesh.new();bm.from_mesh(shell.data);bmesh.ops.remove_doubles(bm,verts=[v for v in bm.verts if abs(v.co.x)<2e-4],dist=3e-4);bm.to_mesh(shell.data);bm.free()
PIV={'steering':(CX,.235,.795),'flap':(0,-2.215,1.318),'door_L':(-.86,.53,.55),'door_R':(.86,.53,.55)}
steer.matrix_world=Matrix.Translation(PIV['steering'])@Matrix.Rotation(-math.radians(24),4,'X');flap.matrix_world=Matrix.Translation(PIV['flap'])
inst=[]
for src,y,x,z in((wF,YF,TF,RF),(wRr,YR,TR,RR),(bF,YF,TF,RF),(bR,YR,TR,RR)):
    src.matrix_world=Matrix.Translation((x,y,z));n=src.copy();COL.objects.link(n);n.matrix_world=Matrix.Translation((-x,y,z))@Matrix.Scale(-1,4,(1,0,0));inst.append(n)
print('TRIS',{o.name:sum(len(p.vertices)-2 for p in o.data.polygons) for o in(shell,DL,interior,steer,wing,flap,wF,wRr,bF,bR)})
bpy.ops.wm.save_as_mainfile(filepath=os.path.join(OUT,'car.blend'))
