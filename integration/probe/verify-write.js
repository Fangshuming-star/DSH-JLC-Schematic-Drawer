#!/usr/bin/env node
/**
 * verify-write.js —— 落图后的**磁盘回读**判据。
 *
 * 写接口 ok:true 只代表进了 Source，能不能算数要看磁盘。本脚本只读 .esch2，
 * 不碰工程、不启动 EDA：
 *   - 统计 LINE（导线线段）与 NET 属性（网络标签）数量
 *   - --wire x1,y1,x2,y2     校验某段线是否存在（端点必须完全一致，两个方向都比）
 *   - --label-gone nl:ID     校验某标签 id 是否已不在文件里
 *   - --label-present nl:ID  校验某标签 id 仍在
 *
 * 用法示例：
 *   node integration/probe/verify-write.js archive/probe/revE-backup/sch/穿针引线主控板_RevE/SCH10_ToF_电平.esch2 \
 *        --wire 75,-346,138.667,-346 --label-gone nl:a2598cc546194137
 *
 * 注意：坐标按**文件原值**比对（schopt 解析的也是原值），不做 Y 取反。
 */
'use strict';
const fs = require('fs');

const argv = process.argv.slice(2);
const file = argv[0];
if (!file || file.startsWith('--')) {
  console.error('用法：node integration/probe/verify-write.js <page.esch2> [--wire x1,y1,x2,y2] [--label-gone nl:ID] [--label-present nl:ID]');
  process.exit(2);
}

function opt(name) {
  const i = argv.indexOf(name);
  return i >= 0 ? argv[i + 1] : undefined;
}

const text = fs.readFileSync(file, 'utf8');

// 记录行形如： {"type":"LINE",...}||{...payload...}|
const lines = [];
const attrs = [];
let netLabels = 0;

for (const raw of text.split(/\r?\n/)) {
  const bar = raw.indexOf('||');
  if (bar < 0) continue;
  let head;
  try {
    head = JSON.parse(raw.slice(0, bar));
  } catch {
    continue;
  }
  if (head.type === 'LINE') {
    const body = raw.slice(bar + 2).replace(/\|\s*$/, '');
    let p;
    try {
      p = JSON.parse(body);
    } catch {
      continue;
    }
    lines.push({
      id: head.id,
      group: head.lineGroup || p.lineGroup,
      a: [Number(p.startX), Number(p.startY)],
      b: [Number(p.endX), Number(p.endY)],
    });
  } else if (head.type === 'ATTR') {
    const body = raw.slice(bar + 2).replace(/\|\s*$/, '');
    let p;
    try {
      p = JSON.parse(body);
    } catch {
      continue;
    }
    if (String(p.key || '').toUpperCase() === 'NET') {
      netLabels += 1;
      attrs.push({ id: head.id, key: p.key, value: p.value, x: p.x, y: p.y });
    }
  }
}

const groups = new Set(lines.map((l) => l.group).filter(Boolean));

const report = {
  file,
  lines: lines.length,
  wireGroups: groups.size,
  netLabels,
  bytes: fs.statSync(file).size,
  checks: [],
  ok: true,
};

function eq(a, b) {
  return Math.abs(a - b) < 1e-6;
}

const wireSpec = opt('--wire');
if (wireSpec) {
  const [x1, y1, x2, y2] = wireSpec.split(',').map(Number);
  const hit = lines.find(
    (l) =>
      (eq(l.a[0], x1) && eq(l.a[1], y1) && eq(l.b[0], x2) && eq(l.b[1], y2)) ||
      (eq(l.a[0], x2) && eq(l.a[1], y2) && eq(l.b[0], x1) && eq(l.b[1], y1))
  );
  report.checks.push({
    check: 'wire', expect: wireSpec, found: !!hit,
    lineId: hit ? hit.id : null, group: hit ? hit.group : null,
  });
  if (!hit) report.ok = false;
}

const gone = opt('--label-gone');
if (gone) {
  const id = gone.replace(/^nl:/, '');
  const still = attrs.find((a) => a.id === id || ('nl:' + a.id) === gone);
  report.checks.push({ check: 'label-gone', expect: gone, found: !!still, stillPresent: !!still });
  if (still) report.ok = false;
}

const present = opt('--label-present');
if (present) {
  const id = present.replace(/^nl:/, '');
  const hit = attrs.find((a) => a.id === id || ('nl:' + a.id) === present);
  report.checks.push({ check: 'label-present', expect: present, found: !!hit });
  if (!hit) report.ok = false;
}

console.log(JSON.stringify(report, null, 1));
process.exit(report.ok ? 0 : 1);
