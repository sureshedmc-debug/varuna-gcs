# VARUNA simple fold-up motor mount: 1 print + PVC pipe + door hinge

Per motor you print **one** part. Everything else comes from a hardware shop.
Not printed or water-tested yet.

| Part | Where from |
|---|---|
| `motor_holder_pipe20.stl` (20 mm pipe) **or** `motor_holder_pipe25.stl` (25 mm pipe) | **3D print** (the only print) |
| PVC pipe, 20 mm or 25 mm outside diameter, cut to **168 mm** | Electrical conduit or plumbing pipe |
| 75 mm (3") steel door hinge (butt hinge) | Hardware shop |
| 2 x M5 x 50 countersunk bolts + nuts + 2 big washers | Hinge to the back wall (through the 40 mm foam) |
| 2 x M5 x 35 countersunk bolts + **wing nuts** | Pipe to the hinge |
| 1 x M3 x 30 bolt + nut | Pipe into the holder |
| 4 x M3 x 8 screws | Motor to the holder (the motor's cross-mount screws) |

Measure your pipe. If it isn't 20 or 25 mm, change `PIPES` in `../make_simple_mount.py`
(one number) and rebuild.

## How it works
- The hinge pin is horizontal, near the top of the back wall. The pipe hangs from the hinge leaf.
- **Running:** the prop pushes water back, so the motor is pushed forward. The pipe presses flat
  against the back wall, which is the stop, so the hinge carries almost nothing.
- **Hits a stick or the bottom:** the pipe just swings up and back. Nothing breaks.
- **Fold:** lift the pipe up and back (motor out of the water). Hold it with a rubber band or
  velcro strap.
- **Remove:** undo the 2 wing nuts and the pipe, holder and motor come off in one piece. Only
  the flat hinge stays on the boat.
- **Reverse thrust:** this would lift the pipe. For reverse, put a rubber band from the pipe to a
  hook on the boat.

## Numbers (max thrust about 6.7 N)
- **Motor shaft:** 65 mm under water. The prop top is 34 mm under water, deep enough not to suck
  air, so it doesn't splash.
- **Pipe bending:** only about 0.35 N·m below the hull bottom, tiny for PVC.
- **Twisting:** the motor can't turn sideways. The 2 bolts lock the pipe to the hinge and the M3
  bolt locks the holder to the pipe.

## Build (per motor)
1. **Print** the holder standing as shown (socket up). PETG or ASA, 4 walls, 60% infill, supports
   under the round body.
2. **Motor:** screw it to the holder's back face. Put the screwdriver through the 4 holes in the
   nose. Then the collet adapter, prop (RH right, LH left), washer and nut.
3. **Wires:** push them into the hole above the motor, up the pipe and out the top.
4. **Holder to pipe:** push the pipe into the holder, drill 3 mm through the side hole, and put
   in the M3 bolt.
5. **Hinge:**
   - Bolt one leaf to the outside of the back wall, about 100 mm left or right of centre.
   - The pin goes at the top, about 20 mm below the wall top.
   - Use big washers inside so the foam isn't crushed.
6. **Pipe:** drill 2 x 5 mm holes through the top of the pipe (8 and 22 mm from its top end).
   Bolt it to the other leaf with the wing nuts.
7. **Rub pad:** stick a small piece of rubber or foam where the pipe touches the bottom edge of
   the back wall. The pipe should hang straight down.

Optional: the jet cover in `../jet_cover/` fits this holder too.
