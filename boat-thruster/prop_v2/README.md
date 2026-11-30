# VARUNA prop v2: more push per amp

A new prop for the same gold 2212 2200 KV motor and 30 A ESC. It fits the **jet cowling**
(`../simple_jet_mount/`) in place of the old 15-blade prop: same 62 mm, same 1.5 mm tip gap,
same place on the motor. Not printed or water-tested yet.

| | Old (`direct_prop`) | **New (`prop_v2`)** |
|---|---|---|
| Blades | 15 flat plates | **5 curved hydrofoil blades** (3 % camber, rounded nose, thin trailing edge) |
| Pitch | 62 mm (P/D 1.0) | **43 mm (P/D 0.70)**: easier to turn |
| Blade shape | narrow | wide Kaplan tips (made for a prop in a duct) |
| Weight | ~10 g | ~7 g |

## Why it helps
In water the old prop holds the 2200 KV motor to about 2,300–2,500 RPM, so most of the
current only heats the motor and the ESC. The new prop is easier to turn and its blades
are proper foils: the motor spins faster (about 3,700 RPM) and more of the same current
becomes push.

Estimates per motor, standing still, 3S (calculated, not measured):

| | Old prop | New prop |
|---|---|---|
| Push at 25 A motor current | about 9 N (0.9 kgf) | **about 13 N (1.3 kgf)** |
| Current for 9 N of push | about 25 A | **about 17 A** |
| At 20 % throttle | about 7.7 N, 22 A | about 8.4 N, **16 A** |
| Throttle where the ESC reaches 30 A | about 25 % | about 31 % (more usable stick) |

So about **50 % more push from the same current**, or the same push for about a third
less current. The real numbers depend on how well the printed blades come out: test it.

## Files
| File | Use it when your motor has... |
|---|---|
| `prop_v2_M5_RH.stl` / `_LH.stl` | the M5 prop adapter (collet). 6 mm clamping hub; the sleeve round it leaves room for the nut and an 8 mm socket, and the nut gets the full thread |
| `prop_v2_3mm_RH.stl` / `_LH.stl` | a bare 3.17 mm shaft: press fit + epoxy |

Print one RH and one LH (the two motors spin opposite ways).

## Print
- **Best:** resin (tough / ABS-like). Thin curved blades come out smooth and true.
- **FDM:** PETG, **0.12 mm layers**, 100 % infill, slow outer walls. Hub's flat face (the
  motor side) on the plate, **tree supports touching the build plate only** (the blades
  are twisted 13–36° and float 0.3 mm above the plate).
- Clean the hole with a 5 mm drill by hand (M5) or 3 mm (3 mm version).
- Sand the blade edges lightly: a sharp, clean **leading edge** and a thin trailing edge
  matter more than a shiny surface.
- **Balance it:** put it on a screwdriver shaft through the hole; if one blade always ends
  up at the bottom, sand a little off that blade's back. It spins about 1.5 x faster than
  the old prop, so an unbalanced prop shakes the motor bearings.

## Install
Same as the old prop: on the M5 adapter, washer, the motor's nut, a drop of blue threadlocker.

**Direction matters more now:** curved blades work badly backwards. In a bucket at low
throttle the prop must push water **away from the motor** (out of the back of the cowling).
If it pulls, swap any two of the three motor wires.

## Test it against the old prop
Boat tied to a luggage scale, watt meter on the battery, one motor at a time, 3S:
1. Old prop: 10 %, 15 %, 20 % throttle; write down kg and A at each step.
2. New prop: the same steps.
3. At the same watt-meter reading, the new prop should pull clearly more on the scale.
   Stop each test at about 7 A on the watt meter (that is already about 25–30 A in the motor).

Send me the numbers: they also go into the captain's simulator (its thrust is still a guess).

Rebuild: `blender -b --factory-startup --python ../make_prop_v2.py`
