// Runs the real server against a real Postgres. Needs TEST_DATABASE_URL pointing at an empty throwaway database.
import { spawn } from 'node:child_process';
import crypto from 'node:crypto';
const DB = process.env.TEST_DATABASE_URL; if (!DB) { console.error('Set TEST_DATABASE_URL'); process.exit(1); }
const O = 'https://game.test', U = 'http://127.0.0.1:18777';
const boot = async (extra = {}) => { const p = spawn(process.execPath, [new URL('server.js', import.meta.url).pathname], { env: { PATH: process.env.PATH, DATABASE_URL: DB, ALLOWED_ORIGINS: O, PORT: '18777', ...extra }, stdio: ['ignore', 'pipe', 'inherit'] }); await new Promise((ok, no) => { p.stdout.once('data', ok); p.once('exit', () => no(Error('server exited'))); }); return p; };
const stop = p => new Promise(ok => { p.once('exit', ok); p.kill('SIGTERM'); });
let ipn = 0; const call = async (m, path, b, h = {}) => { const r = await fetch(U + path, { method: m, headers: { origin: O, 'content-type': 'application/json', 'cf-connecting-ip': 'ip' + ipn++, ...h }, body: b === undefined ? undefined : typeof b === 'string' ? b : JSON.stringify(b) }); const t = await r.text(); return { s: r.status, h: r.headers, b: t ? JSON.parse(t) : null }; };
const run = (t, n = 8) => Array.from({ length: n }, (_, i) => t * (i + 1) / n), key = () => crypto.randomBytes(16).toString('hex');
let ok = 0, bad = 0; const T = (n, c, d = '') => { c ? ok++ : bad++; console.log(c ? 'PASS' : 'FAIL', n, d); };
let p = await boot(), r; const A = key(), B = key();
r = await call('GET', '/healthz'); T('health', r.s === 200 && r.b.ok);
r = await call('GET', '/scores?mode=trial'); T('empty board', r.s === 200 && r.b.scores.length === 0);
r = await call('POST', '/scores', { mode: 'trial', name: '  Asha   K ', key: A, splits: run(130.1234) }); T('post a time', r.s === 200 && r.b.rank === 1 && r.b.best === 130.123 && r.b.scores[0].name === 'Asha K', JSON.stringify(r.b));
T('key is never returned', !JSON.stringify(r.b).includes(A));
r = await call('POST', '/scores', { mode: 'trial', name: 'சுரேஷ்', key: B, splits: run(125) }); T('faster player takes rank 1, any script', r.b.rank === 1 && r.b.scores.length === 2);
r = await call('POST', '/scores', { mode: 'trial', name: 'Asha K', key: A, splits: run(140) }); T('slower run keeps the best', r.b.best === 130.123 && r.b.rank === 2);
r = await call('POST', '/scores', { mode: 'trial', name: 'Asha K', key: A, splits: run(120) }); T('faster run improves', r.b.best === 120 && r.b.rank === 1 && r.b.scores.length === 2);
r = await call('POST', '/scores', { mode: 'downhill', name: 'Asha K', key: A, splits: run(70, 5) }); T('courses are separate', r.b.rank === 1 && r.b.scores.length === 1);
for (const [n, b] of [['too fast', { splits: run(60) }], ['wrong checkpoint count', { splits: run(130, 5) }], ['splits out of order', { splits: [20, 10, 40, 60, 80, 100, 115, 130] }], ['text as a time', { splits: Array(8).fill('9') }], ['null splits', { splits: null }], ['huge time', { splits: run(5000) }], ['HTML in name', { name: '<b>x</b>' }], ['empty name', { name: ' ' }], ['long name', { name: 'x'.repeat(17) }], ['unknown course', { mode: 'constructor' }], ['bad key', { key: 'zz' }]]) { r = await call('POST', '/scores', { mode: 'trial', name: 'Test', key: key(), splits: run(130), ...b }); T('rejects ' + n, r.s === 400, r.b.error); }
r = await call('POST', '/scores', '{bad'); T('rejects bad JSON', r.s === 400); r = await call('POST', '/scores', JSON.stringify({ a: 'x'.repeat(5000) })); T('rejects large body', r.s === 413);
r = await call('POST', '/scores', { mode: 'trial', name: "x'); drop", key: key(), splits: run(130) }); T('rejects SQL characters', r.s === 400);
r = await call('POST', '/scores', {}, { origin: 'https://other.test' }); T('other sites cannot post', r.s === 403 && !r.h.get('access-control-allow-origin'));
r = await call('OPTIONS', '/scores'); T('preflight for the game', r.s === 204 && r.h.get('access-control-allow-origin') === O);
r = await call('GET', '/nope'); T('unknown path', r.s === 404); r = await call('PUT', '/scores', {}); T('unknown method', r.s === 405);
await Promise.all(Array.from({ length: 25 }, (_, i) => call('POST', '/scores', { mode: 'trial', name: 'P' + i + 'x', key: key(), splits: run(126 + i) }))); r = await call('GET', '/scores?mode=trial'); T('top 20 only, sorted', r.b.scores.length === 20 && r.b.scores.every((x, i, a) => !i || a[i - 1].t <= x.t));
let last; for (let i = 0; i < 12; i++) last = await call('POST', '/scores', {}, { 'cf-connecting-ip': 'same' }); T('rate limit', last.s === 429);
await stop(p); p = await boot(); r = await call('GET', '/scores?mode=trial'); T('scores survive a restart', r.b.scores.length === 20 && r.b.scores[0].t === 120);
r = await call('DELETE', '/scores', { key: A }); T('a player can remove their times', r.b.removed === 2); r = await call('GET', '/scores?mode=downhill'); T('and they are gone', r.b.scores.length === 0);
await stop(p); console.log(`${ok}/${ok + bad} passed`); process.exit(bad ? 1 : 0);
