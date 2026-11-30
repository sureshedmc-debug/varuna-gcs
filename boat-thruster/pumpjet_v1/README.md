# VARUNA boat thruster: 3D-printed pump-jet for a 2212 motor

An original pump-jet thruster (a ducted rotor followed by fixed stator vanes and an exhaust cone, the same layout modern submarines use) sized for the gold **A2212 2400 KV** outrunner. The real submarine propeller and pump-jet designs are classified, so this one follows published marine-propulsor practice:
- a Kaplan-style rotor with wide tips, inside a close-fitting duct
- a 5-blade rotor with 7 stator vanes, so no two blades line up at the same moment (less vibration and noise)
- skewed blades, which are smoother and shed weeds and plastic bags better than straight blades

![cutaway](preview_cutaway.png)

## Files

| File | What it is | Print |
|---|---|---|
| `thruster_duct.stl` | Duct, inlet, nose cone, motor plate, 3 struts, mounting pylon | Inlet face (flat ring + nose tip) down, no supports |
| `thruster_rotor_RH.stl` / `_LH.stl` | 44 mm 5-blade rotor, collet recess and M5 nylock trap | Hub axis vertical, tree supports, or resin |
| `thruster_stator_RH.stl` / `_LH.stl` | Stator sleeve, 7 vanes, exhaust cone | Flat front face down, no supports |
| `make_thruster.py` | Blender script that builds everything (change sizes here) | |

**RH and LH:** for two thrusters, print one RH set (rotor + stator) and one LH set, so the two rotors spin in opposite directions and the boat doesn't get pushed sideways by their twist. The duct is the same for both.

Rebuild after changing any size:
```
"C:\Program Files\Blender Foundation\Blender 5.2\blender.exe" -b --factory-startup --python make_thruster.py -- .
```

## Measure your motor first
These are set for a typical A2212 at the top of `make_thruster.py`. Check them with calipers and change them if your motor differs:
- `CAN_R` 14.0 (28 mm can)
- `MOTOR_LEN` 30.0 (from the base face to the front of the can)
- `SCREW_R` 8.0 / 9.5 (the 16 mm and 19 mm M3 hole pairs on the base)
- `COLLET_D` 10.5 and `COLLET_LEN` 9.0 (the prop adapter body before the M5 thread)

The 4 motor holes are printed on the 45° diagonals. Turn the motor to match them.

## Print settings
- **Material:** PETG or ASA (water-safe). Not PLA: it softens in sun and slowly absorbs water.
- **Rotor:** 100% infill, 0.12 mm layers. A resin print in a tough resin is even better.
- **Duct and stator:** 4 walls, 40% infill, 0.2 mm layers, brim on the duct.
- **After printing:** sand the rotor blades smooth. Balance the rotor on the shaft (sand the heavy blade) before running it.

## Parts you need
- 4 × M3 x 10 stainless screws for the motor (check they won't reach the windings: about 4 mm into the motor base)
- 1 × M5 nylock nut for the rotor
- 2 × M4 heat-set inserts in the pylon, for bolting it to the boat
- Epoxy, to fix the stator insert and to seal the wire channel

## Assembly
1. Push the three motor wires through the wire channel: in at the motor bay, out at the pylon top.
2. Slide the motor in from the **exit end** and bolt it to the plate through the counterbored holes in the nose cone.
3. Fit the collet adapter, the rotor (with the nut in its hex trap) and tighten. Spin it by hand: the blade tips must not touch the duct (0.75 mm gap).
4. Push the stator insert in from the exit end until it stops on the shoulder, then glue it with a few dots of epoxy.
5. Fill the wire channel at the pylon top with epoxy, or use a small cable gland where it goes through the hull.
6. Mount the pylon under the hull with 2 × M4 bolts into the heat-set inserts.

**Flow direction:** water goes in at the nose and out past the cone, pushing the boat towards the nose. The RH rotor must turn **clockwise seen from behind (looking at the exit cone)**. If the thrust comes out reversed, swap any two motor wires or flip the direction in the ESC.

## Important: the 2400 KV motor is very fast for water
Water is about 800 times denser than air. On 3S at full throttle this rotor would pull far more current than a 2212 can take. Limit it:
- **ArduRover:** set `MOT_THR_MAX` to about 40 (percent) to start.
- **ESC:** use a **reversible (bidirectional)** ESC of 30 A or more.
- **Test on the bench:** put the boat in water tied to a luggage scale, with a wattmeter in the battery line. Raise `MOT_THR_MAX` in steps while the motor stays below about 18 A and is only warm to the touch.

Estimated performance (paper estimates; measure yours):

| Battery current (3S) | Motor current | Thrust per thruster |
|---|---|---|
| about 3 A | about 12 A | about 0.9 kgf |
| about 7 A | about 18 A | about 1.4 kgf |

That is roughly 20–25 g of thrust per watt, against about 8–10 g per watt for an air propeller.

## Running a motor in river water
An outrunner like the 2212 runs fine wet: the water cools it. To keep it working:
- Before first use, coat the windings with epoxy, conformal coating or nail varnish.
- After each run, rinse it in clean water and dry it.
- When the bearings start to grind, replace them with stainless ones (same size).

## Not tested yet
The model is checked in Blender (every part is a closed, watertight solid; fits and clearances are from the motor sizes above), but it has not been printed or run in water yet. Do the bench test above before trusting the numbers.

Design: VARUNA AI (Aditya Gautam & Samar Garg).
