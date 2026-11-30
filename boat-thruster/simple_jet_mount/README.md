# VARUNA simple jet mount: 1 jet print + PVC pipe + door hinge

The single-print motor holder and the jet cowling are now **one part**. It hangs on a PVC pipe
from a steel door hinge on the back wall and folds up, the same as `../simple_mount/`.
Not printed or water-tested yet.

| File | Print | What it is |
|---|---|---|
| `jet_holder_pipe20.stl` **or** `jet_holder_pipe25.stl` | 1 per motor (required) | Pipe socket + nose + motor seat + motor cover + 12 intake bars + cowling round the prop |
| `jet_nozzle_simple.stl` | 1 per motor (optional, recommended) | Straightening vanes, tail cone over the nut, chevron exit |

The nozzle has to be a separate print: with it fixed on, there would be no way to get the prop
onto the motor. The holder works on its own, as a ducted prop. Add the nozzle for the smoothest
jet and the full fighter-jet look.

## Shop parts per motor
- PVC pipe (20 or 25 mm outside diameter), **168 mm** long
- 75 mm (3") steel door hinge
- 2 x M5 x 50 countersunk bolts + nuts + big washers (hinge to the back wall)
- 2 x M5 x 35 countersunk bolts + wing nuts (pipe to the hinge)
- 1 x M3 x 30 bolt + nut (pipe into the holder)
- 4 x M3 x 8 screws (motor; the motor's own)
- 3 x M3 x 6 screws (nozzle, self-tapping)

## Smooth water, no splash
- **Intake:** the rounded intake lip and the cover over the spinning motor keep the water
  calm going in.
- **Tip gap:** the cowling sits 1.5 mm from the prop tips, which stops tip swirl.
- **Nozzle:** the vanes straighten the jet, and the tail cone removes the whirlpool behind the
  hub.
- **Depth:** the top of the cowling is 27 mm under water and the prop top 34 mm, so no air is
  sucked in.
- **Debris:** the 12 intake bars keep bottles and bags out.
- **Thrust:** pushes the pipe against the back wall (the stop). If the motor hits something, it
  swings up instead of breaking.

## Print
- **Material:** PETG or ASA, 0.2 mm, 4 walls, 40% infill.
- **Holder:** stand it on its **back end** (cowling ring down, nose up). Use **tree supports**
  for the motor cover and the pipe socket. The prop must spin freely in the cowling (1.5 mm gap).
- **Nozzle:** stand it on its front ring, with supports under the tail cone.

## Build (per motor)
1. **Wires:** lay the motor wires in the slot on top of the motor cover.
2. **Motor:** slide it into the holder **from the back**. Screw it on through the 4 holes in the
   nose.
3. **Wires out:** they go forward through the hole into the pipe socket, then up the pipe.
4. **Prop:** collet adapter, prop (RH right, LH left; it goes in through the back of the
   cowling), washer and nut.
5. **Nozzle:** push it on and fit the 3 small screws.
6. **Pipe:** push it into the holder. Drill 3 mm through the side hole and fit the M3 bolt.
7. **Hinge:**
   - Bolt it to the outside of the back wall, about 100 mm left or right of centre.
   - The pin goes about 20 mm below the wall top.
   - Bolt the pipe to the hinge with the wing nuts (holes 8 and 22 mm from the pipe top).
8. **Rub pad:** put one where the pipe touches the bottom edge of the back wall.

- **Fold:** lift the pipe up and back, and hold it with a strap.
- **Remove:** undo the 2 wing nuts.

Rebuild: `blender -b --factory-startup --python ../make_simple_jet_mount.py`
