# Test and performance report

Run on 22 December 2026 in a Linux container with headless Chromium and **software rendering (no GPU)**. Frame rate on real hardware has not been measured.

## Totals

Physics 33/33, track 38/38, browser 55/55, sandboxed frame 3/3.

## The 30 tests

| # | Test | Result | Evidence |
|---|---|---|---|
| 01 | Acceleration | Pass | 0-100 in 3.21 s, 0-200 in 10.43 s |
| 02 | Maximum speed | Pass | 294.8 km/h (accepted band 290-302) |
| 03 | Emergency braking | Pass | 100-0 in 28.8 m, 200-0 in 100.0 m |
| 04 | Steering response | Pass | Front wheels at 6° within 2 frames |
| 05 | Low-speed turning | Pass | 0.97 g at 40 km/h, 1.1° body slip |
| 06 | High-speed cornering | Pass | 1.34 g at 140, 1.47 g at 200 km/h |
| 07 | Countersteering | Pass | 18° handbrake drift held, then recovered to 0° |
| 08 | Reverse | Pass | 44.8 km/h after 3 s |
| 09 | Suspension | Pass | 25 mm squat, 35 mm dive |
| 10 | Guardrail | Pass | Never crosses the rail; keeps 86 of 90 km/h in an 8° scrape |
| 11 | Frontal crash | Pass | 250 km/h into each barrier type, none passed through |
| 12 | Tunnel | Pass | 90 and 250 km/h wall hits contained |
| 13 | Terrain | Pass | 71 road points and off-road, no sinking |
| 14 | Cameras | Pass | All 5 views; 0 bad frames in a lap |
| 15 | Cockpit | Pass | Live display, steering wheel, interior mirror |
| 16 | Multi-touch | Pass | Emulated touch, 3 fingers |
| 17 | Steer and accelerate together | Pass | Emulated touch |
| 18 | Restart | Pass | Clock resets, ghost appears |
| 19 | Full road | Pass | Scripted driver, 126.0 s for 4,287 m |
| 20 | Time trial | Pass | 8 checkpoints; downhill 70.2 s |
| 21 | Refresh | Pass | Record and ghost survive |
| 22 | Resize | Pass | |
| 23 | Orientation | Pass | Emulated phone |
| 24 | Memory | Pass | 0 GPU objects left after 25 mode changes; 104 MB heap |
| 25 | Frame rate stability | **Partly** | Physics agrees across frame rates (0.19 m apart after 4 s). FPS not measured: no GPU |
| 26 | Missing asset | Pass | Message and working retry |
| 27 | Artifact loading | Pass | Stand-in for the host: sandboxed cross-origin frame, strict policy |
| 28 | Gamepad | Pass | Simulated pad, no physical one |
| 29 | Pause and resume | Pass | |
| 30 | Published version | **Partly** | All 47 hosted files match the tested files by SHA-256. Not played on claude.ai, which needs the owner's sign-in |

## Performance: target and measured

| | Target | Measured |
|---|---|---|
| Desktop frame rate | 60 FPS | Not measured |
| Low-end mobile frame rate | 30 FPS | Not measured |
| Initial download, compressed | under 8 MB | 4.3 MB |
| All runtime files, uncompressed | under 25 MB | 6.4 MB |
| Game logic per frame, High | | 0.3 ms median, 2.6 ms at the 99th percentile |
| Physics step | | 0.05 ms |

Worst of five sampled places:

| Tier | Draw calls | Triangles |
|---|---|---|
| Low | 229 | 403k |
| Medium | 328 | 905k |
| High | 328 | 1,254k |
| Ultra | 327 | 1,410k |

The second graphics version is heavier than the first on every tier: about 11 to 30% more triangles, plus reflections, contact shading and motion blur from Medium or High up. Auto lowers resolution and then the tier if frames run long.

F3 shows live FPS, frame time, draw calls and triangles on your own machine.

## Known limitations

- **Realism.** Ground, bark, leaves, plants, boulders and sky come from photographs and scans, but this is still a browser game, not photoreal. Tree crowns are built from flat leaf cards, which shows from close up. The look follows STRADA: Passo Sera, using none of its files, so it is similar and not identical.
- **Car likeness.** Modelled by hand from published dimensions and features, not from scans or Porsche data. Proportions and details, the front end most of all, are approximate.
- **Reflections.** Road and water can only mirror what is on screen; the rest falls back to a small cube map around the car, or to the sky on Low. The interior mirror is a live view from Medium up; the side mirrors are not.
- **Damage** is visual (dents, scratches, dirt) and does not change handling.
- **Sound** is synthesised, not recorded from the car.
- **Tilt steering** is hidden in the Claude version; it is available when self-hosting on a phone.
- **Records** are stored in the browser, so they do not follow you to another device.

## Research notes

- Drag coefficient 0.39, frontal area 2.21 m² and 860 kg of downforce at 285 km/h are confirmed by Porsche. The game makes 832 kg.
- No source was found for 409 kg at 200 km/h. The brief's figure is used; the game makes 410 kg.
- Shark Blue and Racing Yellow could not be confirmed as official 992 GT3 RS colours, and no official colour values are published. All paints are matched by eye.
