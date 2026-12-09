// 离线冒烟：用假 ctx 加载已安装的插件包，确认工具与路由都能注册、verify 能跑通
import { pathToFileURL } from 'node:url';

const PKG = process.env.PKG_DIR;
if (!PKG) throw new Error('need PKG_DIR');
const mod = await import(pathToFileURL(`${PKG}/index.js`).href);

const tools = [];
const routes = [];
const ctx = {
  effect: (fn) => { const d = fn(); return typeof d === 'function' ? d : () => {}; },
  get: (name) => (name === 'connection' ? { fetch: { register: (opts) => { routes.push(opts.path); return () => {}; } } } : undefined),
  inject: () => {},
  tools: { register: (t) => { tools.push(t); return () => {}; } },
  logger: { warn: (m) => console.warn('[warn]', m), info: () => {} },
};

mod.apply(ctx);
await new Promise((r) => setTimeout(r, 100));

console.log('tools:', tools.map((t) => t.name).join(','));
console.log('routes:', routes.join(','));
if (!tools.some((t) => t.name === 'jlc_schematic_verify')) { console.error('MISSING verify tool'); process.exit(2); }
if (!routes.some((p) => p.endsWith('/verify'))) { console.error('MISSING verify route'); process.exit(3); }

const verify = tools.find((t) => t.name === 'jlc_schematic_verify');
const out = await verify.execute({ path: process.env.PAGE });
console.log('verify.ok:', out.ok, 'verdict:', out.verdict, 'score:', out.score, 'hard:', out.hard, 'error:', out.error, 'stderr:', (out.stderr||'').slice(-200));

const todos = tools.find((t) => t.name === 'jlc_schematic_todos');
const list = await todos.execute({ action: 'list' });
console.log('todos.pending:', list.pending);
