#!/usr/bin/env bash
# 面板深渲染冒烟：真正把 Panel 跑起来（含 claims/并行占用行），抓运行时崩溃。
# 与 release/.../scripts/render-test.mjs 的区别：它会递归执行函数组件，并用一份
# 带 claims 的假 /state 再渲染一轮，专门验证 Hero 的「并行占用」行。
# 用法：bash tools/render-panel-smoke.sh
set -u

ROOT_POSIX="$(cd "$(dirname "$0")/.." && pwd)"
ROOT="$(cygpath -m "$ROOT_POSIX" 2>/dev/null || printf '%s' "$ROOT_POSIX" | sed -E 's#^/([a-zA-Z])/#\1:/#')"

CLIENT_JS="$ROOT/plugin/client.js" node --input-type=module - <<'NODE'
import { readFileSync } from 'node:fs';

const failures = [];
const check = (cond, label, extra) => {
  if (cond) console.log(`PASS ${label}`);
  else {
    failures.push(label);
    console.log(`FAIL ${label}${extra === undefined ? '' : ` -> ${String(extra).slice(0, 800)}`}`);
  }
};

// ── 最小 React 替身：useState 跨两轮渲染保持值，useEffect 收集起来手动跑 ──
let hookStates = [];
let hookIndex = 0;
let effects = [];
let texts = [];
const React = {
  createElement: (type, props, ...children) => ({ type, props: props || {}, children }),
  useState: (init) => {
    const i = hookIndex++;
    if (!(i in hookStates)) hookStates[i] = typeof init === 'function' ? init() : init;
    return [hookStates[i], (v) => { hookStates[i] = typeof v === 'function' ? v(hookStates[i]) : v; }];
  },
  useEffect: (fn) => { effects.push(fn); },
  useCallback: (fn) => fn,
  useMemo: (fn) => fn(),
  useRef: (init) => ({ current: init ?? null }),
  Component: class {
    constructor(props) { this.props = props; this.state = {}; }
    setState(next) { this.state = { ...this.state, ...(next || {}) }; }
  },
  Fragment: Symbol('fragment'),
};

const statePayload = {
  threshold: 94,
  autoProceed: true,
  allowReview: false,
  last: {
    id: 'run-demo', at: '2026-12-10T13:42:15.739Z', path: 'E:/demo/P/SCH01.esch2', file: 'P/SCH01.esch2',
    verdict: 'fail', score: 88.5, hard: 1, soft: 3, byRule: { 'S-CROSS': 2 }, threshold: 94, durationMs: 120,
    findings: [{ rule: 'S-CROSS', severity: 'soft', message: '两根线交叉' }],
  },
  history: [],
  todos: [{ id: 't1', rule: 'S-CROSS', severity: 'soft', file: 'P/SCH01.esch2', message: '两根线交叉', createdAt: '2026-12-10T13:42:15.739Z', done: false }],
  autoTodo: 'off',
  ui: { chartMode: 'runs', bucket: 'month', windowN: 0, focusPath: null, zoom: 1, panX: 0, panY: 0 },
  ncPins: '',
  lang: 'zh',
  gate: { locked: true, ok: true, lockedHash: 'deadbeef00' },
  judgeVersion: 'deadbeef',
  judgeHistory: [],
  progress: {
    total: 2, passed: 0, stale: 0,
    pages: [
      { path: 'E:/demo/P/SCH01.esch2', file: 'P/SCH01.esch2', score: 88.5, hard: 1, passed: false, at: '2026-12-10T13:42:15.739Z' },
      { path: 'E:/demo/P/SCH02.esch2', file: 'P/SCH02.esch2', score: 90, hard: 0, passed: false, at: '2026-12-10T13:42:16.739Z' },
    ],
    remaining: [
      { path: 'E:/demo/P/SCH01.esch2', file: 'P/SCH01.esch2', score: 88.5, hard: 1, passed: false },
      { path: 'E:/demo/P/SCH02.esch2', file: 'P/SCH02.esch2', score: 90, hard: 0, passed: false },
    ],
  },
  claims: [
    { path: 'e:/demo/p/sch01.esch2', pagePath: 'E:/demo/P/SCH01.esch2', file: 'P/SCH01.esch2', owner: 'worker-a', at: '2026-12-10T13:40:00.000Z', ageSec: 135, ttlSec: 1800 },
    { path: 'e:/demo/p/sch02.esch2', pagePath: 'E:/demo/P/SCH02.esch2', file: 'P/SCH02.esch2', owner: 'worker-b', at: '2026-12-10T13:41:00.000Z', ageSec: 75, ttlSec: 1800 },
  ],
  claimsSummary: { count: 2, holders: ['worker-a', 'worker-b'] },
  reminder: { at: '2026-12-10T13:42:16.739Z', remaining: ['P/SCH01.esch2', 'P/SCH02.esch2'], text: '仍有 2 页未达标（阈值 94），不得收工；继续修并复验。' },
  previewUrl: null,
};

globalThis.window = { __ModuleLoader__: { load: ({ factory }) => { globalThis.__exported = factory(() => React); } } };
globalThis.fetch = async (url) => {
  if (String(url).includes('/state')) return { ok: true, json: async () => statePayload };
  return { ok: true, json: async () => ({ ok: true }) };
};

const code = readFileSync(process.env.CLIENT_JS, 'utf8');
await import(`data:text/javascript;base64,${Buffer.from(code, 'utf8').toString('base64')}`);
const exported = globalThis.__exported;

const registered = {};
const ctx = {
  slots: {
    inject: (name, cb) => cb(),
    register: (slot, comp) => { registered[slot.key || slot.id || slot.name] = comp; return { dispose() {} }; },
  },
};
exported.apply(ctx);
check(Object.keys(registered).length > 0, '组件注册成功', Object.keys(registered));

function walk(node) {
  if (node == null || node === false) return;
  if (Array.isArray(node)) { for (const n of node) walk(n); return; }
  if (typeof node === 'string' || typeof node === 'number') { texts.push(String(node)); return; }
  if (typeof node.type === 'function') {
    const props = { ...node.props, children: node.children.length <= 1 ? node.children[0] : node.children };
    if (node.type.prototype && typeof node.type.prototype.render === 'function') {
      const inst = new node.type(props);
      walk(inst.render());
      return;
    }
    hookIndex = 0;
    walk(node.type(props));
    return;
  }
  if (node.type === React.Fragment) { for (const n of node.children) walk(n); return; }
  for (const n of node.children || []) walk(n);
}

const main = registered['jlc-schematic-drawer'];
check(typeof main === 'function', 'main 槽位拿到主面板组件', typeof main);

texts = [];
let firstError = null;
try {
  walk(main({}));
  // 跑副作用：refresh() 会把假 state 灌进来
  for (const fn of effects.splice(0)) fn();
  await new Promise((r) => setTimeout(r, 30));
  check(hookStates.some((v) => v && typeof v === 'object' && v.threshold === 94), 'state 已通过 refresh 注入', hookStates.map((v) => typeof v));
  // 第二轮：带 claims 的 state 真正渲染 Hero
  texts = [];
  walk(main({}));
} catch (error) {
  firstError = error;
}
check(!firstError, 'Panel 深渲染不抛错', firstError && (firstError.stack || firstError.message));

const all = texts.join(' | ');
check(all.includes('并行占用'), 'Hero 出现「并行占用」行', all.slice(0, 500));
check(all.includes('2 页被占用'), '并行占用显示 N 页被占用', all.slice(0, 500));
check(all.includes('worker-a') && all.includes('worker-b'), '并行占用显示当前占用者', all.slice(0, 800));
check(all.includes('判据 vdeadbeef'), 'Hero 显示 judgeVersion', all.slice(0, 800));
check(all.includes('88.5'), 'Hero 显示分数', all.slice(0, 300));

if (failures.length) {
  console.log(`\n${failures.length} 项失败：${failures.join('；')}`);
  process.exitCode = 1;
} else {
  console.log('\n全部通过');
}
process.exit(process.exitCode || 0);
NODE
