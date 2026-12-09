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
import { spawnSync } from 'node:child_process';
import { existsSync, mkdirSync, readFileSync, readdirSync, unlinkSync, writeFileSync } from 'node:fs';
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
  // 待办默认关闭：开启后才自动把硬违规沉淀成待办，并显示待办区块
  autoTodo: false,
  // 有意悬空的引脚模式，逗号分隔，如 J1.3,J*.4
  ncPins: '',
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
    return { ...DEFAULTS, ...raw, history: Array.isArray(raw.history) ? raw.history : [], todos: Array.isArray(raw.todos) ? raw.todos : [] };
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
  if (nc.length) {
    const cfgPath = join(runs, `${id}.config.json`);
    writeFileSync(cfgPath, JSON.stringify({ nc_patterns: nc }), 'utf8');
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
    metrics: report.metrics || {},
    findings: (report.findings || []).slice(0, 30).map((f) => ({ rule: f.rule, severity: f.severity, message: f.message })),
    svgPath,
    reportPath,
    durationMs: Date.now() - started,
    threshold: state.threshold,
    passed: (counts.hard ?? 1) === 0 && (report.score ?? 0) >= state.threshold,
  };
  return { ok: true, last };
}


/** 把一次审核里“必须修”的问题沉淀成待办；返回新增条数。 */
function absorbTodos(state, last) {
  const existing = new Set(state.todos.filter((t) => !t.done).map((t) => `${t.path}|${t.rule}|${t.message}`));
  let added = 0;
  for (const f of last.findings || []) {
    if (f.severity !== 'hard') continue;
    const key = `${last.path}|${f.rule}|${f.message}`;
    if (existing.has(key)) continue;
    existing.add(key);
    state.todos.unshift({
      id: `t${Date.now().toString(36)}${(added + 1).toString(36)}`,
      path: last.path,
      file: last.file,
      rule: f.rule,
      severity: f.severity,
      message: f.message,
      runId: last.id,
      createdAt: new Date().toISOString(),
      done: false,
    });
    added += 1;
  }
  state.todos = state.todos.slice(0, 200);
  return added;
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

function historyEntry(last) {
  return {
    id: last.id, at: last.at, path: last.path, file: last.file,
    verdict: last.verdict, score: last.score, hard: last.hard, soft: last.soft,
    byRule: last.byRule, passed: last.passed, threshold: last.threshold,
    durationMs: last.durationMs,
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
      if (typeof body.autoTodo === 'boolean') next.autoTodo = body.autoTodo;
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
      const addedTodos = current.autoTodo ? absorbTodos(current, result.last) : 0;
      saveState(current);
      pruneHistory(current);
      return json(200, { ok: true, todosAdded: addedTodos, ...current, previewUrl: `${ROUTE}/preview.svg?id=${result.last.id}` });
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
          runId: body.runId || null, createdAt: new Date().toISOString(), done: false,
        });
        current.todos = current.todos.slice(0, 200);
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

  const bindTool = async () => {
    try {
      const { defineTool } = await import('@deepseek-ai/dsh-tools');
      const tool = defineTool({
        name: 'jlc_schematic_verify',
        description:
          'Run the JLC/EasyEDA schematic reviewer over one schematic file and return verdict, score, hard/soft counts and the top findings. ' +
          'Use it after drawing or editing a schematic (or when the user asks whether a schematic is good enough). ' +
          'Pass the absolute path of the .esch2 page (or the .eprj3 project). A pass needs hard = 0 and score >= threshold.',
        parameters: {
          path: { type: 'string', required: true, description: 'Absolute path of the schematic file to audit.' },
        },
        output: {
          schema: { type: 'json' },
          render: (_args, value) => [{ type: 'text', text: JSON.stringify(value, null, 2) }],
        },
        async execute(args) {
          const current = loadState();
          const result = runVerify(args.path, current);
          if (!result.ok) return { ok: false, error: result.error, stderr: result.stderr ?? null };
          current.last = result.last;
          current.history = [historyEntry(result.last), ...current.history.filter((h) => h.id !== result.last.id)]
            .slice(0, MAX_HISTORY);
          const addedTodos = current.autoTodo ? absorbTodos(current, result.last) : 0;
          saveState(current);
          pruneHistory(current);
          return {
            ok: true,
            todosAdded: addedTodos,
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
      });
      ctx.effect(() => ctx.tools.register(tool), 'jlc-sch: verify tool');

      // 待办工具：让 AI 在同一个 turn 里自己取待办、改完后勾销，不必等人转述
      const todoTool = defineTool({
        name: 'jlc_schematic_todos',
        description:
          'Read or close the schematic review todos the plugin keeps. When the panel switch is on, jlc_schematic_verify adds a todo for every hard violation. ' +
          'After fixing an item, call this with action=done and its id, then re-run jlc_schematic_verify until hard = 0 and score >= threshold.',
        parameters: {
          action: { type: 'string', enum: ['list', 'done', 'clear_done'], required: true, description: 'list = pending items; done = mark one finished; clear_done = drop finished ones.' },
          id: { type: 'string', description: 'Todo id, required for action=done.' },
        },
        output: {
          schema: { type: 'json' },
          render: (_args, value) => [{ type: 'text', text: JSON.stringify(value, null, 2) }],
        },
        async execute(args) {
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
      });
      ctx.effect(() => ctx.tools.register(todoTool), 'jlc-sch: todos tool');
    } catch (error) {
      ctx.logger?.warn?.(`jlc-sch: tool registration skipped: ${String(error?.message ?? error)}`);
    }
  };
  void bindTool();
}
