# VARUNA jet-style thruster cover (A2212 + direct-mount prop + motor_pod)

Two printed parts turn the open motor and prop into a small "jet engine". Water goes in through
a smooth intake ring, through the prop, through straightening vanes, and out a fighter-jet
style chevron nozzle. Fits the `motor_pod` from `../motor_mounts/` (mount A or B).
Not printed or water-tested yet.

| File | What it is |
|---|---|
| `jet_front.stl` | Flange, motor cover, 12 intake bars and outer cowling around the prop |
| `jet_nozzle.stl` | Nozzle with 6 straightening vanes, tail cone and chevron exit |

The flange goes **between the pod and the motor**, so the motor's own 4 screws hold it on, and it
is always centred on the shaft. There are no extra brackets. Print 1 of each per motor. Both parts
work with the RH and LH props.

## Why it runs smooth (the physics)
| Feature | What it does |
|---|---|
| Rounded intake lip | Water turns into the duct without breaking away from the wall: smooth inflow, no bubbles |
| Duct, 1.5 mm tip gap | Stops the tip vortices, the main source of churned water and noise. Adds thrust at low speed (like a Kort nozzle) |
| Motor cover | The spinning gold can no longer stirs the water (less swirl and drag) |
| 6 straightening vanes | Take the spin out of the jet, so the water leaves straight instead of corkscrewing |
| Tail cone over the nut | No dead-water whirlpool behind the hub |
| Exit area 0.93 x prop area | Gentle squeeze keeps the flow attached, without losing thrust at boat speed |
| Outer taper 12 deg | Below about 15 deg, the outside flow stays attached: a clean wake |
| Chevron (petal) exit | Mixes the jet into the water gradually, as on real jet engines |
| 12 intake bars, ~13 mm apart | Keep bottles, bags and sticks out of the prop |

**No splashing:** splash happens when a prop near the surface sucks air in. The top of the cover is
27 mm under water and the prop top 34 mm, more than half the prop diameter. Keep that depth.

## Print (PETG or ASA, 0.2 mm, 4 walls, 40% infill)
- **jet_front:** stand it on its front face (flange and lip down). No supports; the bars bridge.
- **jet_nozzle:** stand it on its front ring. Supports "touching build plate" under the tail cone
  and vanes.
- **Check:** the prop must spin freely inside the duct (1.5 mm gap). If a tip rubs, sand the
  duct inside lightly.

## Assembly (per motor)
1. Thread the motor wires along the slot on top of the motor cover.
2. Put `jet_front` on the pod's back face (flange against the pod).
3. Slide the motor in **from the back** and line up the 4 holes.
4. Screw it from the pod nose with **4 x M3 x 10** (2 mm longer than before, because of the flange).
5. Wires: from the slot, forward into the wire hole on the pod, up the tube.
6. Collet adapter, prop (in through the back of the duct), washer and nut.
7. Push `jet_nozzle` onto the back of the cowling and fix it with **3 x M3 x 6** screws
   (self-tapping into the holes).

To change a prop, remove only the 3 nozzle screws.

## Notes
- The motor still runs wet. Rinse it with clean water after use and oil the bearings.
- Keep the throttle cap (about 35%). The duct makes a little more thrust, so start low.
- Rebuild: `blender -b --factory-startup --python ../make_jet_cover.py`
