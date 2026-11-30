"""Small mesh helpers for the VARUNA Blender scripts (sizes in millimetres, x = shaft axis)."""
import math
import numpy as np
import bpy, bmesh
from mathutils import Matrix


def revolve_loop(pts, n=180):
    pts = np.asarray(pts, float); m = len(pts)
    V = np.zeros((n * m, 3))
    for k, a in enumerate(np.linspace(0, 2 * np.pi, n, endpoint=False)):
        V[k*m:(k+1)*m, 0] = pts[:, 0]
        V[k*m:(k+1)*m, 1] = pts[:, 1] * np.cos(a)
        V[k*m:(k+1)*m, 2] = pts[:, 1] * np.sin(a)
    F = [(k*m+i, k*m+(i+1) % m, ((k+1) % n)*m+(i+1) % m, ((k+1) % n)*m+i)
         for k in range(n) for i in range(m)]
    return V, F


def prism(poly, axis, lo, hi):
    poly = np.asarray(poly, float); k = len(poly)
    def p3(a, p):
        return (a, p[0], p[1]) if axis == 'x' else (p[0], a, p[1]) if axis == 'y' else (p[0], p[1], a)
    V = np.array([p3(lo, p) for p in poly] + [p3(hi, p) for p in poly])
    F = [tuple(range(k))[::-1], tuple(range(k, 2 * k))]
    F += [(i, (i+1) % k, k+(i+1) % k, k+i) for i in range(k)]
    return V, F


def box(x0, x1, y0, y1, z0, z1):
    return prism([(x0, z0), (x1, z0), (x1, z1), (x0, z1)], 'y', y0, y1)


def circle(r, cx=0.0, cy=0.0, n=48):
    a = np.linspace(0, 2 * np.pi, n, endpoint=False)
    return np.stack([cx + r * np.cos(a), cy + r * np.sin(a)], 1)


def cyl_x(r, x0, x1, n=48):
    return prism(circle(r, 0, 0, n), 'x', x0, x1)


def rot_x(VF, ang):
    V, F = VF; c, s = math.cos(ang), math.sin(ang)
    V = V.copy(); y, z = V[:, 1].copy(), V[:, 2].copy()
    V[:, 1] = c * y - s * z; V[:, 2] = s * y + c * z
    return V, F


def radial_plate(poly_xr, thick, ang):
    """A flat plate in the (x, r) plane, `thick` wide, turned to angle `ang` about the x axis."""
    V, F = prism([(x, r) for x, r in poly_xr], 'y', -thick / 2, thick / 2)   # lies in +z
    return rot_x((V, F), ang - math.pi / 2)


def section(cl_u, cl_x, half):
    du, dx = np.gradient(cl_u), np.gradient(cl_x)
    L = np.hypot(du, dx); nu, nx = -dx / L, du / L
    m = len(cl_u) - 1
    lu = np.concatenate([cl_u + half*nu, (cl_u - half*nu)[m:0:-1]])
    lx = np.concatenate([cl_x + half*nx, (cl_x - half*nx)[m:0:-1]])
    return lu, lx


def loft(secs, m):
    N = 2 * m + 1
    V = np.concatenate([np.stack([lx, r*np.cos(th0 + lu/r), r*np.sin(th0 + lu/r)], 1)
                        for (r, th0, lu, lx) in secs])
    K = len(secs); F = []
    for k in range(K - 1):
        F += [(k*N+j, k*N+(j+1) % N, (k+1)*N+(j+1) % N, (k+1)*N+j) for j in range(N)]
    def cap(k, rev):
        o = k * N
        fs = [(o, o+1, o+2*m)] + [(o+i, o+i+1, o+2*m-i, o+2*m+1-i) for i in range(1, m)]
        return [f[::-1] for f in fs] if rev else fs
    return V, F + cap(0, False) + cap(K - 1, True)


def ring_loft(rings):
    """Closed solid through a list of (N,3) rings, end caps fanned to their centres."""
    K, N = len(rings), len(rings[0])
    V = np.concatenate(rings + [rings[0].mean(0, keepdims=True), rings[-1].mean(0, keepdims=True)])
    F = []
    for k in range(K - 1):
        F += [(k*N+j, k*N+(j+1) % N, (k+1)*N+(j+1) % N, (k+1)*N+j) for j in range(N)]
    a, b = K * N, K * N + 1
    F += [(a, (j+1) % N, j) for j in range(N)]
    F += [(b, (K-1)*N+j, (K-1)*N+(j+1) % N) for j in range(N)]
    return V, F


def merge(*parts):
    Vs, Fs, off = [], [], 0
    for V, F in parts:
        Vs.append(np.asarray(V, float)); Fs += [tuple(i + off for i in f) for f in F]; off += len(V)
    return np.concatenate(Vs), Fs


def mk(name, VF, link=True):
    V, F = VF
    me = bpy.data.meshes.new(name)
    me.from_pydata([tuple(map(float, v)) for v in V], [], [tuple(f) for f in F])
    me.validate(); me.update()
    bm = bmesh.new(); bm.from_mesh(me)
    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-5)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bmesh.ops.triangulate(bm, faces=bm.faces)
    bm.to_mesh(me); bm.free()
    ob = bpy.data.objects.new(name, me)
    if link:
        bpy.context.collection.objects.link(ob)
    return ob


def boolean(a, b, op):
    for solver in ('MANIFOLD', 'EXACT'):
        mod = a.modifiers.new('b', 'BOOLEAN'); mod.operation = op; mod.object = b
        try:
            mod.solver = solver
        except TypeError:
            a.modifiers.remove(mod); continue
        dg = bpy.context.evaluated_depsgraph_get()
        me = bpy.data.meshes.new_from_object(a.evaluated_get(dg))
        a.modifiers.remove(mod)
        if len(me.polygons) > 0:
            old = a.data; a.data = me; bpy.data.meshes.remove(old); break
        bpy.data.meshes.remove(me)
    bpy.data.objects.remove(b, do_unlink=True)
    return a


def union_all(name, parts):
    ob = mk(name, parts[0])
    for p in parts[1:]:
        boolean(ob, mk('u', p), 'UNION')
    return ob


def cut_all(ob, cuts):
    for c in cuts:
        boolean(ob, mk('c', c), 'DIFFERENCE')
    return ob


def check(ob):
    bm = bmesh.new(); bm.from_mesh(ob.data)
    bad = sum(1 for e in bm.edges if not e.is_manifold)
    vol = bm.calc_volume(signed=False)
    bb = np.array([v.co[:] for v in bm.verts]); bm.free()
    return bad, vol / 1000.0, bb.min(0), bb.max(0)


def mirror_y(src, name):
    me = src.data.copy(); me.transform(Matrix.Scale(-1, 4, (0, 1, 0)))
    bm = bmesh.new(); bm.from_mesh(me); bmesh.ops.reverse_faces(bm, faces=bm.faces)
    bm.to_mesh(me); bm.free()
    ob = bpy.data.objects.new(name, me); bpy.context.collection.objects.link(ob)
    return ob


def export_stl(ob, path):
    bpy.ops.object.select_all(action='DESELECT')
    ob.select_set(True); bpy.context.view_layer.objects.active = ob
    bpy.ops.wm.stl_export(filepath=path, export_selected_objects=True, global_scale=1.0,
                          ascii_format=False, apply_modifiers=True)
