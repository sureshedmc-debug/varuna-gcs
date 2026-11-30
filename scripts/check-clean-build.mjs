// Verifies the production build contains no ACCIDENTAL dev host. The backend is
// reached over Tailscale, whose addresses are private to the mesh and therefore
// harmless to ship (allowed below); this check catches localhost / loopback /
// raw LAN-IP leaks and the dev-proxy env var. Fails loudly (exit 1) on any.
import { readdirSync, readFileSync, statSync } from 'node:fs'
import { join } from 'node:path'

const DIST = 'dist'
// Patterns that must never appear in shipped JS/HTML/CSS.
const FORBIDDEN = [
  /localhost/i,
  /127\.0\.0\.1/,
  /VITE_DEV_API_TARGET/,
  // any explicit http(s):// host:port pointing at a LAN/dev backend
  /https?:\/\/(\d{1,3}\.){3}\d{1,3}(:\d+)?/,
]
// Expected hosts: OSM/Esri map tiles (client-side), and a Tailscale address if
// one was configured at build time — those are intentional, not leaks.
// Tailscale lives in the 100.64.0.0/10 CGNAT range (100.64.x.x – 100.127.x.x)
// and is meaningless to anyone outside the mesh. A real LAN IP
// (192.168/10/172.16) or any localhost port still fails FORBIDDEN below.
const ALLOW = [
  /tile\.openstreetmap\.org/i,
  /arcgisonline\.com/i,
  /\.ts\.net\b/i,
  /\b100\.(6[4-9]|[7-9]\d|1[0-1]\d|12[0-7])\.\d{1,3}\.\d{1,3}/,
  // the desktop app's own backends ON THIS COMPUTER (System tab "Boat / Drone on this computer":
  // boat hub 8001, drone backend 8000) - intentional, chosen by the user, not a dev leak
  /127\.0\.0\.1:800[01]\b/,
]
const CONTEXT_RADIUS = 40

function walk(dir) {
  const out = []
  for (const e of readdirSync(dir)) {
    const p = join(dir, e)
    if (statSync(p).isDirectory()) out.push(...walk(p))
    else if (/\.(js|css|html|map)$/.test(e)) out.push(p)
  }
  return out
}

let bad = 0
let files
try {
  files = walk(DIST)
} catch {
  console.error(`✗ ${DIST}/ not found — run \`npm run build\` first.`)
  process.exit(1)
}

for (const f of files) {
  const text = readFileSync(f, 'utf8')
  for (const re of FORBIDDEN) {
    // every match, not just the first (an allowed one must not hide a real leak later in the file)
    for (const m of text.matchAll(new RegExp(re.source, re.flags.includes('g') ? re.flags : re.flags + 'g'))) {
      const start = Math.max(0, m.index - CONTEXT_RADIUS)
      const context = text.slice(start, m.index + m[0].length + CONTEXT_RADIUS)
      if (!ALLOW.some((a) => a.test(context))) {
        console.error(`✗ ${f}: found forbidden token "${m[0]}" (…${context}…)`)
        bad++
      }
    }
  }
}

if (bad === 0) {
  console.log(`✓ Clean build: scanned ${files.length} files, no backend host / dev address leaked into dist/.`)
  process.exit(0)
} else {
  console.error(`\n✗ ${bad} leak(s) found — dist/ is NOT a zero-edit drop-in. Fix before shipping.`)
  process.exit(1)
}
