#!/usr/bin/env node
/**
 * make-call.js —— 生成给 `lceda-pro invoke --code-file` 用的调用脚本。
 *
 * 为什么生成而不是手写：CLI 沙盒里没有 fs，ops 只能内联进代码；
 * 直接把大 JSON 塞进 --code 会撞 Windows ~32KB 命令行上限，必须走 --code-file。
 *
 * 用法：
 *   node integration/probe/make-call.js <apply.js|plan.json> \
 *        --project <工程uuid> --schematic <原理图名> --page <图页名> \
 *        [--first N]            # 只取前 N 条 op（首跑单步实测用）
 *        [--y-sign -1|1]        # 默认 -1
 *        [--dry-run]            # 默认 true；真写要显式 --no-dry-run
 *        [--timeout 60000]
 *        --out <call.js>
 *
 * 产物是一段 **async 函数体**：用 return 回传值，参数走 __CLI__.args（本脚本不用 args）。
 */
'use strict';
const fs = require('fs');

const argv = process.argv.slice(2);
const src = argv[0];
if (!src) {
  console.error('用法见文件头注释');
  process.exit(2);
}
function opt(name, dflt) {
  const i = argv.indexOf(name);
  return i >= 0 ? argv[i + 1] : dflt;
}
function flag(name, dflt) {
  if (argv.includes('--' + name)) return true;
  if (argv.includes('--no-' + name)) return false;
  return dflt;
}

const projectId = opt('--project');
const schematicName = opt('--schematic');
const pageName = opt('--page');
const out = opt('--out');
if (!projectId || !schematicName || !pageName || !out) {
  console.error('缺 --project / --schematic / --page / --out');
  process.exit(2);
}

const text = fs.readFileSync(src, 'utf8');
let ops;
let header = {};

if (/\.json$/i.test(src)) {
  const j = JSON.parse(text);
  ops = j.ops || j;
  header = j.header || {};
} else {
  const m = text.match(/const OPS = (\[[\s\S]*?\]);/);
  if (!m) {
    console.error('从 ' + src + ' 里找不到 const OPS = [...];');
    process.exit(2);
  }
  ops = JSON.parse(m[1]);
  const h = text.match(/const H = (\{[\s\S]*?\});/);
  if (h) {
    try {
      header = JSON.parse(h[1]);
    } catch {
      header = {};
    }
  }
}

const first = Number(opt('--first', '0'));
if (first > 0) ops = ops.slice(0, first);

const ySign = Number(opt('--y-sign', '-1')) < 0 ? -1 : 1;
const dryRun = flag('dry-run', true);
const persistTimeoutMs = Number(opt('--timeout', '60000'));

// 提醒：工程/图页名与 plan 头不一致时不要静默覆盖
const warn = [];
if (header.projectId && header.projectId !== projectId) warn.push('projectId 与 apply.js 头部不同');
if (header.schematicName && header.schematicName !== schematicName) warn.push('schematicName 与头部不同');
if (header.pageName && header.pageName !== pageName) warn.push('pageName 与头部不同');

const payload = {
  projectId,
  schematicName,
  pageName,
  ops,
  ySign,
  dryRun,
  persistTimeoutMs,
};

const code = `// 由 integration/probe/make-call.js 生成：${src} → ${ops.length} ops，dryRun=${dryRun}
${warn.length ? '// 注意：' + warn.join('；') + '\n' : ''}const input = ${JSON.stringify(payload)};
if (typeof external === 'undefined' || !external.reveWriter) {
  return { ok: false, error: 'external.reveWriter 不可达：扩展没装载，或当前沙盒没有 external' };
}
return await external.reveWriter.apply(input);
`;

fs.writeFileSync(out, code, 'utf8');
console.log(JSON.stringify({
  ok: true, out, ops: ops.length, dryRun, ySign,
  warnings: warn,
  bytes: Buffer.byteLength(code, 'utf8'),
  next: `lceda-pro invoke --session <id> --code-file ${out}`,
}, null, 1));
