#!/usr/bin/env node
/**
 * selftest.js —— 用假 `eda` 把 rev-e-writer 的逻辑跑一遍，不需要编辑器。
 *
 * 覆盖：坐标规整（点对/扁平/分段）、ySign、net 门控、nl: 前缀剥离、
 *      addNetLabel 的 Y 翻转、失败累积、waitForPersistReady 调用、dryRun 不写。
 *
 * 用法：node integration/probe/selftest.js
 * 退出码：0 全过；1 有失败
 */
'use strict';
const fs = require('fs');
const path = require('path');

const ENTRY = path.join(__dirname, '..', 'rev-e-writer', 'js', 'index.js');
const src = fs.readFileSync(ENTRY, 'utf8');

let registered = null;
const calls = [];

function makeEda(failOn = () => false) {
  const eda = {
    sys_ExternalApi: {
      register(ns, name, fn, help) {
        registered = { ns, name, fn, help };
      },
    },
    sch_SourcePrimitiveWire: {
      async add(o) {
        calls.push({ api: 'wire.add', o });
        return failOn('wire.add', o)
          ? { ok: false, error: { code: 'WIRE_GEOMETRY_INVALID', message: 'boom' } }
          : { ok: true, value: { primitiveId: 'p' + calls.length, net: o.net || '' } };
      },
    },
    sch_SourcePrimitiveAttribute: {
      async removeNetLabel(o) {
        calls.push({ api: 'removeNetLabel', o });
        return failOn('removeNetLabel', o)
          ? { ok: false, error: { code: 'PRIMITIVE_NOT_FOUND', message: 'no such label' } }
          : { ok: true, value: {} };
      },
      async addNetLabel(o) {
        calls.push({ api: 'addNetLabel', o });
        return failOn('addNetLabel', o)
          ? { ok: false, error: { code: 'NET_INVALID', message: 'bad net' } }
          : { ok: true, value: { primitiveId: 'nl1' } };
      },
    },
    sch_SourceDocument: {
      async waitForPersistReady(o) {
        calls.push({ api: 'waitForPersistReady', o });
        return { ok: true, value: null };
      },
    },
  };
  return eda;
}

function load(failOn) {
  registered = null;
  calls.length = 0;
  const eda = makeEda(failOn);
  new Function('eda', 'console', src)(eda, { error() {}, log() {}, warn() {} });
  return { eda, reg: registered };
}

const results = [];
function check(name, cond, detail) {
  results.push({ name, pass: !!cond, detail });
}

const BASE = { projectId: 'PROJ', schematicName: 'SCH', pageName: 'P1' };

(async function main() {
  // ---- T1: 点对数组 → 扁平 line，ySign 默认 -1（取反）----
  {
    const { reg } = load();
    const out = await reg.fn({
      ...BASE, dryRun: true,
      ops: [{ wire: [[75, -346], [138.667, -346]], net: 'N1' }],
    });
    const sent = out.sent[0];
    check('T1 dryRun 不写 Source', calls.length === 0, `calls=${calls.length}`);
    check('T1 点对摊平成 line', JSON.stringify(sent.options.line) === JSON.stringify([75, 346, 138.667, 346]), sent.options.line);
    check('T1 未 wire_named 不传 net', !('net' in sent.options) || sent.options.net === undefined, sent.options);
    check('T1 shape 标记为 pairs', sent.shape === 'pairs', sent.shape);
  }

  // ---- T2: wire_named=true 才传 net ----
  {
    const { reg } = load();
    const out = await reg.fn({
      ...BASE, dryRun: true,
      ops: [{ wire: [[0, 0], [10, 0]], net: 'I2C_SCL', wire_named: true }],
    });
    check('T2 wire_named 传 net', out.sent[0].options.net === 'I2C_SCL', out.sent[0].options.net);
  }

  // ---- T3: 已扁平输入原样保留（只是 Y 取反）----
  {
    const { reg } = load();
    const out = await reg.fn({ ...BASE, dryRun: true, ops: [{ wire: [0, 10, 20, 10] }] });
    check('T3 扁平输入', JSON.stringify(out.sent[0].options.line) === JSON.stringify([0, -10, 20, -10]), out.sent[0].options.line);
    check('T3 shape flat', out.sent[0].shape === 'flat', out.sent[0].shape);
  }

  // ---- T4: ySign=1 不取反 ----
  {
    const { reg } = load();
    const out = await reg.fn({ ...BASE, dryRun: true, ySign: 1, ops: [{ wire: [[75, -346], [138, -346]] }] });
    check('T4 ySign=1 原样', JSON.stringify(out.sent[0].options.line) === JSON.stringify([75, -346, 138, -346]), out.sent[0].options.line);
  }

  // ---- T5: 真写路径：计数 + removeNetLabel 去前缀 + addNetLabel Y 翻转 + persist ----
  {
    const { reg } = load();
    const out = await reg.fn({
      ...BASE,
      ops: [{
        wire: [[10, 20], [30, 20]],
        net: 'GND',
        delete_label: { id: 'nl:abc123' },
        delete_labels: [{ id: 'nl:def456' }],
        label: { net: 'VCC', x: 5, y: -7 },
      }],
    });
    check('T5 wires=1', out.wires === 1, out.wires);
    check('T5 labelsRemoved=2', out.labelsRemoved === 2, out.labelsRemoved);
    check('T5 labelsAdded=1', out.labelsAdded === 1, out.labelsAdded);
    const rm = calls.filter((c) => c.api === 'removeNetLabel');
    check('T5 primitiveId 去 nl: 前缀', rm.every((c) => !String(c.o.primitiveId).startsWith('nl:')), rm.map((c) => c.o.primitiveId));
    const an = calls.find((c) => c.api === 'addNetLabel');
    check('T5 addNetLabel Y 取反', an && an.o.y === 7, an && an.o);
    check('T5 调用了 waitForPersistReady', calls.some((c) => c.api === 'waitForPersistReady'), null);
    check('T5 每次调用都带三段标识',
      calls.filter((c) => c.api !== 'waitForPersistReady').every((c) => c.o.projectId === 'PROJ' && c.o.schematicName === 'SCH' && c.o.pageName === 'P1'),
      null);
    check('T5 顺序：线 → 删 → 加',
      calls.map((c) => c.api).join('>') === 'wire.add>removeNetLabel>removeNetLabel>addNetLabel>waitForPersistReady',
      calls.map((c) => c.api));
  }

  // ---- T6: 失败累积，ok=false，但不中断 ----
  {
    const { reg } = load((api) => api === 'wire.add');
    const out = await reg.fn({
      ...BASE,
      ops: [{ wire: [[0, 0], [10, 0]] }, { wire: [[0, 10], [10, 10]], delete_label: { id: 'nl:x' } }],
    });
    check('T6 ok=false', out.ok === false, out.ok);
    check('T6 两条 wire 都尝试', calls.filter((c) => c.api === 'wire.add').length === 2, null);
    check('T6 错误带 code', out.errors.some((e) => e.error && e.error.code === 'WIRE_GEOMETRY_INVALID'), out.errors.map((e) => e.error && e.error.code));
    check('T6 失败后仍删标签', out.labelsRemoved === 1, out.labelsRemoved);
  }

  // ---- T7: 缺三段标识直接拒 ----
  {
    const { reg } = load();
    const out = await reg.fn({ ops: [] });
    check('T7 缺标识返回 ok=false', out.ok === false && /必填/.test(out.error || ''), out.error);
  }

  // ---- T8: 非法线段不写，记 BAD_LINE ----
  {
    const { reg } = load();
    const out = await reg.fn({ ...BASE, ops: [{ wire: [[0, 0]] }] });
    check('T8 单点线不写', calls.filter((c) => c.api === 'wire.add').length === 0, null);
    check('T8 记 BAD_LINE', out.errors.some((e) => e.code === 'BAD_LINE'), out.errors);
  }

  // ---- T9: spine + drops 展开 ----
  {
    const { reg } = load();
    const out = await reg.fn({
      ...BASE, dryRun: true,
      ops: [{ spine: [[0, 0], [100, 0]], drops: [[[100, 0], [100, 50]], [[50, 0], [50, 20]]] }],
    });
    check('T9 展开 3 段', out.sent.filter((s) => s.api === 'sch_SourcePrimitiveWire.add').length === 3, out.sent.length);
  }

  const failed = results.filter((r) => !r.pass);
  console.log(JSON.stringify({
    total: results.length,
    passed: results.length - failed.length,
    failed: failed.length,
    verdict: failed.length ? 'FAIL' : 'PASS',
    failures: failed,
  }, null, 1));
  process.exit(failed.length ? 1 : 0);
})();
