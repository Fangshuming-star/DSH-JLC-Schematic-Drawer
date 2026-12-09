/**
 * Host half of dsh-jlc-schematic-drawer.
 *
 * Responsibilities:
 *  - run the vendored `schopt` engine against one EasyEDA project/page;
 *  - keep the last verdict plus the user's pass threshold and two switches;
 *  - expose that state to the Client panel over package-private HTTP routes;
 *  - expose the same operation to the Agent as a tool, so the AI can verify and
 *    self-correct a schematic it just drew.
 */
import { spawnSync } from 'node:child_process';
import { existsSync, mkdirSync, readFileSync, writeFileSync } from 'node:fs';
import { homedir } from 'node:os';
import { dirname, isAbsolute, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const HERE = dirname(fileURLToPath(import.meta.url));
const ENGINE_DIR = join(HERE, 'engine');
const ROUTE = '/api/jlc-sch';

const DEFAULTS = {
  threshold: 85,
  // 默认：达到阈值就直接继续画，不再等用户确认
  autoProceed: true,
  // 默认：不打断会话；打开后先展示预览等用户点“通过”
  allowReview: false,
};

function stateFile() {
  const home = process.env.DSH_HOME || join(homedir(), '.dsh');
  return join(home, 'jlc-schematic-drawer', 'state.json');
}

function loadState() {
  try {
    const raw = JSON.parse(readFileSync(stateFile(), 'utf8'));
    return { ...DEFAULTS, ...raw, last: raw.last ?? null };
  } catch {
    return { ...DEFAULTS, last: null };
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

/** Run `python -m schopt verify <file>` and return a compact summary. */
function runVerify(inputPath, state) {
  if (!inputPath || !isAbsolute(inputPath)) {
    return { ok: false, error: '需要一个绝对路径（.esch2 / .eprj3 / .eprj2 / .epru）' };
  }
  if (!existsSync(inputPath)) return { ok: false, error: `文件不存在：${inputPath}` };
  const work = dirname(stateFile());
  mkdirSync(work, { recursive: true });
  const reportPath = join(work, 'last-report.json');
  const svgPath = join(work, 'last-preview.svg');
  const started = Date.now();
  const proc = spawnSync(pickPython(), ['-m', 'schopt', 'verify', inputPath, '-o', reportPath, '--svg', svgPath], {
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
  const byRule = counts.by_rule || {};
  const last = {
    at: new Date().toISOString(),
    path: inputPath,
    verdict: report.verdict,
    score: report.score,
    hard: counts.hard ?? 0,
    soft: counts.soft ?? 0,
    byRule,
    metrics: report.metrics || {},
    findings: (report.findings || []).slice(0, 30).map((f) => ({
      rule: f.rule, severity: f.severity, message: f.message,
    })),
    svgPath,
    reportPath,
    durationMs: Date.now() - started,
    threshold: state.threshold,
    passed: (counts.hard ?? 1) === 0 && (report.score ?? 0) >= state.threshold,
  };
  return { ok: true, last };
}

export const inject = ['tools'];

export function apply(ctx) {
  const state = loadState();

  const registerRoutes = (conn) => {
    const add = (path, methods, fn, label) =>
      ctx.effect(() => conn.fetch.register({ path, methods, requestBody: 'buffered', fetch: fn }), label);

    add(`${ROUTE}/state`, ['GET'], async () => {
      const current = loadState();
      return json(200, { ...current, previewUrl: current.last ? `${ROUTE}/preview.svg?v=${encodeURIComponent(current.last.at)}` : null });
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
      saveState(current);
      return json(200, { ok: true, ...current, previewUrl: `${ROUTE}/preview.svg?v=${encodeURIComponent(result.last.at)}` });
    }, 'jlc-sch: verify route');

    add(`${ROUTE}/preview.svg`, ['GET'], async () => {
      const current = loadState();
      if (!current.last?.svgPath || !existsSync(current.last.svgPath)) {
        return new Response('no preview yet', { status: 404, headers: { 'content-type': 'text/plain' } });
      }
      return new Response(readFileSync(current.last.svgPath), {
        status: 200,
        headers: { 'content-type': 'image/svg+xml; charset=utf-8', 'cache-control': 'no-store' },
      });
    }, 'jlc-sch: preview route');

    add(`${ROUTE}/report.json`, ['GET'], async () => {
      const current = loadState();
      if (!current.last?.reportPath || !existsSync(current.last.reportPath)) return json(404, { ok: false });
      return new Response(readFileSync(current.last.reportPath), {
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

  // Agent tool：AI 画完图后自己跑一遍，拿到 verdict/score/建议再决定是否继续改图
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
          saveState(current);
          return {
            ok: true,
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
    } catch (error) {
      ctx.logger?.warn?.(`jlc-sch: tool registration skipped: ${String(error?.message ?? error)}`);
    }
  };
  void bindTool();
}
