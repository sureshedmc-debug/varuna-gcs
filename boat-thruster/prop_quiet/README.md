# VARUNA quiet prop: same push as prop_v2, much smoother and quieter

For the gold 2212 2200 KV motor in the **jet cowling** (`../simple_jet_mount/`): same 62 mm,
same 1.5 mm tip gap, same place on the motor as prop_v2. Not printed or water-tested yet.

| | prop_v2 | **prop_quiet** |
|---|---|---|
| Blades | 5 | **4, skewed back 30 deg** (submarine-style scimitar blades) |
| Pitch | 43 mm everywhere | **52 mm at mid-blade, eased off to 41 mm at the tip** |
| Sections | NACA 4-digit, 3 % camber | **NACA 16 + a=0.8 camber** (the ship-propeller sections) |

## Why it is quieter
- **4 blades vs the cowling's 6 nozzle vanes and 12 intake bars:** with an even blade count
  the blade passes never add up to a side-shaking force. With 5 blades and 6 vanes they do,
  once per blade pass, and the mount carries that hum into the hull.
- **Skew:** each blade slides past a bar or vane gradually instead of hitting it all at once.
- **Eased-off tips:** a weaker swirl in the 1.5 mm tip gap, the first place a prop in a
  cowling starts to hiss (cavitation).
- **Flat-pressure blade sections:** cavitation starts later.
- It turns about 5 % slower than prop_v2 for the same push.

## Push (blade-element model, 3S, standing still, one motor; calculated, not measured)
| | Old 15-blade | prop_v2 | **prop_quiet** |
|---|---|---|---|
| Push at 25 A | 8 N | 15 N | **15 N** |
| Current for 1 kgf (10 N) | 30 A | 17 A | **17 A** |
| RPM at 1 kgf | 2,400 | 2,700 | **2,560** |
| Throttle where the ESC hits 30 A | 25 % | 30 % | **30 %** |

## Print, balance, install
Same as `../prop_v2/README.md`:
- Resin is best. On a filament printer: PETG, 0.12 mm layers, 100 % infill, tree supports
  from the plate only.
- Balance on a screwdriver shaft.
- Fit it on the M5 adapter with a washer, the nut and blue threadlocker.
- In a bucket it must push water **out of the back** of the cowling. If it pulls, swap two
  motor wires.
- Print one RH and one LH.

## Quiet beyond the prop
- **Rubber washers** between the hinge and the transom, and between the pipe and the hinge:
  the hull acts like a loudspeaker for any vibration.
- **Balance** the prop: an out-of-balance prop hums at every turn.
- **Keep the cowling deep:** air sucked in makes the loudest noise, a slurp.
- **ESC whine:** if your ESC lets you set the PWM frequency (BLHeli_32 / AM32), use 24 kHz or
  more, which is above hearing.

Rebuild: `blender -b --factory-startup --python ../make_prop_quiet.py`
