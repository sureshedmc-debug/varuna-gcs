# Ember Pass

A mountain-road driving game for the browser with a 911 GT3 RS (992) modelled in Blender. Three.js r180 and WebGL2, plain ES modules, no build step. An unofficial fan project, not affiliated with Porsche.

## Run it

The page loads modules, so serve the folder over HTTP:

    python3 -m http.server 8000      # then open http://localhost:8000

For one file that opens by double-click and works offline:

    node tools/single.mjs            # writes dist/ember-pass.html (8.5 MB)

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

| Tier | Max pixel ratio | Antialiasing | Shadow map | Detailed trees | Undergrowth | Live reflections | Contact shading | Motion blur |
|---|---|---|---|---|---|---|---|---|
| Low | 1 | none | baked only | 23 m | 38 m | sky only | no | no |
| Medium | 1.25 | 2x | 1024 | 42 m | 70 m | yes, short range | no | yes |
| High | 1.5 | 4x | 2048 | 76 m | 125 m | yes | yes | yes |
| Ultra | 2 | 4x | 4096 | 98 m | 180 m | yes, long range | yes | yes |

Live reflections are screen-space reflections on the road, puddles and lake, plus a small cube map around the car that is redrawn one face at a time for the paint, glass and chrome. "Reduced motion" turns motion blur off.

## Hosting

- **Site:** Vercel project `ember-pass`, https://ember-pass-beta.vercel.app. It is separate from the VARUNA project. Settings are in `vercel.json`; only the game files are served. The project is not linked to Git, so a push does not update it.
- **Online times:** `backend/` is a small Node and Postgres service for Render, with its own Blueprint in `backend/render.yaml`. It is **not deployed yet**. The game hides everything online until `API` in `src/online.js` is set to its address.
- Run times come from the player's browser. The server rejects impossible ones, but it cannot prove that a run is real.
- To test the service: `cd backend && npm ci && TEST_DATABASE_URL=postgres://... npm test`, with an empty throwaway database.

## Apps

Both apps wrap the same game files without changing them, and work offline.

- **Windows** (`desktop/`, Electron): `npm install`, then `npm run build` writes `release/EmberPass-Setup-<version>.exe`. Needs `makensis` (NSIS 3). It installs for the current user, without administrator rights. F11 or Alt+Enter switches full screen. `node test.mjs` checks the app.
- **Android 10 or newer** (`phone/`): `KEYSTORE=<key> ./build.sh` writes `release/EmberPass-<version>.apk`. `node test.mjs` checks the page side only, not Android itself.
- The signing key is not in the repository. Updates to the Android app must be signed with the same key.
- Do not attach these files to this repository's latest release: the VARUNA site takes its downloads from there.

## Layout

- `src/vehicle.js` physics (120 Hz), `src/track.js` road, terrain and barriers, `src/world.js` road, terrain and buildings, `src/nature.js` trees, undergrowth and boulders, `src/gfx.js` sky, haze, reflections and final image, `src/car.js` car model, `src/main.js` game loop. The rest are named for what they do.
- `assets/car.js` the car: quantised, two levels of detail, baked ambient occlusion.
- `blender/` the scripts that build it. They need the `bpy` Python module:

      python blender/build_car.py --out OUT
      python blender/export_car.py --out OUT assets/car.js

- `assets/*.webp` and `assets/rocks.js` scanned materials, plants and boulders. Sources and licences are in `assets/CREDITS.txt`.
- `tools/assets/` the scripts that made them. They expect the downloads in a `work/` folder: `phget.py` fetches, `plants.py`, `cells.py` and `rocks.py` need `bpy`, `leaf.py`, `ground.py`, `grade.py` and `skypv.py` write the images.
- `vendor/` Three.js (MIT) and Barlow (OFL), with their licences.

## Tests

    node tests/physics.mjs
    node tests/track.mjs
    node tests/browser.mjs A         # A to F; needs Playwright and a server, see the file
    node tests/sandbox.mjs           # sandboxed frame with a strict content policy

Results and known limitations are in [REPORT.md](REPORT.md).
