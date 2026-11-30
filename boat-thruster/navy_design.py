"""
VARUNA "navy" shaft-drive ducted thruster for the gold A2212 2400 KV motor.

Built the way the Skill Make video thruster works (many flat blades in a short duct, a
shaft through two bearings, a spoked front spider and a tapered nozzle with straight
vanes), redrawn from scratch and sized for the 2212, with a top spine that carries the
motor pod and bolts under the boat hull.

x runs along the shaft from the front of the motor plate (x = 0) to the nozzle exit;
water enters past the motor and leaves through the nozzle, so the thruster pushes towards
the motor. z is up (the spine). Sizes in millimetres.
"""
import math
import numpy as np
from meshlib import (revolve_loop, prism, box, circle, cyl_x, radial_plate, section, loft,
                     merge, union_all, cut_all)

# ---------- motor (measure yours) ----------
CAN_R = 14.0
MOTOR_LEN = 30.0            # base face to the front of the can
SCREW_R = (8.0, 9.5)        # 16 mm and 19 mm M3 hole pairs on the base
COLLET_LEN = 9.0            # prop-adapter body before its M5 thread
THREAD_LEN = 10.0           # prop-adapter M5 thread length

# ---------- layout ----------
X_CAN = 4.0 + MOTOR_LEN                     # 34
X_THREAD = X_CAN + COLLET_LEN               # 43
COUPLER = (X_THREAD, X_THREAD + 20.0)       # M5 coupling nut, 20 mm
ROD = (X_THREAD + THREAD_LEN, 148.0)        # M5 stainless threaded rod (cut to 95 mm)
R_DUCT, R_DUCT_OUT = 32.0, 34.5             # 64 mm bore, 69 mm outside
R_TIP = 31.0                                # 62 mm rotor, 1 mm tip gap
BEARING_R = 8.05                            # 625ZZ: 5 x 16 x 5 mm
N_BLADES = 15
PITCH = 62.0                                # P/D 1.0: tip angle 18 deg, root 46 deg
N_SPOKES = 8
N_VANES = 8
SPINE_TOP = 46.0


def duct_spine():
    duct = [(75, 32.6), (79, 32.6), (79, R_DUCT), (112, R_DUCT), (112, 33.4), (108, 33.4),
            (108, R_DUCT_OUT), (75, R_DUCT_OUT)]
    spine = [(0, 30), (70, 30), (74, 33.5), (106, 33.5), (107, 35.3), (112, 35.3),
             (112, SPINE_TOP), (0, SPINE_TOP)]
    ob = union_all('duct_spine', [revolve_loop(duct), prism(spine, 'y', -7, 7)])
    return cut_all(ob, [
        prism(circle(2.8, 20, 0, 40), 'z', SPINE_TOP - 9, SPINE_TOP + 1),   # M4 heat-set (hull)
        prism(circle(2.8, 90, 0, 40), 'z', SPINE_TOP - 9, SPINE_TOP + 1),
        prism(circle(2.0, 11, 3.5, 32), 'z', 29, 38),                       # M3 heat-set (motor pod)
        prism(circle(2.0, 11, -3.5, 32), 'z', 29, 38),
    ])


def spider():
    parts = [revolve_loop([(75, 29.6), (79, 29.6), (79, 32.45), (75, 32.45)]),
             revolve_loop([(75, 3.5), (77, 3.5), (77, BEARING_R), (82, BEARING_R), (82, 11), (75, 11)], 96)]
    for k in range(N_SPOKES):
        parts.append(radial_plate([(75, 10.5), (79, 10.5), (79, 30.0), (75, 30.0)], 2.6,
                                  math.pi / 2 + 2 * math.pi * k / N_SPOKES))
    return union_all('spider', parts)


def rotor():
    m = 20
    t = 0.5 * (1 - np.cos(np.linspace(0, np.pi, m + 1)))
    blades = []
    for b in range(N_BLADES):
        secs = []
        for r in np.linspace(9.5, R_TIP, 18):
            q = (r - 9.5) / (R_TIP - 9.5)
            c = 9.0 + 5.0 * q                       # wider at the tip, like the video's blades
            thk = 1.8 - 0.3 * q                     # flat plates
            beta = math.atan(PITCH / (2 * math.pi * r))
            s = (t - 0.5) * c
            half = np.maximum(thk / 2 * np.minimum(1, np.minimum(np.sqrt(t / 0.05), np.sqrt((1 - t) / 0.05))), 0.2 * t)
            lu, lx = section(s * math.cos(beta), 94.0 + s * math.sin(beta), half)
            secs.append((r, 2 * math.pi * b / N_BLADES, lu, lx))
        blades.append(loft(secs, m))
    return union_all('rotor', [revolve_loop([(87, 2.6), (101, 2.6), (101, 10.0), (87, 10.0)], 96),
                               merge(*blades)])


def nozzle():
    parts = [revolve_loop([(108, 33.55), (112, 33.55), (112, R_DUCT), (142, 26.0), (142, 28.5),
                           (112, 35.0), (108, 35.0)]),
             revolve_loop([(108, 3.0), (137, 3.0), (137, BEARING_R), (142, BEARING_R), (142, 11), (108, 11)], 96)]
    for k in range(N_VANES):
        parts.append(radial_plate([(108, 10.5), (108, 31.8), (112, 31.8), (112, 32.6), (142, 26.6), (142, 10.5)],
                                  2.0, math.pi / 2 + math.pi / N_VANES + 2 * math.pi * k / N_VANES))
    return union_all('nozzle', parts)


def motor_pod():
    ob = union_all('motor_pod', [prism(circle(16, 0, 0, 96), 'x', 0, 4),
                                 box(0, 4, -5, 5, 12, 30), box(4, 8, -5, 5, 15.5, 30),
                                 box(0, 14, -7, 7, 26, 30)])
    cuts = [prism(circle(4.5, 0, 0, 40), 'x', -1, 5)]
    for i, a in enumerate((45, 135, 225, 315)):
        r = SCREW_R[i % 2]
        cuts.append(prism(circle(1.65, r * math.cos(math.radians(a)), r * math.sin(math.radians(a)), 32), 'x', -1, 5))
    cuts += [prism(circle(1.7, 11, 3.5, 32), 'z', 25, 31), prism(circle(1.7, 11, -3.5, 32), 'z', 25, 31)]
    return cut_all(ob, cuts)


def hexagon(af):
    return circle(af / math.sqrt(3), 0, 0, 6)


def ring_x(r0, r1, x0, x1, n=48):
    return revolve_loop([(x0, r0), (x1, r0), (x1, r1), (x0, r1)], n)


def screw_x(cy, cz, x0, x1, r=1.5, head=2.75, hlen=3.0):
    return merge(prism(circle(r, cy, cz, 16), 'x', x0, x1),
                 prism(circle(head, cy, cz, 20), 'x', x0 - hlen, x0))


def screw_z(cx, cy, z0, z1, r=1.5, head=2.75, hlen=3.0, head_top=False):
    hz = (z1, z1 + hlen) if head_top else (z0 - hlen, z0)
    return merge(prism(circle(r, cx, cy, 16), 'z', z0, z1), prism(circle(head, cx, cy, 20), 'z', *hz))


def hardware():
    """name -> (label, geometry, colour key, explode offset along/around the thruster)."""
    hw = {}
    hw['motor'] = ('A2212 2400 KV motor', merge(cyl_x(13.5, 4, 7, 64), cyl_x(CAN_R, 7, X_CAN, 64),
                                               cyl_x(4.6, X_CAN, X_THREAD, 32), cyl_x(2.5, X_THREAD, X_THREAD + THREAD_LEN, 24)), 'gold')
    hw['coupler'] = ('M5 coupling nut (20 mm)', prism(hexagon(8.0), 'x', *COUPLER), 'steel')
    hw['rod'] = ('M5 stainless threaded rod, 95 mm', cyl_x(2.5, *ROD, 24), 'steel')
    hw['bearing_f'] = ('Front bearing 625ZZ', ring_x(2.5, 8.0, 77, 82), 'chrome')
    hw['thrust_nut'] = ('Thrust nut + washer (M5)', merge(ring_x(2.7, 5.0, 82, 83, 32), prism(hexagon(8.0), 'x', 83, 87)), 'steel')
    hw['rotor_nut'] = ('Rotor lock nut (M5)', prism(hexagon(8.0), 'x', 101, 105), 'steel')
    hw['bearing_r'] = ('Rear bearing 625ZZ', ring_x(2.5, 8.0, 137, 142), 'chrome')
    hw['rear_nut'] = ('Rear nut + washer (M5)', merge(ring_x(2.7, 5.0, 142, 143, 32), prism(hexagon(8.0), 'x', 143, 147)), 'steel')
    ms = []
    for i, a in enumerate((45, 135, 225, 315)):
        r = SCREW_R[i % 2]
        ms.append(screw_x(r * math.cos(math.radians(a)), r * math.sin(math.radians(a)), 0, 8))
    hw['motor_screws'] = ('4 x M3x8 motor screws', merge(*ms), 'steel')
    hw['pod_screws'] = ('2 x M3x8 pod screws', merge(screw_z(11, 3.5, 26, 34), screw_z(11, -3.5, 26, 34)), 'steel')
    hw['hull_bolts'] = ('2 x M4x16 hull bolts', merge(screw_z(20, 0, SPINE_TOP - 9, SPINE_TOP + 7, 2.0, 3.5, 3, True),
                                                     screw_z(90, 0, SPINE_TOP - 9, SPINE_TOP + 7, 2.0, 3.5, 3, True)), 'steel')
    return hw


# printed parts: file name -> (label, builder, colour key)
PRINTED = {
    'navy_duct_spine': ('Duct + spine (printed)', duct_spine, 'black'),
    'navy_spider': ('Front spider (printed)', spider, 'black'),
    'navy_rotor': ('15-blade rotor (printed)', rotor, 'orange'),
    'navy_nozzle': ('Nozzle with 8 vanes (printed)', nozzle, 'black'),
    'navy_motor_pod': ('Motor pod (printed)', motor_pod, 'grey'),
}

# Exploded-view offsets in thruster coordinates (+x = towards the exit), in assembly order.
EXPLODE = {
    'navy_duct_spine': (0, 0, 0), 'navy_motor_pod': (-55, 0, 0), 'motor': (-100, 0, 0),
    'motor_screws': (-150, 0, 0), 'pod_screws': (-55, 0, -30), 'coupler': (-25, 0, 0),
    'navy_spider': (-30, 0, 0), 'bearing_f': (-50, 0, 0), 'thrust_nut': (25, 0, 0),
    'navy_rotor': (50, 0, 0), 'rotor_nut': (62, 0, 0), 'navy_nozzle': (110, 0, 0),
    'bearing_r': (140, 0, 0), 'rear_nut': (152, 0, 0), 'rod': (0, 0, -45), 'hull_bolts': (0, 0, 35),
}

COLOURS = {'black': (0.06, 0.07, 0.09), 'orange': (1.0, 0.36, 0.05), 'grey': (0.35, 0.38, 0.42),
           'gold': (0.86, 0.66, 0.16), 'steel': (0.72, 0.74, 0.77), 'chrome': (0.85, 0.87, 0.9)}
