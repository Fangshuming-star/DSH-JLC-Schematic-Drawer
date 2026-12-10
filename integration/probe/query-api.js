#!/usr/bin/env node
/**
 * query-api.js —— 沙箱内**不启动编辑器**查询嘉立创EDA API 参考。
 *
 * 两条被沙箱挡住的常规路径：
 *   1) `lceda-pro doc api` —— `lceda-pro.exe` 会先启动整个 Electron 应用（写 Documents/LCEDA-Pro/logs
 *      被拒 → 挂住/弹「文件权限不足」），所以 CLI 命令在本会话一律不可用。
 *   2) 以子进程跑 pro-api 的 cli.js —— 本会话 node 再 spawn 子进程返回 EPERM。
 * 因此本脚本**纯进程内**读 `assets/pro-api/<ver>/api-types.schema.json`（723 个 $defs，
 * 每个方法带 x-itemType:"method" / $comment / $ref 参数 / returns / x-remarks），
 * 与 `doc api` 的数据源是同一份，只是不做展示层包装。
 *
 * 用法：
 *   node integration/probe/query-api.js list
 *   node integration/probe/query-api.js class <类型名>
 *   node integration/probe/query-api.js method <类名> <方法名>
 *   node integration/probe/query-api.js search <关键字>
 */
'use strict';
const fs = require('fs');
const path = require('path');

const APP = 'D:/Program Files/Jia_Li_Chuang/lceda-pro/resources/app';
const PRO_API_DIR = path.join(APP, 'assets', 'pro-api');

function pickSchema() {
  const vers = fs.readdirSync(PRO_API_DIR).filter((d) =>
    fs.existsSync(path.join(PRO_API_DIR, d, 'api-types.schema.json'))
  );
  if (!vers.length) throw new Error('找不到 assets/pro-api/*/api-types.schema.json，安装目录变了？');
  return { file: path.join(PRO_API_DIR, vers[0], 'api-types.schema.json'), ver: vers[0] };
}

const { file, ver } = pickSchema();
const SCHEMA = JSON.parse(fs.readFileSync(file, 'utf8'));
const DEFS = SCHEMA.$defs || {};

function resolve(ref) {
  if (!ref || typeof ref !== 'string') return null;
  const name = ref.replace(/^#\/\$defs\//, '');
  const d = DEFS[name];
  return d ? { name, def: d } : { name, def: null };
}

/** 把 schema 节点整理成便于人读的字段表 */
function describe(def, depth = 0) {
  if (!def) return { type: '(unresolved)' };
  if (def.$ref) {
    const r = resolve(def.$ref);
    if (r && r.def) {
      const inner = describe(r.def, depth + 1);
      return { ref: r.name, ...inner };
    }
    return { ref: def.$ref };
  }
  const out = {};
  if (def['x-tsType']) out.type = def['x-tsType'];
  else if (def.type) out.type = def.type;
  if (def.$comment) out.comment = String(def.$comment).split('\n')[0];
  if (def.required) out.required = def.required;
  if (def.properties && depth < 3) {
    out.fields = {};
    for (const [k, v] of Object.entries(def.properties)) {
      if (v && v['x-itemType'] === 'method') continue;
      out.fields[k] = describe(v, depth + 1);
    }
  }
  if (def.allOf && depth < 3) {
    out.allOf = def.allOf.map((x) => describe(x, depth + 1));
  }
  if (def.values) out.values = def.values;
  return out;
}

function methodsOf(def) {
  const p = (def && def.properties) || {};
  return Object.entries(p)
    .filter(([, v]) => v && v['x-itemType'] === 'method')
    .map(([name, v]) => ({
      name,
      summary: v.$comment || '',
      async: v['x-async'] === true,
      visibility: v['x-visibility'],
      params: Object.entries(v.properties || {}).map(([pn, pv]) => ({
        name: pn,
        ...describe(pv),
        required: Array.isArray(v.required) && v.required.includes(pn),
      })),
      returns: v.returns ? describe(v.returns) : undefined,
      remarks: v['x-remarks'],
      recommendedFor: v['x-recommendedFor'],
    }));
}

const [cmd, a1, a2] = process.argv.slice(2);

if (!cmd || cmd === 'list') {
  console.log(JSON.stringify({
    source: `pro-api ${ver}`,
    count: Object.keys(DEFS).length,
    types: Object.keys(DEFS).sort(),
  }, null, 1));
} else if (cmd === 'class') {
  if (!a1) throw new Error('用法：query-api.js class <类型名>');
  const def = DEFS[a1];
  if (!def) {
    const near = Object.keys(DEFS).filter((k) => k.toLowerCase().includes(a1.toLowerCase())).slice(0, 10);
    console.log(JSON.stringify({ error: 'not found', name: a1, didYouMean: near }, null, 1));
    process.exit(1);
  }
  const methods = methodsOf(def);
  console.log(JSON.stringify({
    name: a1,
    comment: def.$comment,
    remarks: def['x-remarks'],
    visibility: def['x-visibility'],
    kind: methods.length ? 'class' : (def.properties ? 'interface/type' : 'other'),
    methods: methods.length ? methods.map((m) => ({ name: m.name, summary: m.summary, async: m.async })) : undefined,
    fields: methods.length ? undefined : describe(def, 1),
  }, null, 1));
} else if (cmd === 'method') {
  if (!a1 || !a2) throw new Error('用法：query-api.js method <类名> <方法名>');
  const def = DEFS[a1];
  if (!def) {
    console.log(JSON.stringify({ error: 'class not found', name: a1 }, null, 1));
    process.exit(1);
  }
  const m = methodsOf(def).find((x) => x.name === a2);
  if (!m) {
    console.log(JSON.stringify({
      error: 'method not found', className: a1, methodName: a2,
      available: methodsOf(def).map((x) => x.name),
    }, null, 1));
    process.exit(1);
  }
  console.log(JSON.stringify({ className: a1, methodName: a2, ...m }, null, 1));
} else if (cmd === 'search') {
  if (!a1) throw new Error('用法：query-api.js search <关键字>');
  const re = new RegExp(a1, 'i');
  const hits = [];
  for (const [name, def] of Object.entries(DEFS)) {
    const ms = methodsOf(def).filter((m) => re.test(m.name) || re.test(m.summary || ''));
    const nameHit = re.test(name) || re.test(String(def.$comment || ''));
    if (!nameHit && !ms.length) continue;
    hits.push({
      type: name,
      comment: def.$comment,
      methods: ms.map((m) => m.name),
    });
  }
  console.log(JSON.stringify({ query: a1, total: hits.length, hits: hits.slice(0, 60) }, null, 1));
} else {
  console.error('未知子命令：' + cmd);
  process.exit(2);
}
