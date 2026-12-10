/**
 * Host half of dsh-jlc-schematic-drawer.
 *
 * Responsibilities:
 *  - run the vendored `schopt` engine against one EasyEDA project/page;
 *  - keep the last verdict, the user's pass threshold, two switches and a run history;
 *  - expose that state to the Client panel over package-private HTTP routes;
 *  - expose the same operation to the Agent as a tool, so the AI can verify and
 *    self-correct a schematic it just drew.
 */
import { createHash } from 'node:crypto';
import { spawnSync } from 'node:child_process';
import { chmodSync, existsSync, mkdirSync, readFileSync, readdirSync, statSync, unlinkSync, writeFileSync } from 'node:fs';
import { homedir } from 'node:os';
import { basename, dirname, isAbsolute, join } from 'node:path';
import { fileURLToPath } from 'node:url';

const HERE = dirname(fileURLToPath(import.meta.url));
const ENGINE_DIR = join(HERE, 'engine');
const ROUTE = '/api/jlc-sch';
const MAX_HISTORY = 500;

const DEFAULTS = {
  threshold: 95,
  // 默认：达到阈值就直接继续画，不再等用户确认
  autoProceed: true,
  // 默认：不打断会话；打开后先展示预览等用户点“通过”
  allowReview: false,
  history: [],
  todos: [],
  // 待办：off 关闭 / hard 只收硬违规 / all 全部自动（含软建议）
  autoTodo: 'off',
  // 面板视图状态（图表口径、聚焦页、缩放平移等），刷新后保持
  ui: {
    chartMode: 'runs', bucket: 'month', windowN: 0, focusPath: null,
    zoom: 1, panX: 0, panY: 0,
  },
  // 有意悬空的引脚模式，逗号分隔，如 J1.3,J*.4
  ncPins: '',
  // 规则/权重自定义（空对象=用引擎默认）
  rules: {},
  // 跨页信号网白名单（通配符），命中允许保留 1 个标签
  globalNets: [],
  // 判据版本历史（最近 5 次锁定）
  judgeHistory: [],
  lang: 'zh',
};

function workDir() {
  const home = process.env.DSH_HOME || join(homedir(), '.dsh');
  return join(home, 'jlc-schematic-drawer');
}
function stateFile() {
  return join(workDir(), 'state.json');
}

function loadState() {
  try {
    const raw = JSON.parse(readFileSync(stateFile(), 'utf8'));
    const auto = raw.autoTodo === true ? 'hard' : raw.autoTodo === false || raw.autoTodo === undefined ? 'off' : raw.autoTodo;
    return {
      ...DEFAULTS, ...raw,
      autoTodo: ['off', 'hard', 'all'].includes(auto) ? auto : 'off',
      ui: { ...DEFAULTS.ui, ...(raw.ui || {}) },
      history: Array.isArray(raw.history) ? raw.history : [],
      todos: Array.isArray(raw.todos) ? raw.todos : [],
    };
  } catch {
    return { ...DEFAULTS, last: null, history: [], todos: [] };
  }
}

function saveState(state) {
  const file = stateFile();
  mkdirSync(dirname(file), { recursive: true });
  writeFileSync(file, JSON.stringify(state, null, 2), 'utf8');
}

function json(status, body) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'content-type': 'application/json; charset=utf-8', 'cache-control': 'no-store' },
  });
}

function pickPython() {
  return process.env.JLC_SCH_PYTHON || 'python';
}

function stamp() {
  return new Date().toISOString().replace(/[-:.TZ]/g, '').slice(0, 14);
}

/** Run `python -m schopt verify <file>` and return a compact summary. */
function runVerify(inputPath, state) {
  if (!inputPath || !isAbsolute(inputPath)) {
    return { ok: false, error: '需要一个绝对路径（.esch2 / .eprj3 / .eprj2 / .epru）' };
  }
  if (!existsSync(inputPath)) return { ok: false, error: `文件不存在：${inputPath}` };
  const runs = join(workDir(), 'runs');
  mkdirSync(runs, { recursive: true });
  const id = stamp();
  const reportPath = join(runs, `${id}.json`);
  const svgPath = join(runs, `${id}.svg`);
  const started = Date.now();
  const args = ['-m', 'schopt', 'verify', inputPath, '-o', reportPath, '--svg', svgPath];
  const nc = String(state.ncPins || '').split(',').map((x) => x.trim()).filter(Boolean);
  const custom = (state.rules && typeof state.rules === 'object') ? state.rules : {};
  const globals = Array.isArray(state.globalNets) ? state.globalNets : [];
  const others = siblingNets(inputPath);
  if (nc.length || Object.keys(custom).length || globals.length || others.length) {
    const cfgPath = join(runs, `${id}.config.json`);
    writeFileSync(cfgPath, JSON.stringify({ ...custom, nc_patterns: nc, global_nets: globals, other_nets: others }), 'utf8');
    args.push('--config', cfgPath);
  }
  const proc = spawnSync(pickPython(), args, {
    cwd: ENGINE_DIR,
    encoding: 'utf8',
    timeout: 180000,
    env: { ...process.env, PYTHONIOENCODING: 'utf-8' },
  });
  if (proc.error) return { ok: false, error: String(proc.error.message || proc.error) };
  if (!existsSync(reportPath)) {
    return { ok: false, error: `引擎没有产出报告（退出码 ${proc.status}）`, stderr: (proc.stderr || '').slice(-800) };
  }
  let report;
  try {
    report = JSON.parse(readFileSync(reportPath, 'utf8'));
  } catch (error) {
    return { ok: false, error: `报告不是合法 JSON：${String(error)}` };
  }
  const counts = report.counts || {};
  const last = {
    id,
    at: new Date().toISOString(),
    path: inputPath,
    file: inputPath.split(/[\\/]/).slice(-2).join('/'),
    verdict: report.verdict,
    score: report.score,
    hard: counts.hard ?? 0,
    soft: counts.soft ?? 0,
    byRule: counts.by_rule || {},
    subjects: report.subjects || {},
    gateHash: gateHash(state),
    subjectsPass: report.subjects_pass !== false,
    metrics: report.metrics || {},
    findings: (report.findings || []).slice(0, 30).map((f) => ({ rule: f.rule, severity: f.severity, message: f.message })),
    svgPath,
    reportPath,
    durationMs: Date.now() - started,
    threshold: state.threshold,
    passed: (counts.hard ?? 1) === 0 && (report.score ?? 0) >= state.threshold,
  };
  const gate = gateStatus(state);
  last.locked = gate.locked;
  last.gateOk = gate.ok;
  if (gate.locked && !gate.ok) {
    last.tampered = true;
    last.passed = false;
  }
  last.mustContinue = !last.passed;
  last.continueText = !gate.ok
    ? '判据被改动（gate.ok=false）：分数不予认可。停手报告，由用户决定是否重新锁定。'
    : (last.mustContinue
      ? `本页未达标（score ${last.score} < ${last.threshold} 或 hard ${last.hard} > 0）。不得收工：继续修本页并用 jlc_schematic_verify 复验，直到 hard=0 且 score>=${last.threshold}。`
      : '本页已达标。');
  const prog = progressOf(state);
  last.complete = prog.total > 0 && prog.remaining.length === 0 && prog.passed === prog.total && (prog.stale || 0) === 0;
  last.summary = `score=${last.score} hard=${last.hard} soft=${last.soft} gate=${gate.ok ? 'ok' : 'changed'} complete=${last.complete}`;
  last.judgeVersion = String(gate.lockedHash || '').slice(0, 8) || null;
  return { ok: true, last, gate, complete: last.complete };
}


/** 审核后重建该页的待办：按 level 决定收哪些；同一页同规则同元素不重复；无条数上限。 */
function absorbTodos(state, last) {
  const level = state.autoTodo;
  if (level === 'off') return 0;
  const norm = (t) => String(t || '').replace(/\d+(\.\d+)?/g, '#');
  const keyOf = (path, f) => `${path}|${f.rule}|${norm(f.message)}`;
  const prev = state.todos.filter((t) => t.path === last.path);
  const doneKeys = new Set(prev.filter((t) => t.done).map((t) => t.key));
  const wanted = (last.findings || []).filter((f) => (level === 'all' ? true : f.severity === 'hard'));
  const seen = new Set();
  const fresh = [];
  for (const f of wanted) {
    const key = keyOf(last.path, f);
    if (seen.has(key)) continue;
    seen.add(key);
    const old = prev.find((t) => t.key === key);
    fresh.push({
      id: old?.id || `t${Date.now().toString(36)}${fresh.length.toString(36)}`,
      key,
      path: last.path,
      file: last.file,
      rule: f.rule,
      severity: f.severity,
      message: f.message,
      refs: (f.elements || []).map((e) => String(e.id || '')).filter(Boolean),
      runId: last.id,
      createdAt: old?.createdAt || new Date().toISOString(),
      done: doneKeys.has(key),
    });
  }
  const others = state.todos.filter((t) => t.path !== last.path);
  state.todos = [...fresh, ...others];
  return fresh.filter((t) => !t.done).length;
}


const GATE_FILES = ['schopt/rules.py', 'schopt/verify.py', 'schopt/easyeda.py', 'schopt/model.py'];

/** 判据指纹：引擎关键文件 + 阈值 + NC 配置；任何一项被改，指纹就变。 */
function gateHash(state) {
  const h = createHash('sha256');
  for (const rel of GATE_FILES) {
    try {
      h.update(rel);
      h.update(readFileSync(join(ENGINE_DIR, rel)));
    } catch {
      h.update(`${rel}:missing`);
    }
  }
  h.update(JSON.stringify({ threshold: state.threshold, ncPins: state.ncPins || '' }));
  return h.digest('hex');
}

function gateLockFile() {
  return join(workDir(), 'gate.lock');
}

function readGateLock() {
  try {
    return JSON.parse(readFileSync(gateLockFile(), 'utf8'));
  } catch {
    return null;
  }
}

function clearReadonly(file) {
  try { chmodSync(file, 0o666); } catch { /* 忽略 */ }
}

function writeGateLock(lock) {
  mkdirSync(workDir(), { recursive: true });
  const file = gateLockFile();
  clearReadonly(file);
  writeFileSync(file, JSON.stringify(lock, null, 2), 'utf8');
  // 硬锁：置为只读。普通写/覆盖会被系统拒绝；插件自己重锁前会先清只读位。
  try { chmodSync(file, 0o444); } catch { /* 平台不支持则退化为检测层 */ }
}

/** 当前判据是否与锁定值一致；未锁定时返回 locked:false。 */
function gateStatus(state) {
  const lock = readGateLock();
  const actual = gateHash(state);
  if (!lock) return { locked: false, ok: false, actual };
  return { locked: true, ok: lock.hash === actual, actual, lockedAt: lock.at, lockedHash: lock.hash };
}

function compressHistory(state) {
  const byPath = new Map();
  const keep = [];
  for (const h of state.history.slice().reverse()) {
    const n = (byPath.get(h.path) || 0) + 1;
    byPath.set(h.path, n);
    if (n <= 20) keep.push(h);
  }
  state.history = keep.reverse().slice(0, 500);
}

function pruneHistory(state) {
  const runs = join(workDir(), 'runs');
  const keep = new Set(state.history.map((h) => h.id));
  try {
    for (const name of readdirSync(runs)) {
      const id = name.replace(/\.(svg|json)$/, '');
      if (!keep.has(id)) unlinkSync(join(runs, name));
    }
  } catch {
    /* 清理失败不影响主流程 */
  }
}


const NET_RE = /\{[^{}]*"key":"NET"[^{}]*\}/g;
const netCache = new Map();

/** 同工程其它页出现过的网络名（按目录缓存，mtime 变化才重扫）。 */
function siblingNets(currentPath) {
  const dir = currentPath.replace(/[\\/][^\\/]+$/, '');
  let stamp = 0;
  let files = [];
  try {
    files = readdirSync(dir).filter((f) => f.toLowerCase().endsWith('.esch2'));
    for (const f of files) stamp += statSync(join(dir, f)).mtimeMs;
  } catch {
    return [];
  }
  const key = `${dir}|${files.length}|${Math.round(stamp)}`;
  if (netCache.has(key)) return netCache.get(key);
  const me = currentPath.toLowerCase();
  const out = new Set();
  for (const f of files) {
    const full = join(dir, f);
    if (full.toLowerCase() === me) continue;
    try {
      const text = readFileSync(full, 'utf8');
      for (const m of text.matchAll(NET_RE)) {
        const v = /"value":"([^"]+)"/.exec(m[0]);
        if (v) out.add(v[1]);
      }
    } catch { /* 跳过不可读页 */ }
  }
  const list = [...out];
  netCache.set(key, list);
  return list;
}

function progressOf(state) {
  const currentHash = gateHash(state);
  const byPath = new Map();
  for (const h of state.history) {
    if (h.gateHash && h.gateHash !== currentHash) continue;   // 旧判据下的记录不计入
    if (!h.gateHash) continue;                                 // 无指纹=升级前记录，必须重测

    const cur = byPath.get(h.path);
    if (!cur || new Date(h.at) > new Date(cur.at)) byPath.set(h.path, h);
  }
  const pages = [...byPath.values()].map((h) => ({
    path: h.path, file: h.file, score: h.score, hard: h.hard,
    threshold: h.threshold, passed: h.hard === 0 && h.score >= state.threshold, at: h.at,
  }));
  const passed = pages.filter((p) => p.passed).length;
  const stalePaths = new Set(state.history
    .filter((h) => !h.gateHash || h.gateHash !== currentHash)
    .map((h) => h.path));
  return {
    total: pages.length, passed,
    stale: stalePaths.size,
    remaining: pages.filter((p) => !p.passed),
    pages,
  };
}

function markDone(state) {
  const prog = progressOf(state);
  const file = join(workDir(), 'gate.done');
  try {
    if (prog.total > 0 && prog.remaining.length === 0) {
      writeFileSync(file, JSON.stringify({ at: new Date().toISOString(), threshold: state.threshold, pages: prog.total }, null, 2), 'utf8');
    } else if (existsSync(file)) {
      unlinkSync(file);
    }
  } catch { /* 标记失败不影响主流程 */ }
  return prog;
}

function historyEntry(last) {
  return {
    id: last.id, at: last.at, path: last.path, file: last.file,
    verdict: last.verdict, score: last.score, hard: last.hard, soft: last.soft,
    byRule: last.byRule, passed: last.passed, threshold: last.threshold,
    durationMs: last.durationMs, gateHash: last.gateHash,
  };
}

export const inject = ['tools'];

export function apply(ctx) {
  const registerRoutes = (conn) => {
    const add = (path, methods, fn, label) =>
      ctx.effect(() => conn.fetch.register({ path, methods, requestBody: 'buffered', fetch: fn }), label);

    add(`${ROUTE}/state`, ['GET'], async () => {
      const current = loadState();
      return json(200, {
        threshold: current.threshold,
        autoProceed: current.autoProceed,
        allowReview: current.allowReview,
        last: current.last,
        history: current.history,
        todos: current.todos,
        autoTodo: current.autoTodo,
        ui: current.ui,
        gate: gateStatus(current),
        judgeVersion: String(gateStatus(current).lockedHash || '').slice(0, 8) || null,
        judgeHistory: current.judgeHistory || [],
        progress: progressOf(current),
        reminder: (() => {
          const prog = progressOf(current);
          if (!prog.total || !prog.remaining.length) return null;
          return {
            at: new Date().toISOString(),
            remaining: prog.remaining.map((p) => p.file),
            text: `仍有 ${prog.remaining.length} 页未达标（阈值 ${current.threshold}），不得收工；继续修并复验。`,
          };
        })(),
        ncPins: current.ncPins,
        lang: current.lang,
        previewUrl: current.last ? `${ROUTE}/preview.svg?id=${current.last.id}` : null,
      });
    }, 'jlc-sch: state route');

    add(`${ROUTE}/config`, ['POST'], async (request) => {
      let body = {};
      try {
        body = JSON.parse(await request.text());
      } catch {
        return json(400, { ok: false, error: 'body 必须是 JSON' });
      }
      const next = loadState();
      if (typeof body.threshold === 'number' && body.threshold >= 0 && body.threshold <= 100) {
        next.threshold = Math.round(body.threshold);
      }
      if (typeof body.autoProceed === 'boolean') next.autoProceed = body.autoProceed;
      if (typeof body.allowReview === 'boolean') next.allowReview = body.allowReview;
      if (typeof body.autoTodo === 'boolean') next.autoTodo = body.autoTodo ? 'hard' : 'off';
      if (['off', 'hard', 'all'].includes(body.autoTodo)) next.autoTodo = body.autoTodo;
      if (body.ui && typeof body.ui === 'object') next.ui = { ...next.ui, ...body.ui };
      if (typeof body.ncPins === 'string') next.ncPins = body.ncPins.slice(0, 500);
      if (body.lang === 'zh' || body.lang === 'en') next.lang = body.lang;
      saveState(next);
      return json(200, { ok: true, ...next });
    }, 'jlc-sch: config route');

    add(`${ROUTE}/verify`, ['POST'], async (request) => {
      let body = {};
      try {
        body = JSON.parse(await request.text());
      } catch {
        return json(400, { ok: false, error: 'body 必须是 JSON' });
      }
      const current = loadState();
      const result = runVerify(body.path, current);
      if (!result.ok) return json(200, { ok: false, error: result.error, stderr: result.stderr });
      current.last = result.last;
      current.history = [historyEntry(result.last), ...current.history.filter((h) => h.id !== result.last.id)]
        .slice(0, MAX_HISTORY);
      const addedTodos = absorbTodos(current, result.last);
      saveState(current);
      pruneHistory(current);
      compressHistory(current);
      const prog = markDone(current);
      return json(200, {
        ok: true, todosAdded: addedTodos, gate: result.gate, progress: prog, complete: result.last.complete,
        reminder: prog.remaining.length
          ? { remaining: prog.remaining.map((p) => p.file), text: `仍有 ${prog.remaining.length} 页未达标（阈值 ${current.threshold}），不得收工。` }
          : null,
        ...current, previewUrl: `${ROUTE}/preview.svg?id=${result.last.id}`,
      });
    }, 'jlc-sch: verify route');

    add(`${ROUTE}/preview.svg`, ['GET'], async (request) => {
      const current = loadState();
      const wanted = new URL(request.url).searchParams.get('id');
      const entry = wanted ? current.history.find((h) => h.id === wanted) : current.last;
      const id = entry?.id ?? (wanted || current.last?.id);
      const file = id ? join(workDir(), 'runs', `${id}.svg`) : null;
      if (!file || !existsSync(file)) {
        return new Response('no preview yet', { status: 404, headers: { 'content-type': 'text/plain' } });
      }
      return new Response(readFileSync(file), {
        status: 200,
        headers: { 'content-type': 'image/svg+xml; charset=utf-8', 'cache-control': 'no-store' },
      });
    }, 'jlc-sch: preview route');


    add(`${ROUTE}/todo/add`, ['POST'], async (request) => {
      let body = {};
      try { body = JSON.parse(await request.text()); } catch { return json(400, { ok: false, error: 'body 必须是 JSON' }); }
      const current = loadState();
      const path = String(body.path || '');
      const rule = String(body.rule || '');
      const message = String(body.message || '');
      if (!path || !rule || !message) return json(400, { ok: false, error: 'path / rule / message 必填' });
      const dup = current.todos.some((t) => !t.done && t.path === path && t.rule === rule && t.message === message);
      if (!dup) {
        current.todos.unshift({
          id: `t${Date.now().toString(36)}`,
          path, file: path.split(/[\\/]/).slice(-2).join('/'),
          rule, severity: String(body.severity || 'soft'), message,
          key: `${path}|${rule}|${String(body.refs || '') || message}`,
          refs: body.refs ? String(body.refs).split(',').filter(Boolean) : [],
          runId: body.runId || null, createdAt: new Date().toISOString(), done: false,
        });
        saveState(current);
      }
      return json(200, { ok: true, duplicate: dup, todos: current.todos });
    }, 'jlc-sch: todo add route');

    add(`${ROUTE}/todo/toggle`, ['POST'], async (request) => {
      let body = {};
      try { body = JSON.parse(await request.text()); } catch { return json(400, { ok: false, error: 'body 必须是 JSON' }); }
      const current = loadState();
      const item = current.todos.find((t) => t.id === body.id);
      if (!item) return json(404, { ok: false, error: '找不到该待办' });
      item.done = !!body.done;
      saveState(current);
      return json(200, { ok: true, todos: current.todos });
    }, 'jlc-sch: todo toggle route');

    add(`${ROUTE}/todo/remove`, ['POST'], async (request) => {
      let body = {};
      try { body = JSON.parse(await request.text()); } catch { return json(400, { ok: false, error: 'body 必须是 JSON' }); }
      const current = loadState();
      current.todos = current.todos.filter((t) => t.id !== body.id);
      saveState(current);
      return json(200, { ok: true, todos: current.todos });
    }, 'jlc-sch: todo remove route');

    add(`${ROUTE}/todo/clear`, ['POST'], async (request) => {
      let body = {};
      try { body = JSON.parse(await request.text()); } catch { body = {}; }
      const current = loadState();
      current.todos = body.doneOnly ? current.todos.filter((t) => !t.done) : [];
      saveState(current);
      return json(200, { ok: true, todos: current.todos });
    }, 'jlc-sch: todo clear route');

    add(`${ROUTE}/lock`, ['POST'], async (request) => {
      let body = {};
      try { body = JSON.parse(await request.text()); } catch { body = {}; }
      const current = loadState();
      if (body.action === 'clear') {
        try { clearReadonly(gateLockFile()); } catch { /* 忽略 */ }
        try { unlinkSync(gateLockFile()); } catch { /* 已不存在 */ }
        return json(200, { ok: true, gate: gateStatus(current) });
      }
      const lock = { hash: gateHash(current), at: new Date().toISOString(), threshold: current.threshold, ncPins: current.ncPins || '' };
      writeGateLock(lock);
      current.judgeHistory = [
        { hash: lock.hash.slice(0, 8), at: lock.at, threshold: current.threshold },
        ...(Array.isArray(current.judgeHistory) ? current.judgeHistory : []),
      ].slice(0, 5);
      saveState(current);
      return json(200, { ok: true, gate: gateStatus(current) });
    }, 'jlc-sch: lock route');

    add(`${ROUTE}/export.csv`, ['GET'], async () => {
      const current = loadState();
      const esc = (v) => {
        const t = String(v ?? '');
        return /[",\n]/.test(t) ? `"${t.replace(/"/g, '""')}"` : t;
      };
      const head = ['time', 'file', 'path', 'verdict', 'score', 'threshold', 'passed', 'hard', 'soft', 'ms', 'by_rule'];
      const rows = [head.join(',')];
      for (const h of current.history) {
        rows.push([
          h.at, h.file, h.path, h.verdict, h.score, h.threshold,
          h.passed ? 'PASS' : 'FAIL', h.hard, h.soft, h.durationMs ?? '',
          Object.entries(h.byRule || {}).map(([k, v]) => `${k}:${v}`).join(' '),
        ].map(esc).join(','));
      }
      return new Response('\ufeff' + rows.join('\r\n'), {
        status: 200,
        headers: { 'content-type': 'text/csv; charset=utf-8', 'content-disposition': 'attachment; filename="jlc-schematic-history.csv"' },
      });
    }, 'jlc-sch: export csv route');

    add(`${ROUTE}/export.md`, ['GET'], async () => {
      const current = loadState();
      const lines = [
        '# 嘉立创原理图核查记录',
        '',
        `- 通过分：${current.threshold}（硬违规必须为 0）`,
        `- 记录数：${current.history.length}`,
        '',
        '| 时间 | 页面 | 判定 | 分数 | 硬 | 软 | 耗时 |',
        '| --- | --- | --- | --- | --- | --- | --- |',
      ];
      for (const h of current.history) {
        lines.push(`| ${new Date(h.at).toLocaleString()} | ${h.file} | ${h.verdict.toUpperCase()} | ${h.score} | ${h.hard} | ${h.soft} | ${h.durationMs ?? '—'} ms |`);
      }
      return new Response(lines.join('\n'), {
        status: 200,
        headers: { 'content-type': 'text/markdown; charset=utf-8', 'content-disposition': 'attachment; filename="jlc-schematic-history.md"' },
      });
    }, 'jlc-sch: export md route');

    add(`${ROUTE}/report.json`, ['GET'], async (request) => {
      const current = loadState();
      const wanted = new URL(request.url).searchParams.get('id');
      const entry = wanted ? current.history.find((h) => h.id === wanted) : current.last;
      const id = entry?.id ?? (wanted || current.last?.id);
      const file = id ? join(workDir(), 'runs', `${id}.json`) : null;
      if (!file || !existsSync(file)) return json(404, { ok: false });
      return new Response(readFileSync(file), {
        status: 200,
        headers: { 'content-type': 'application/json; charset=utf-8' },
      });
    }, 'jlc-sch: report route');
  };

  const connection = ctx.get?.('connection');
  if (connection?.fetch?.register) {
    registerRoutes(connection);
  } else if (typeof ctx.inject === 'function') {
    ctx.inject(['connection'], (child) => {
      const late = child.get('connection');
      if (late?.fetch?.register) registerRoutes(late);
    });
  }

  const bindTools = () => {
    const jsonOutput = (_args, value) => [{ type: 'text', text: JSON.stringify(value, null, 2) }];

    // 手写完整 JSON Schema：打包安装后无法依赖 @deepseek-ai/dsh-tools 的解析路径
    const verifyTool = {
      name: 'jlc_schematic_verify',
      description:
        'Run the JLC/EasyEDA schematic reviewer over one schematic file and return verdict, score, hard/soft counts and the top findings. ' +
        'Use it after drawing or editing a schematic (or when the user asks whether a schematic is good enough). ' +
        'Pass the absolute path of the .esch2 page (or the .eprj3 project). A pass needs hard = 0 and score >= threshold.',
      parameters: {
        type: 'object',
        properties: {
          path: { type: 'string', description: 'Absolute path of the schematic file to audit.' },
        },
        required: ['path'],
        additionalProperties: false,
      },
      output: { schema: { type: 'object' }, render: jsonOutput },
      execute: async (args) => {
        const current = loadState();
        const result = runVerify(args.path, current);
        if (!result.ok) return { ok: false, error: result.error, stderr: result.stderr ?? null };
        current.last = result.last;
        current.history = [historyEntry(result.last), ...current.history.filter((h) => h.id !== result.last.id)]
          .slice(0, MAX_HISTORY);
        const addedTodos = absorbTodos(current, result.last);
        saveState(current);
        pruneHistory(current);
      compressHistory(current);
        const prog = markDone(current);
        return {
          ok: true,
          todosAdded: addedTodos,
          gate: result.gate,
          mustContinue: result.last.mustContinue,
          complete: result.last.complete,
          summary: result.last.summary,
          continueText: result.last.continueText,
          reminder: prog.remaining.length ? { remaining: prog.remaining.map((p) => p.file) } : null,
          progress: { total: prog.total, passed: prog.passed, remaining: prog.remaining.map((p) => p.file) },
          verdict: result.last.verdict,
          score: result.last.score,
          threshold: result.last.threshold,
          passed: result.last.passed,
          hard: result.last.hard,
          soft: result.last.soft,
          byRule: result.last.byRule,
          findings: result.last.findings,
          preview: result.last.svgPath,
          report: result.last.reportPath,
        };
      },
    };

    const todoTool = {
      name: 'jlc_schematic_todos',
      description:
        'Read or close the schematic review todos the plugin keeps. When the panel switch is on, jlc_schematic_verify adds a todo for every hard violation. ' +
        'After fixing an item, call this with action=done and its id, then re-run jlc_schematic_verify until hard = 0 and score >= threshold.',
      parameters: {
        type: 'object',
        properties: {
          action: { type: 'string', enum: ['list', 'done', 'clear_done'], description: 'list = pending items; done = mark one finished; clear_done = drop finished ones.' },
          id: { type: 'string', description: 'Todo id, required for action=done.' },
        },
        required: ['action'],
        additionalProperties: false,
      },
      output: { schema: { type: 'object' }, render: jsonOutput },
      execute: async (args) => {
        const current = loadState();
        if (args.action === 'done') {
          const item = current.todos.find((t) => t.id === args.id);
          if (!item) return { ok: false, error: `找不到待办 ${args.id}` };
          item.done = true;
          saveState(current);
          return { ok: true, closed: item.id, pending: current.todos.filter((t) => !t.done).length };
        }
        if (args.action === 'clear_done') {
          current.todos = current.todos.filter((t) => !t.done);
          saveState(current);
          return { ok: true, pending: current.todos.length };
        }
        return {
          ok: true,
          pending: current.todos.filter((t) => !t.done).length,
          items: current.todos.filter((t) => !t.done).map((t) => ({
            id: t.id, rule: t.rule, severity: t.severity, file: t.file, message: t.message, createdAt: t.createdAt,
          })),
        };
      },
    };

    for (const tool of [verifyTool, todoTool]) {
      try {
        ctx.effect(() => ctx.tools.register(tool), `jlc-sch: ${tool.name}`);
      } catch (error) {
        ctx.logger?.warn?.(`jlc-sch: register ${tool.name} failed: ${String(error?.message ?? error)}`);
      }
    }
  };
  bindTools();

}
