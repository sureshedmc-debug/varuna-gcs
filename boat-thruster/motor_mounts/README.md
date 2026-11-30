# VARUNA motor mounts for the back wall (A2212 + direct-mount prop)

Two different designs. Both use a **store-bought 20 mm tube** for the leg (PVC electrical conduit
or 20 mm aluminium tube, 1.5 mm wall) and the same printed **motor pod**. The tube carries the
long bending load; the printed parts only take short, low-stress loads.
Not printed or water-tested yet.

| | A - Kick-up clamp | B - Slide-in sleeve |
|---|---|---|
| Holes in the boat | **none** (clamps over the wall top) | 4 bolts through the back wall |
| If the motor hits a stick / the bottom | **swings up**, nothing breaks | load goes into the sleeve (strong, but no give) |
| Remove for transport | undo 1 thumb screw, lift off | loosen nothing, **lift the leg out** |
| Fold / raise | swings up on its pivot | slide up, clamp the collar higher |
| Reverse thrust | put in the M4 lock pin | works as is |
| Motor depth | set by tube length | **adjustable** with the collar |

## Physics (one motor, max thrust about 6.7 N = 680 g from the video)
Boat: 600 x 400 mm, about 2 kg, floats about 15 mm deep. Motor shaft 65 mm under water,
50 mm below the hull bottom.
- **Prop depth:** the top of the prop is 34 mm under water. That is more than half the prop
  diameter (31 mm), so it won't suck air from the surface (ventilation).
- **Clean water flow:** the prop sits about 1.3 x its diameter behind the wall and below the
  hull, in clean water.
- **Thrust line:** close to the hull bottom, so the boat doesn't pitch much (about 0.4 N·m bow-up).
- **A, kick-up clamp:**
  - Thrust is 152 mm below the pivot, giving a moment of 1.0 N·m.
  - Forward thrust swings the leg *forward*. The leg-top socket then presses flat against the
    bracket's 42 mm-tall stop face. That is about 24 N of contact force, so the pins only carry
    about 17 N.
  - Gravity (about 100 g of motor, pod and tube) holds the leg down.
  - When something hits the motor from the front, the leg swings back and up instead of
    breaking.
- **B, slide-in sleeve:**
  - The tube passes through two collars 73 mm apart.
  - The 0.65 N·m moment becomes a couple: about 16 N on the lower collar and 9 N on the upper.
- **Tube:** 20 x 1.5 mm. Bending stress is about 1.6 MPa, against about 45 MPa for PVC and
  150 MPa for aluminium. That is a safety factor of 28 or more.
- **Foam wall:** the loads are spread over plates of 2000 mm² or more, about 0.01 MPa. EPS
  foam takes about 0.1 MPa.
- **Twisting:** the motor's torque is stopped by an M3 pin through the tube (A) or by the
  collar key (B), so the motor always points straight back.

## Files (print 2 of each for 2 motors)
| File | Design | Print |
|---|---|---|
| `motor_pod.stl` | A and B | As shown (socket up), supports under the round body. 60% infill |
| `A_clamp_bracket.stl` | A | **On its side**, so the C shape lies in every layer (strongest). Supports under the ears |
| `A_clamp_pad.stl` | A | Flat |
| `A_leg_top.stl` | A | Socket opening down, no supports |
| `B_sleeve.stl` | B | Standing up as shown, small supports under the top collar |
| `B_backplate.stl` | B | Flat |
| `B_depth_collar.stl` | B | Upside down (key tab up), no supports |

All parts: PETG or ASA, 0.2 mm layers, 4 walls, 40% infill unless noted.

## Hardware per motor
- **A:**
  - 20 mm tube cut to **114 mm**
  - M6 x 40 bolt + nyloc nut (pivot)
  - M6 x 35 bolt + M6 nut (thumb screw; the nut sits in the hex pocket)
  - M4 x 40 bolt + wing nut (reverse lock, optional)
  - 2 x M3 x 30 screws + nuts (through socket and tube; drill the tube 3 mm)
  - 4 x M3 x 8 motor screws
- **B:**
  - 20 mm tube **200 mm** long (trim after setting the depth)
  - 4 x M5 x 60 bolts + washers + nuts (through the 40 mm foam)
  - M4 x 25 bolt + nut (collar clamp)
  - M3 x 30 + nut (pod)
  - 4 x M3 x 8 motor screws

## Assembly
1. **Motor to pod:** put the screwdriver through the 4 holes in the pod's nose and screw the
   motor's base to the pod's back face. The can points back.
2. Then fit the collet adapter, the prop (RH on the right, LH on the left), washer and nut.
3. **Wires:**
   - Push the motor wires into the hole above the motor and up through the tube.
   - **A:** the wires come out of the hole in the back of the leg top.
   - **B:** the wires come out of the top of the tube.
4. **Tube:** push it into the pod and drill 3 mm through the pin hole. Put the M3 pin in.
   Do the same at the leg top for A.
5. **Fit A:**
   - Hang the clamp over the back wall, about 120 mm left or right of the centre.
   - Tighten the thumb screw onto the pad on the inside.
   - Put the pivot bolt through the ears and the leg top.
6. **Fit B:**
   - Bolt the sleeve outside and the backplate inside.
   - Drop the tube in from the top.
   - Set the depth, sit the collar's key in the notch, and tighten the M4.

Rebuild: `blender -b --factory-startup --python ../make_motor_mounts.py`
