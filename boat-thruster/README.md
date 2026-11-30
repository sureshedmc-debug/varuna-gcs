# VARUNA navy thruster (gold A2212 2400 KV)

Shaft-drive ducted thruster built the way the Skill Make video one works ("DIY Submarine
with ILLEGAL Propeller", 680 g thrust against 290 g and 580 g for open props):

- **Motor stays outside the duct.** An M5 rod carries the power to the prop.
- **Many-blade rotor.** 15 flat blades, wide at the tip, sit in a short duct with a 1 mm tip gap.
- **Front spider.** It has 8 spokes and a 625ZZ bearing in the middle.
- **Tapered nozzle.** It has 8 straight vanes that straighten the swirling water, and a second 625ZZ bearing.

This is a redraw sized for the 2212 motor, not a copy of the video's files. On top there is a spine. It carries the motor pod and bolts under a hull.

The first pump-jet design (motor inside the duct) is kept in `pumpjet_v1/`.

**Not printed or tested in water yet.**

## Files

| File | What |
|---|---|
| `navy_duct_spine.stl` | Duct (64 mm bore) and top spine with the hull mount |
| `navy_spider.stl` | Front spider, holds the front 625ZZ |
| `navy_rotor_RH.stl` / `navy_rotor_LH.stl` | 15-blade rotor. **RH goes on the right thruster, LH on the left**, so the twist cancels out. |
| `navy_nozzle.stl` | Tapered nozzle: 8 vanes, rear 625ZZ seat |
| `navy_motor_pod.stl` | Motor plate (16/19 mm M3 holes) that hangs under the spine |
| `boat_thruster_viewer.html` | **3D boat + both thrusters.** Open it in Chrome or Edge. It has an Explode slider, 11 install steps (Prev/Next), hover names and X-ray. |
| `navy_preview_*.png` | Renders |
| `build_report.txt` | Size and volume of each part. All are watertight (0 non-manifold edges). |

To rebuild after changing sizes in `navy_design.py`:

```
blender -b --factory-startup --python make_navy_thruster.py -- .
blender -b --factory-startup --python build_boat_viewer.py
```

The second command rebuilds the viewer. It needs `node_modules/three` in the repo.

## Hardware for each thruster

- A2212 2400 KV motor with its prop adapter (M5 thread)
- M5 coupling nut, 20 mm long
- M5 stainless threaded rod, cut to 95 mm
- 2x 625ZZ bearings (5x16x5). Stainless 625 bearings last longer in river water.
- 3x M5 nuts and 2 washers
- 4x M3x8 (motor), 2x M3x8 + 2 M3 heat-set inserts (pod), 2x M4x16 + 2 M4 heat-set inserts in the hull
- Blue threadlocker, epoxy or CA glue

## Print

- PETG or ASA, 0.2 mm layers, 4 walls.
- Rotor at 100% infill.
- Print the duct standing on its front face, and the nozzle on its wide end.
- The rotor needs a little support under the hub only.
- Check that the rotor spins freely in the duct before gluing anything.

## Install

Follow steps 7–11 in the viewer:

1. Motor goes on the pod, and the pod goes on the spine.
2. Bearings go into the spider and nozzle, and the spider is glued into the duct.
3. Put on the coupler, then pass the rod through the spider bearing.
4. Thrust nut, then rotor, then lock nut.
5. Nozzle and rear nut.
6. Bolt the thruster under the hull with the motor towards the bow.

Water is pushed out of the nozzle, so the boat moves towards the motor end.

## Throttle

The 2400 KV motor is far too fast for water. The 62 mm rotor has a lot of blade area, so:

- Use reversible ESCs of 30 A or more.
- Start with `MOT_THR_MAX` around 35%.
- Raise it slowly while watching battery current with a wattmeter.
