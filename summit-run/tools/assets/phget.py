import json,os,sys,urllib.request,concurrent.futures as cf
R='work/ph/';UA={'User-Agent':'summit-run-build'}
def get(u): return urllib.request.urlopen(urllib.request.Request(u,headers=UA),timeout=60).read()
def files(a): return json.loads(get('https://api.polyhaven.com/files/'+a))
jobs=[];info=[]
def tex(a,maps,res='1k'):
    f=files(a)
    for m,keys in maps.items():
        k=next((k for k in keys if k in f),None)
        if k: jobs.append((f[k][res]['jpg']['url'],f'{R}tex/{a}_{m}.jpg'))
        else: info.append((a,m,'missing',list(f)))
def model(a,res='1k'):
    f=files(a);g=f['gltf'][res]['gltf'];jobs.append((g['url'],f'{R}mod/{a}/{a}.gltf'))
    for p,v in g['include'].items(): jobs.append((v['url'],f'{R}mod/{a}/{p}'))
    info.append((a,sum(v['size'] for v in g['include'].values())//1024,'KB'))
D=['Diffuse','diffuse','diff_png'];N=['nor_gl'];Q=['Rough','rough'];A=['AO','ao']
T=['asphalt_02','asphalt_04','cliff_side','rock_face_03','mossy_rock','forrest_ground_01','brown_mud_leaves_01','leafy_grass','bark_brown_02','bark_willow','aerial_grass_rock','concrete_wall_003','stone_wall']
Mo=['fern_02','shrub_01','shrub_02','shrub_03','shrub_04','nettle_plant','celandine_01','dandelion_01','grass_medium_01','grass_medium_02','weed_plant_02','shrub_sorrel_01','periwinkle_plant','rock_moss_set_01','rock_moss_set_02','boulder_01']
def safe(fn,*a):
    try: fn(*a)
    except Exception as e: info.append((a[0],'ERR',repr(e)[:90]))
with cf.ThreadPoolExecutor(8) as x:
    list(x.map(lambda a:safe(tex,a,{'d':D,'n':N,'r':Q,'ao':A}),T));list(x.map(lambda a:safe(model,a),Mo))
h=files('kloofendal_48d_partly_cloudy_puresky');jobs.append((h['hdri']['4k']['hdr']['url'],R+'sky_a.hdr'))
def dl(j):
    u,p=j;os.makedirs(os.path.dirname(p),exist_ok=True)
    if '..' in p: return 'skip '+p
    if not os.path.exists(p):
        try: open(p,'wb').write(get(u))
        except Exception as e: return p+' '+repr(e)[:80]
with cf.ThreadPoolExecutor(10) as x: bad=[b for b in x.map(dl,jobs) if b]
print(len(jobs),'files; failed:',bad)
for i in info: print(i)
