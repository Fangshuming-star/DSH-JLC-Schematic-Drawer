#!/usr/bin/env node
/**
 * emit-check.js —— 对 `schopt draw emit` 产出的 apply JS 做**离线契约体检**。
 *
 * 不连 EDA、不写任何东西：只按已验证的真实签名（docs/EDA-WRITE-PATH.md）核对生成代码。
 * 用途：draw emit 修好之前，先挡住「字段名错 / 坐标形状错 / 网络名乱传」这类静默失败。
 *
 * 用法：node integration/probe/emit-check.js out/fixer2/SCH10_apply_f2.js
 * 退出码：0 = 无 hard 问题；1 = 有 hard 问题；2 = 用法错误
 */
'use strict';
const fs = require('fs');

const file = process.argv[2];
if (!file) {
  console.error('用法：node integration/probe/emit-check.js <apply.js>');
  process.exit(2);
}
const src = fs.readFileSync(file, 'utf8');

const hard = [];
const soft = [];
const facts = {};

function add(list, id, msg, fix) {
  list.push({ id, severity: list === hard ? 'hard' : 'soft', problem: msg, requiredFix: fix });
}

// ---- 1. 字段名：wire.add 的坐标字段是 line，不是 points ----
if (/\bpoints\s*:/.test(src)) {
  add(hard, 'E1-WRONG-FIELD',
    'wire.add options 用了 points 字段；真实签名是 ISCH_SourcePrimitiveWireAddOptions.line',
    '把 `points: pts` 改成 `line: flatten(pts)`（点对数组要摊平成 [x1,y1,x2,y2,...]）');
}
facts.hasLineField = /\bline\s*:/.test(src);

// ---- 2. API 名字空间：扩展里是 eda.*，不是 lceda.* ----
if (/\blceda\./.test(src)) {
  add(hard, 'E2-WRONG-NAMESPACE',
    '代码调 lceda.sch_*；编辑器扩展与 CLI 沙盒暴露的是 eda.*（lceda 不是全局名）',
    '把 lceda. 换成 eda.（外部调用走 external.reveWriter.apply 时则整段不放在 CLI 里）');
}

// ---- 3. wire.add 必须带 identity 三段 ----
const hasIdentity = ['projectId', 'schematicName', 'pageName'].every((k) => new RegExp(k).test(src));
if (!hasIdentity) {
  add(hard, 'E3-NO-IDENTITY',
    '缺 projectId / schematicName / pageName；源数据接口没有「当前图页」隐式上下文',
    '恒有 {projectId, schematicName, pageName} 三键随每次调用传入');
}
facts.hasIdentity = hasIdentity;

// ---- 4. net 只能对 wire_named=true 传 ----
if (/net\s*:\s*op\.net\s*\|\|\s*''/.test(src) && !/wire_named/.test(src)) {
  add(hard, 'E4-NET-ALWAYS',
    "无条件传 net: op.net || ''；给导线写网络名会直接改网络归属",
    "改成 net: op.wire_named === true ? (op.net || '') : undefined（不传该键）");
}
facts.netGated = /wire_named/.test(src);

// ---- 5. 落盘等待 ----
facts.hasPersist = /waitForPersistReady/.test(src);
if (!facts.hasPersist) {
  add(hard, 'E5-NO-PERSIST', '没有 waitForPersistReady；内存 ok 不代表磁盘最新，回读会读到旧文件',
    '循环后调用 eda.sch_SourceDocument.waitForPersistReady({projectId, timeoutMs})');
}

// ---- 6. 结果判定：真实返回是 {ok,value} / {ok,error} ----
facts.checksOk = /\br\s*&&\s*r\.ok|\br\.ok\b/.test(src);
if (!facts.checksOk) {
  add(soft, 'E6-NO-OK-CHECK', '没检查返回值 r.ok；写接口失败不抛异常，只回 {ok:false,error}', '逐次判 r.ok 并把 r.error.code 记进 errors');
}

// ---- 7. OPS 里的坐标形状 ----
const m = src.match(/const OPS = (\[[\s\S]*?\]);/);
if (!m) {
  add(soft, 'E7-NO-OPS', '没能从文件里抽出 const OPS = [...]; 跳过坐标体检', '确认 emit 仍按 const OPS = [...] 输出');
} else {
  try {
    const ops = JSON.parse(m[1]);
    facts.ops = ops.length;
    const shapes = {};
    let loose = 0;
    for (const op of ops) {
      const segs = op.wire ? [op.wire] : [...(op.spine ? [op.spine] : []), ...(op.drops || [])];
      for (const s of segs) {
        const shape = Array.isArray(s) && Array.isArray(s[0])
          ? (s[0].length === 2 ? 'pairs' : 'segments')
          : 'flat';
        shapes[shape] = (shapes[shape] || 0) + 1;
        if (shape === 'pairs') loose++;
      }
    }
    facts.wireShapes = shapes;
    if (loose) {
      add(soft, 'E7-PAIRS-SHAPE',
        `有 ${loose} 段线是点对数组 [[x,y],[x,y]]；API 的 line 只接受扁平 [x,y,...] 或分段扁平，点对数组会被当零长度线段跳过`,
        '在发请求前摊平：pairs.flat()');
    }
    // 每条 op 是否真能落到东西
    const empty = ops.filter((op) => !op.wire && !op.spine && !(op.drops || []).length && !op.label && !(op.delete_labels || []).length && !op.delete_label);
    if (empty.length) add(soft, 'E8-EMPTY-OPS', `${empty.length} 个 op 不带任何动作`, '出计划时过滤掉空 op');
  } catch (e) {
    add(soft, 'E7-BAD-JSON', 'OPS 不是合法 JSON：' + String(e.message), '检查 emit 的 JSON 序列化');
  }
}

const verdict = hard.length ? 'FAIL' : (soft.length ? 'PASS_WITH_WARNINGS' : 'PASS');
console.log(JSON.stringify({ file, verdict, hardCount: hard.length, softCount: soft.length, facts, hard, soft }, null, 1));
process.exit(hard.length ? 1 : 0);
