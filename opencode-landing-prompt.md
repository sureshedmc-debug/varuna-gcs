You are working in the VARUNA GCS repository (React 18 + Vite 5 + framer-motion). Build a cinematic, scroll-driven landing page for the public website in the style of Scrolltide sites: full-screen footage that plays forward and backward as you scroll, huge type that reveals line by line, and pinned chapters that tell one story. It must be an ORIGINAL VARUNA design in that style. Do not copy any Scrolltide template, its code, layout, copy or assets.

## The project
- VARUNA AI, by Aditya Gautam & Samar Garg (always credit both, in that order). An AI drone finds floating plastic on rivers; an AI boat (Nirmal Dhara Jalyan) collects it; the VARUNA GCS app plans missions. They won 1st place at DoE Science Centre No. 4 and were selected for Skill Expo.
- Website code: `src/site/`. The homepage is `Explore.jsx`. Nav and footer are in `parts.jsx`, all text is in `content.js`, styles are in `site.css`. Existing motion is in `fx.jsx`, `scrollFx.jsx` and `WaterBackground.jsx` + `waterSim.js` (a WebGL water surface behind the page).
- Media: `public/site/`. Images and videos are referenced with the `M('file')` helper and `<LoopVideo name="..." />`.
- The site build is `npx vite build --mode site`, followed by `npm run check:clean` (a leak check that must pass). Production deploys from `main` on Vercel.

## Hard rules
1. Keep the existing video hero (`hero-1080.mp4` / `hero-540.mp4`, the "Rivers deserve better." screen) exactly as it is. The new cinematic chapters start below it.
2. Real footage only: use the clips and photos already in `public/site/`. No AI-generated video, no stock footage, no 3D models or renders.
3. Keep every existing flow working: Log in, Open the app, Download (needs Google sign-in), Try the AI on your webcam, Feedback, the gallery viewer, the achievements, team and contact sections.
4. Words: always say "AI drone" and "AI boat", never "robot boat". Take facts and numbers only from `content.js`; never invent stats.
5. Do not touch `electron/*.cjs`. Do not modify the desktop app path in `src/App.jsx`. Change only website files plus `package.json` / `package-lock.json` if you add a dependency.
6. Do not commit or push. Leave the changes for review.

## Look and feel
- Keep the existing tokens in `site.css`: background `#04060a`, ink `#f4f7fb`, cyan `#67e8f9`, violet `#a78bfa`, and the cyan-to-violet gradient. Keep General Sans (already loaded for the site) at weight 600 for display type. Keep JetBrains Mono for small data labels only.
- Display type is huge and tight: `clamp(56px, 11vw, 180px)`, letter-spacing -0.045em, line-height 0.92. Each line rises out of a mask (overflow hidden; translateY 110% → 0, 0.9s, ease `cubic-bezier(0.16, 1, 0.3, 1)`, 60 ms stagger per word).
- Footage gets one grade: `saturate(0.82) contrast(1.08) brightness(0.95)`, a soft dark vignette at the edges, and a 25%-tall gradient to `#04060a` at the bottom so each chapter melts into the page.
- Restraint: one signature moment per chapter. No glitch effects, no confetti, no tilt on everything.

## Page structure (below the unchanged hero)
Every chapter is a pinned section: an outer `<section>` 250–350vh tall with an inner `position: sticky; top: 0; height: 100vh` stage. Scroll progress through the section (0 → 1) drives everything inside it. Before you start, inspect each clip with `ffprobe` and watch it, then confirm or adjust this mapping:

1. **The problem** (300vh): scrub `detect.mp4`, the drone's own camera over water. Progress 0–0.35: "Plastic is choking our rivers." rises in. Progress 0.4–0.7: an SVG detection box flies in, locks onto the plastic, and its label counts up to the confidence shown in the footage. Progress 0.75–1: the text fades out and the frame darkens.
2. **Detect · Locate · Collect** (350vh): one stage with three sub-chapters, each a third of the scroll, crossfading between scrubbed clips:
   - Detect: `detect.mp4`.
   - Locate: `render-day.mp4`, the ground-control app. A thin GPS route draws itself over it, with the coordinates ticking.
   - Collect: `boat-scoop.mp4`, or `boat.mp4` if it reads better.

   A vertical progress rail on the left fills 01 → 02 → 03, and the big outlined step number fills with the gradient while its step is active.
3. **Night mission** (250vh): scrub `night-mission.mp4` full-bleed. A single line, "Built, flown and floated.", scales from 0.9 to 1 and un-blurs, then the next section (achievements) slides up over the pinned frame.
4. Everything after that stays as it is today (achievements, Boat 2.0, the boat, tech, gallery, team, contact, FAQ, feedback, footer), restyled only where needed to match.

## How to build the scrubbing
- Pre-render each chapter clip as an image sequence. Example:
  `ffmpeg -i public/site/detect.mp4 -vf "fps=24,scale=1280:-2" -c:v libwebp -quality 72 public/site/seq/detect/d%04d.webp`
- Also make a 720px-wide, 12 fps set in `public/site/seq/<name>-m/` for phones. Keep each desktop chapter under about 6 MB and each phone chapter under about 2.5 MB; trim the clip to its best 4–6 seconds if needed.
- Write one reusable component, `src/site/ScrubCanvas.jsx`, with props `{ frames, mobileFrames, progress }`. It draws into a `<canvas>` sized to the stage, uses object-fit-cover maths with devicePixelRatio capped at 2, and draws the nearest loaded frame in requestAnimationFrame.
- Loading: load the first frame and the poster eagerly. Load the rest when the section is within 1.5 screens (IntersectionObserver), in order of distance from the current frame. Free the frames when the section is far away.
- Progress: framer-motion `useScroll({ target, offset: ['start start', 'end end'] })` smoothed with `useSpring` (stiffness 120, damping 30). Drive all text and overlays from it with `useTransform`. Avoid React re-renders per frame: write canvas draws and CSS variables directly.
- Optional smooth scrolling: `lenis`, on desktop only. It must not break `#anchor` links in the nav, and it must turn off for touch devices and reduced motion. If it causes any trouble, leave it out.

## Quality bar
- `prefers-reduced-motion`: there are no pinned scrubs. Each chapter becomes a normal section with its poster frame and all of its text visible.
- Phones at 375px: the chapters still work with shorter pins (about 200vh), the phone frame sets, and no horizontal overflow.
- 60 fps while scrolling on an Intel Iris Xe laptop: check in DevTools Performance. There must be no layout shift, and the hero must still be the first thing on screen in under 2.5 s on a fast 4G connection.
- Accessibility: real headings in order, alt text on the posters, `aria-hidden` on the canvases, visible keyboard focus. The nav anchors (Overview, How it works, Gallery, Team…) must still land correctly.
- Finally, run `npx vite build --mode site` and `npm run check:clean`. Both must pass. Then list every file you changed or added, and give the total size of the new frame sets.
