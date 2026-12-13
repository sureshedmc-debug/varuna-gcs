---
name: hyper-motion-shorts
description: House style for every YouTube Short / explainer video on this channel. Use whenever making, editing, re-rendering or previewing a short ("how X works", tech explainer, 9:16 video). Dark cinematic 3D + neon "hyper motion" graphics, chapter HUD, kinetic two-tone headlines, motion graphics, B-roll, 4K render.
---

# Hyper Motion Shorts — house style

The reference is `reference_frames.jpg`, from the user's favourite short ("from sand to AI"). From now on, every video follows this style. It uses the code in `kit/`.

## Hard rules (from the user)
- Render final videos in **4K**: 2160×3840, 30 fps. Previews are 540×960.
- **Never write the word "varuna"** anywhere: titles, descriptions, tags, on-screen text.
- **Spend no paid credits** without explicit approval (vidIQ find_broll and update_video, ManyMotions). Free stock comes from Pexels via videos.pexels.com. Credit stock footage in the description.
- Use few credits and do exactly what was asked.

## User's latest direction (overrides anything below)
- **REAL, not 3D-looking.** Default to real stock footage (Pexels, free) as the picture. Build the motion graphics in 2D on top of it. Use three.js only when no real footage of the thing exists, and then only as a line-drawn or diagram overlay.
- **Simple.** Each scene gets one headline, an optional sub-line, and one strong graphic. Use at most one callout per scene.
- **No corner brackets**, no progress-dot stepper, no tag clutter, and no text-only cards.
- Edit like a pro: a cut every 2–5 s, a slow push-in on every clip, whips and booms on cuts, a punch-in on key numbers, and glitch used sparingly (2–3 times per video).

## Real-footage workflow
- Find clips with WebSearch on pexels.com (free). Get the direct file with `kit/probe.sh <id>`, which tries videos.pexels.com/video-files/<id>/<id>-<res>_<fps>fps.mp4.
- `kit/extract.sh` crops to 9:16, scales to 2160×3840 with lanczos, sharpens and grades, and writes `br/<scene>/f_%04d.jpg` at 30 fps.
- See `kit/example_realfootage_main.js` (the Starlink short) for the full pattern: B-roll timeline, topShade for legibility, glowing lines and pulses, satellite icons, compare bars and a chain flow.
- Credit the Pexels creators in the description.

## Look
- **Background:** near-black (#05070A) with one coloured pool of light behind the hero object. The colour changes per chapter: orange for heat, cyan/violet for light, lime for digital.
- **Palette** (`HY` in hyper.js): lime `#8CFF3A` is the main accent. Orange `#FFB23A` is for heat and warnings, cyan `#6FF0FF` for light and water, grey `#9AA0A6` for "off" or old.
- **Fonts:** Montserrat 900 for headlines, Montserrat 600 for sub-lines, JetBrains Mono Bold for HUD and data.
- **Realism:** the 3D hero objects are PBR (metal, glass, emissive). Use HDR emissive above the bloom threshold of 3.0, depth of field, a slow camera that never stops, and fog. Real-world B-roll gets cut in for scale.

## Screen layout (fractions of H)
| Element | y | Function |
|---|---|---|
| Chapter pill `01 · SILICON` (NO corner brackets) | 0.165 | `chapter()` |
| Two-tone headline (white line, then accent line) | 0.215 | `headline()` |
| Sub-line (small, plain fact) | under headline | `headline(..., sub)` |
| Hero 3D object | 0.30–0.60 | three.js scene |
| Labels and callouts on the object | 0.40–0.80 | `tag()`, `callout()` |
- The top 13% and the bottom 20% stay free of text (YouTube UI).

## Hyper motion rules
1. **Hook in the first 0.5 s:** a giant rolling number (`counter()`) with a two-tone line under it. No logo intro.
2. **Every headline pops:** scale 1.35→1 with an easeOutBack overshoot, a blur-in and a rise. Line 2 lands 0.12 s after line 1. It exits by fading up. This is built into `kText()`.
3. **A new visual every 1.5–2.5 s:** a cut, a camera move change, or a new graphic. Never hold a static frame.
4. **Chapters:** 4–6 chapters, each with a small pill. No brackets and no stepper.
5. **Label the object, don't just narrate it:** outlined tags (SOURCE / GATE / DRAIN) pop on in sequence. Mono callouts (`KEY · value`) use a pulsing target ring and a leader line that draws on.
6. **Data as motion graphics:** rolling counters, number-grid reveals (`matrix()`), graphs, gauges, flows and bars (`mg.js`).
7. **Light is motion:**
   - neon lines racing across grids (emissive strips);
   - scan sweeps (`sweep()`) on reveals;
   - bloom pulses on key words;
   - a flash or whip on hard cuts (`post.js` whip/leak/flash, `glitch()`).
8. **Camera:** push-ins, orbits and low-angle macro, with a punch-in zoom on emphasis words (`punchZ`) and a little shake on impacts.
9. **Scale shots:** go from macro to a field of thousands (instanced grids), then pull out.
10. **End card:** a two-tone recap line ("FROM SAND / TO AI") over the hero object glowing, then a loop-back to the hook.

## Pipeline (`kit/`)
1. Write `script.json` with {speed, lines, gaps}. The gaps list must be the same length as lines. Run `python3 tts.py dir/script.json dir`; it writes vo.wav and timing.json. Aim for 50–59 s.
2. Write `dir/main.js`:
   - import `common.js` (render3D, ctx, text), `hyper.js` (style), `mg.js` (motion graphics) and `post.js` (punch, whip, leaks, grain, B-roll);
   - `await loadFonts()` before `window.READY = true`;
   - set `window.renderAt = t => dataURL`.
   - `example_main.js` shows the overlay API.
3. Make the SFX bed from `sfx_template.py`: booms on cuts, risers into reveals, whooshes on pops, ticks on counters.
4. Serve the project with `python3 -m http.server 8770` in the shorts dir; fonts live in `shorts/fonts/`.
   - Stills: `PAGE=dir PORT=8770 node render.cjs stills 540 960 "t1,t2" x outdir`
   - Check stills before any long render.
5. **4K:** render 3 chunks with `chunk.sh dir a b out`, at most 2 in parallel (15 GB RAM; more than that crashes the browser). Keep the queue restartable by skipping finished chunks, because the container can restart.
6. Mix: VO plus bed with sidechain duck, then loudnorm −14 LUFS. Make a compressed crf-22 copy for sending (the file limit is 400 MB).
