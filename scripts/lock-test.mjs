// 判据锁端到端自检：锁定 → 只读 → 直接写被拒 → verify 认可 → 解锁
import { pathToFileURL } from 'node:url';
import { statSync, writeFileSync } from 'node:fs';
import { homedir } from 'node:os';
import { join } from 'node:path';

const PKG = process.env.PKG_DIR;
const PAGE = process.env.PAGE;
if (!PKG || !PAGE) throw new Error('need PKG_DIR and PAGE');

const lockPath = join(process.env.DSH_HOME || join(homedir(), '.dsh'), 'jlc-schematic-drawer', 'gate.lock');

const mod = await import(pathToFileURL(`${PKG}/index.js`).href);
const routes = new Map();
const tools = [];
const ctx = {
  effect: (fn) => { fn(); return () => {}; },
  get: (name) => (name === 'connection'
    ? { fetch: { register: (o) => { routes.set(o.path, o.fetch); return () => {}; } } }
    : undefined),
  inject: () => {},
  tools: { register: (t) => { tools.push(t); return () => {}; } },
  logger: { warn: (m) => console.warn('[warn]', m) },
};
mod.apply(ctx);
await new Promise((r) => setTimeout(r, 50));

const lockRoute = routes.get('/api/jlc-sch/lock');
if (!lockRoute) throw new Error('lock route missing');

await lockRoute({ text: async () => '{}' });
const mode = (statSync(lockPath).mode & 0o777).toString(8);
console.log('gate.lock mode:', mode);

let blocked = false;
try {
  writeFileSync(lockPath, '{"hash":"tampered"}');
} catch (error) {
  blocked = true;
  console.log('direct write blocked:', error.code);
}
if (!blocked) { console.log('WARN: direct write was allowed'); }

const verify = tools.find((t) => t.name === 'jlc_schematic_verify');
const out = await verify.execute({ path: PAGE });
console.log('gate:', JSON.stringify(out.gate));
console.log('score:', out.score, 'passed:', out.passed, 'hard:', out.hard);

await lockRoute({ text: async () => '{"action":"clear"}' });
console.log('unlocked, lock exists:', statSync(lockPath, { throwIfNoEntry: false }) !== undefined);
