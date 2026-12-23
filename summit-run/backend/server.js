// Ember Pass online times. One row per player and course, best time only.
// Env: DATABASE_URL (Postgres), ALLOWED_ORIGINS (comma-separated, exact), PORT.
import http from 'node:http';
import crypto from 'node:crypto';
import pg from 'pg';

// min: shortest time accepted, in seconds. n: checkpoints. Keep n in step with COURSES in ../src/modes.js.
export const COURSES = { trial: { n: 8, min: 90 }, downhill: { n: 5, min: 45 } };
const MAX_TIME = 1800, TOP = 20, MAX_BODY = 2048, POSTS_PER_MIN = 10;

const env = process.env;
if (!env.DATABASE_URL) { console.error('DATABASE_URL is not set'); process.exit(1); }
const origins = new Set((env.ALLOWED_ORIGINS || '').split(',').map(s => s.trim()).filter(Boolean));
const db = new pg.Pool({ connectionString: env.DATABASE_URL, max: 5, connectionTimeoutMillis: 8000 });
db.on('error', e => console.error('database:', e.message));

class Bad extends Error { constructor(status, message) { super(message); this.status = status; } }

/** Letters and digits of any script, spaces and _ - . only, 2 to 16 characters. */
export function cleanName(v) {
  const s = typeof v === 'string' ? v.normalize('NFKC').replace(/\s+/g, ' ').trim() : '';
  if (!/^[\p{L}\p{M}\p{N} _.\-]+$/u.test(s) || [...s].length < 2 || [...s].length > 16) throw new Bad(400, 'Use 2 to 16 letters or numbers for your name.');
  return s;
}
/** The player's key is a random secret kept in their browser. Only its hash is stored. */
export function playerId(v) {
  if (typeof v !== 'string' || !/^[0-9a-f]{32}$/.test(v)) throw new Bad(400, 'Bad player key.');
  return crypto.createHash('sha256').update(v).digest('hex');
}
const course = v => { if (!Object.hasOwn(COURSES, v)) throw new Bad(400, 'Unknown course.'); return v; };
/** Rejects impossible runs. Times come from the player's browser, so this cannot prove a run is real. */
export function cleanRun(mode, splits) {
  const c = COURSES[mode];
  if (!Array.isArray(splits) || splits.length !== c.n) throw new Bad(400, 'Incomplete run.');
  let p = 0;
  for (const s of splits) { if (typeof s !== 'number' || !(s - p >= c.min / c.n / 3)) throw new Bad(400, 'That time is not possible.'); p = s; }
  if (p < c.min || p > MAX_TIME) throw new Bad(400, 'That time is not possible.');
  return Math.round(p * 1000);
}

const hits = new Map();
function limit(req) {
  // cf-connecting-ip is set by Render's edge and cannot be spoofed there. Addresses stay in memory for one minute only.
  const ip = req.headers['cf-connecting-ip'] || req.socket.remoteAddress, n = (hits.get(ip) || 0) + 1;
  hits.set(ip, n); if (n > POSTS_PER_MIN) throw new Bad(429, 'Too many tries. Wait a minute.');
}
setInterval(() => hits.clear(), 60000).unref();

async function body(req) {
  let n = 0; const parts = [];
  for await (const c of req) { n += c.length; if (n > MAX_BODY) throw new Bad(413, 'Too large.'); parts.push(c); }
  try { const o = JSON.parse(Buffer.concat(parts)); if (o && typeof o === 'object') return o; } catch {}
  throw new Bad(400, 'Bad request.');
}
const top = async mode => (await db.query('select name, ms from ember_scores where mode=$1 order by ms, at limit $2', [mode, TOP])).rows.map(r => ({ name: r.name, t: r.ms / 1000 }));

async function route(req, url) {
  if (url.pathname === '/healthz' && req.method === 'GET') { await db.query('select 1'); return { ok: true }; }
  if (url.pathname !== '/scores') throw new Bad(404, 'Not found.');
  if (req.method === 'GET') return { scores: await top(course(url.searchParams.get('mode'))) };
  if (req.method === 'POST') {
    limit(req); const b = await body(req), mode = course(b.mode), name = cleanName(b.name), id = playerId(b.key), ms = cleanRun(mode, b.splits);
    // A slower run never replaces a faster one; the name always follows the latest post.
    const r = await db.query(`insert into ember_scores (mode, player, name, ms) values ($1,$2,$3,$4)
      on conflict (mode, player) do update set name=excluded.name, at=case when excluded.ms<ember_scores.ms then now() else ember_scores.at end, ms=least(ember_scores.ms, excluded.ms) returning ms, at`, [mode, id, name, ms]);
    const k = await db.query('select count(*)::int as n from ember_scores where mode=$1 and (ms<$2 or (ms=$2 and at<$3))', [mode, r.rows[0].ms, r.rows[0].at]);
    return { best: r.rows[0].ms / 1000, rank: k.rows[0].n + 1, scores: await top(mode) };
  }
  if (req.method === 'DELETE') { limit(req); const b = await body(req); const r = await db.query('delete from ember_scores where player=$1', [playerId(b.key)]); return { removed: r.rowCount }; }
  throw new Bad(405, 'Not allowed.');
}

const server = http.createServer(async (req, res) => {
  const o = req.headers.origin, h = { 'Content-Type': 'application/json; charset=utf-8', 'Cache-Control': 'no-store', 'X-Content-Type-Options': 'nosniff', Vary: 'Origin' };
  if (o && origins.has(o)) h['Access-Control-Allow-Origin'] = o;
  let status = 200, out;
  try {
    if (req.method === 'OPTIONS') { res.writeHead(204, { ...h, 'Access-Control-Allow-Methods': 'GET, POST, DELETE', 'Access-Control-Allow-Headers': 'Content-Type', 'Access-Control-Max-Age': '86400' }); return res.end(); }
    if (req.method !== 'GET' && !(o && origins.has(o))) throw new Bad(403, 'Not allowed from this site.');
    out = await route(req, new URL(req.url, 'http://x'));
  } catch (e) {
    status = e instanceof Bad ? e.status : 503; out = { error: e instanceof Bad ? e.message : 'Online times are not available right now.' };
    if (!(e instanceof Bad)) console.error(e.message);
  }
  res.writeHead(status, h); res.end(JSON.stringify(out));
});
server.requestTimeout = 15000;

await db.query(`create table if not exists ember_scores (
  mode text not null, player char(64) not null, name text not null, ms integer not null, at timestamptz not null default now(), primary key (mode, player))`);
await db.query('create index if not exists ember_scores_rank on ember_scores (mode, ms, at)');
server.listen(env.PORT || 10000, '0.0.0.0', () => console.log('ember-pass-api on', server.address().port));
process.on('SIGTERM', () => server.close(() => db.end().then(() => process.exit(0))));
