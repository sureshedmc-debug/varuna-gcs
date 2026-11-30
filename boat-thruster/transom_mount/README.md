# VARUNA fold-up transom motor mount (A2212 + direct-mount prop)

Works like a small outboard: a bracket on the **back wall of the boat, above the water**, and a
leg that hangs down with the **motor and prop under water**. One lock pin to fold it up, one
hinge pin to take it off. Not printed or water-tested yet.

| File | Print (for 2 motors) | What it is |
|---|---|---|
| `transom_bracket.stl` | 2 | Bolts to the OUTSIDE of the back wall. Ears with hinge hole + 2 lock holes |
| `transom_backplate.stl` | 2 | Goes on the INSIDE of the foam wall so the bolts don't crush the foam |
| `motor_leg.stl` | 2 | Streamlined leg: knuckle at the top, A2212 motor plate at the bottom |

Use with `../direct_prop/direct_prop_M5_RH.stl` (right) and `_LH.stl` (left).

## Hardware (per motor)
- 4 x M5 x 60 bolts + 8 washers + 4 nuts: bracket + backplate through the 40 mm foam wall
- 2 x M5 x 35-40 bolts + wing nuts + washers: hinge pin and lock pin (no tools needed)
- 4 x M3 x 6-8 screws: motor to leg (the screws from the motor's cross mount)
- 2 small zip ties for the motor wires

## Print
- PETG or ASA, 0.2 mm, 4 walls, 40% infill (leg 60%).
- Bracket: flat on its back plate, ears up. No supports.
- Backplate: flat.
- Leg: lying on its side. Supports "touching build plate only" under the motor plate.

## Fit
1. Mark the bracket on the outside of the back wall, one per motor (about 120 mm left and right
   of the centre). The hinge pin should be about 9-10 cm above the water line, so the prop's top
   edge ends up 3 cm or more under water and below the hull bottom.
2. Drill 4 holes through the foam, put the backplate inside, bolt through.
3. Screw the motor to the bottom of the leg (motor base on the plate, can pointing back).
   Collet adapter, prop, washer, nut. Zip-tie the wires up the leg through the slots.
4. Slide the leg's knuckle between the ears, push the hinge pin through, wing nut on.
5. Put the lock pin through the **lower** hole: leg locked down, ready to run.

## Fold / remove
- **Fold:** pull the lock pin, swing the leg up and back (motor comes out of the water),
  put the lock pin in the **back** hole. Good for shallow water, launching and short carries.
- **Remove:** pull the hinge pin too. The leg + motor comes off in one piece; keep it in a box
  so the prop doesn't break. The bracket stays on the boat (small and flat).

## Notes
- The prop pushes water away from the motor, toward the back: thrust pushes the boat forward.
  If it pulls backward, swap any 2 of the 3 motor wires.
- Steering is by running the two motors at different speeds, same as before.
- Rinse the motor with clean water after each run and oil the bearings.
- Change `LEG` in `../make_transom_mount.py` if the motor sits too deep or too shallow, then rebuild:
  `blender -b --factory-startup --python ../make_transom_mount.py`
