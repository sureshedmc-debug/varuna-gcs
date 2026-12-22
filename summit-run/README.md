# Summit Run

A mountain-road driving game for the browser with a 911 GT3 RS (992) modelled in Blender. Three.js r180 and WebGL2, plain ES modules, no build step. An unofficial fan project, not affiliated with Porsche.

## Run it

The page loads modules, so serve the folder over HTTP:

    python3 -m http.server 8000      # then open http://localhost:8000

For one file that opens by double-click and works offline:

    node tools/single.mjs            # writes dist/summit-run.html (5.6 MB)

## Controls

| Action | Keyboard | Gamepad | Touch |
|---|---|---|---|
| Accelerate | W / ↑ | RT | Gas (press higher for more) |
| Brake, then reverse | S / ↓ | LT | Brake |
| Steer | A D / ← → | Left stick | Drag on the left side |
| Handbrake | Space | A | Handbrake |
| Camera | C | Y | Camera |
| Look back | B | Right stick press | |
| Recover to the road | R | X | Recover |
| DRS | F | B | DRS |
| Automatic or manual | M | | |
| Shift down, up | Q, E | LB, RB | |
| Lights | L | | |
| Photo mode | P | | Pause menu |
| Pause | Esc | Menu | Pause |
| Diagnostics | F3 | | Settings |

## Graphics

Settings > Quality. Auto picks a tier from the device, lowers resolution first when frames run long, then the tier. `?q=low|medium|high|ultra|auto` overrides it when self-hosting.

| Tier | Max pixel ratio | Antialiasing | Shadow map | Detailed trees | Grass | Bloom | Sun rays |
|---|---|---|---|---|---|---|---|
| Low | 1 | none | baked only | 34 m | 32 m | no | no |
| Medium | 1.25 | 2x | 1024 | 56 m | 58 m | yes | no |
| High | 1.5 | 4x | 2048 | 80 m | 92 m | yes | yes |
| Ultra | 2 | 4x | 4096 | 100 m | 130 m | yes | yes |

## Layout

- `src/vehicle.js` physics (120 Hz), `src/track.js` road, terrain and barriers, `src/world.js` scenery, `src/car.js` car model, `src/main.js` game loop. The rest are named for what they do.
- `assets/car.js` the car: quantised, two levels of detail, baked ambient occlusion.
- `blender/` the scripts that build it. They need the `bpy` Python module:

      python blender/build_car.py --out OUT
      python blender/export_car.py --out OUT assets/car.js

- `vendor/` Three.js (MIT) and Barlow (OFL), with their licences.

## Tests

    node tests/physics.mjs
    node tests/track.mjs
    node tests/browser.mjs A         # A to F; needs Playwright and a server, see the file
    node tests/sandbox.mjs           # sandboxed frame with a strict content policy

Results and known limitations are in [REPORT.md](REPORT.md).
