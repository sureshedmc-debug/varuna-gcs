# VARUNA direct-mount thruster prop

The same 15-blade, 62 mm flat-blade prop as the video / navy thruster, with a short hub
that goes **straight on the gold 2212 motor**. No coupler, no rod, no bearings.
Not printed or water-tested yet.

| File | Use it when your motor has... | Hole |
|---|---|---|
| `direct_prop_M5_RH.stl` / `_LH.stl` | the M5 prop adapter (collet) that came with the motor, or an M5 threaded shaft | 5.2 mm |
| `direct_prop_3mm_RH.stl` / `_LH.stl` | only a bare 3.17 mm shaft (no adapter) | 3.1 mm, press fit + epoxy |

Two thrusters: print one RH (right side) and one LH (left side) so they spin opposite.

## Print
- PETG or ASA, 0.2 mm layers, **100% infill**, 4 walls.
- Lay it flat on the motor-side face (the hub's flat face). No supports needed.
- Clean the hole with a 5 mm drill bit (M5) or 3 mm drill bit (3 mm version), by hand.

## Install
- **M5:** slide the prop on the adapter thread, flat face against the adapter, then the motor's
  own washer + nut. Tighten firmly, a drop of blue threadlocker on the nut.
- **3 mm:** push it on the shaft until flush, with a little 2-part epoxy. Let it cure 24 h.
- Test in a bucket at low throttle. The prop must push water **away from the motor**.
  If it pulls instead, swap any two of the three motor wires (or use the other hand prop).

The motor is held by the fold-up transom mount in `../transom_mount/`.

## Notes
- The motor is now under water. Brushless outrunners survive fresh water, but rinse with
  clean water after every run, dry it, and put a drop of light oil on the bearings.
- Keep the throttle cap (MOT_THR_MAX about 35%): 2400 KV is very fast for water.
- Rebuild: `blender -b --factory-startup --python ../make_direct_prop.py`
