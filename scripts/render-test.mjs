// 客户端渲染冒烟：用最小 React 替身把 Panel 跑一遍，抓 TDZ/未定义变量这类白屏错误。
import { readFileSync } from 'node:fs';
import { pathToFileURL } from 'node:url';

const FILE = process.env.CLIENT_JS;
if (!FILE) throw new Error('need CLIENT_JS');

const hooks = [];
const React = {
  Component: class { constructor(props) { this.props = props; this.state = {}; } setState(next) { this.state = { ...this.state, ...(next || {}) }; } },
  createElement: (type, props, ...children) => ({ type, props, children }),
  useState: (init) => [typeof init === 'function' ? init() : init, () => {}],
  useEffect: (fn) => { hooks.push(fn); },
  useMemo: (fn) => fn(),
  useCallback: (fn) => fn,
  useRef: (init) => ({ current: init ?? null }),
  Fragment: 'fragment',
};

let exported = null;
globalThis.window = {
  __ModuleLoader__: { load: ({ factory }) => { exported = factory(() => React); } },
};
globalThis.fetch = () => Promise.resolve({ ok: true, json: () => Promise.resolve({}) });

const code = readFileSync(FILE, 'utf8');
await import(`data:text/javascript;base64,${Buffer.from(code, 'utf8').toString('base64')}`);

const registered = {};
const ctx = {
  slots: {
    inject: (name, cb) => cb(),
    register: (slot, comp) => { registered[slot.key || slot.id || slot.name] = comp; return { dispose() {} }; },
  },
};
exported.apply(ctx);

const names = Object.keys(registered);
console.log('registered:', names.join(','));

let failed = 0;
for (const name of names) {
  try {
    registered[name]({});
    // 副作用（useEffect）单独跑，模拟挂载
    for (const fn of hooks.splice(0)) fn();
    console.log(`render ok: ${name}`);
  } catch (error) {
    failed += 1;
    console.log(`render FAIL: ${name} -> ${error.message}`);
  }
}
process.exit(failed ? 1 : 0);
