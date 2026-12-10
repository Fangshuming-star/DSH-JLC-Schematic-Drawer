#!/usr/bin/env bash
# 编排修复冒烟（机械门 / 进度看板 / 页级占用）：
#   1) 新增工具与新路由都能注册；
#   2) 无历史时 jlc_schematic_next 返回 done=false，且 reason 明确「不得结束回合」；
#   3) claim / release 协议：他人占用拒绝、路径分隔符归一、超时自动失效；
#   4) /state 带 claims/claimsSummary，/next /board /claim /release 路由可用；
#   5) state.json 里 claims 形状为 { path: { owner, at } }。
# 用法：bash tools/orch-smoke.sh    （会用一个临时 DSH_HOME，不碰真实状态）
set -u

ROOT_POSIX="$(cd "$(dirname "$0")/.." && pwd)"
ROOT="$(cygpath -m "$ROOT_POSIX" 2>/dev/null || printf '%s' "$ROOT_POSIX" | sed -E 's#^/([a-zA-Z])/#\1:/#')"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

DSH_HOME="$TMP" PLUGIN_INDEX="$ROOT/plugin/index.js" node --input-type=module - <<'NODE'
import { pathToFileURL } from 'node:url';
import { existsSync, mkdirSync, readFileSync, writeFileSync } from 'node:fs';
import { createHash } from 'node:crypto';
import { dirname, join } from 'node:path';

const failures = [];
const check = (cond, label, extra) => {
  if (cond) {
    console.log(`PASS ${label}`);
  } else {
    failures.push(label);
    console.log(`FAIL ${label}${extra === undefined ? '' : ` -> ${JSON.stringify(extra).slice(0, 600)}`}`);
  }
};

const mod = await import(pathToFileURL(process.env.PLUGIN_INDEX).href);
const tools = [];
const routes = new Map();
const ctx = {
  effect: (fn) => { const d = fn(); return typeof d === 'function' ? d : () => {}; },
  get: (name) => (name === 'connection' ? { fetch: { register: (opts) => { routes.set(opts.path, opts); return () => {}; } } } : undefined),
  inject: () => {},
  tools: { register: (t) => { tools.push(t); return () => {}; } },
  logger: { warn: (m) => console.warn('[warn]', m), info: () => {} },
};
mod.apply(ctx);

const names = tools.map((t) => t.name);
for (const want of ['jlc_schematic_verify', 'jlc_schematic_todos', 'jlc_schematic_next', 'jlc_schematic_board', 'jlc_schematic_claim', 'jlc_schematic_release']) {
  check(names.includes(want), `工具已注册 ${want}`);
}
for (const want of ['/state', '/verify', '/next', '/board', '/claim', '/release']) {
  check(routes.has(`/api/jlc-sch${want}`), `路由已注册 ${want}`);
}
const tool = (name) => tools.find((t) => t.name === name);

// 1) 无历史：机械门必须说 done=false，且明确「不得结束回合」
const n0 = await tool('jlc_schematic_next').execute({});
check(n0.done === false, 'next 无历史 done=false', n0);
check(n0.mustContinue === true, 'next 无历史 mustContinue=true', n0);
check(typeof n0.reason === 'string' && n0.reason.includes('不得结束回合'), 'next 无历史 reason 写明不得结束回合', n0.reason);
check(n0.nextPage === null && Array.isArray(n0.remaining) && n0.remaining.length === 0, 'next 无历史 nextPage=null / remaining=[]', n0);
check('judgeVersion' in n0 && 'locked' in n0 && 'gateOk' in n0, 'next 带 judgeVersion/locked/gateOk', Object.keys(n0));

// 2) 看板：同一份真相的骨架
const b0 = await tool('jlc_schematic_board').execute({});
check(b0.done === false && Array.isArray(b0.pages) && b0.pages.length === 0, 'board 无历史 pages=[] done=false', b0);
check(b0.judgeVersion === null && b0.locked === false && Array.isArray(b0.claims), 'board 带 judgeVersion/locked/claims', Object.keys(b0));

// 3) claim / release
const claim = tool('jlc_schematic_claim');
const release = tool('jlc_schematic_release');
const page = 'E:/Fake/Project/SCH01.esch2';
const c1 = await claim.execute({ path: page, owner: 'worker-1' });
check(c1.ok === true && c1.owner === 'worker-1', 'claim 首次成功', c1);
const c2 = await claim.execute({ path: page, owner: 'worker-2' });
check(c2.ok === false && c2.holder === 'worker-1', 'claim 他人占用被拒并返回 holder', c2);
check(typeof c2.reason === 'string' && c2.reason.includes('jlc_schematic_release'), 'claim 拒绝原因给出出路', c2.reason);
const r2 = await release.execute({ path: page, owner: 'worker-2' });
check(r2.ok === false && r2.holder === 'worker-1', 'release 不能替别人释放', r2);
const c3 = await claim.execute({ path: 'E:\\Fake\\Project\\SCH01.esch2', owner: 'worker-1' });
check(c3.ok === true && c3.refreshed === true, '同一 owner 换分隔符重复 claim 视为刷新', c3);
const r1 = await release.execute({ path: page, owner: 'worker-1' });
check(r1.ok === true && r1.released === true, 'release 本人成功', r1);
// 超时：把 TTL 压到 60ms，等 180ms 后别人可接管
await claim.execute({ path: page, owner: 'worker-1' });
process.env.JLC_SCH_CLAIM_TTL_MIN = '0.001';
await new Promise((r) => setTimeout(r, 180));
const c4 = await claim.execute({ path: page, owner: 'worker-2' });
check(c4.ok === true && c4.owner === 'worker-2', '占用超时后他人可接管', c4);
process.env.JLC_SCH_CLAIM_TTL_MIN = '30';

// 4) 路由级：state 带 claimsSummary，next/board/claim/release 可用
const fetchJson = async (path, body) => {
  const route = routes.get(path);
  const request = body === undefined
    ? { url: `http://local${path}`, method: 'GET' }
    : { url: `http://local${path}`, method: 'POST', text: async () => JSON.stringify(body) };
  const response = await route.fetch(request);
  return response.json();
};
const sj = await fetchJson('/api/jlc-sch/state');
check(Array.isArray(sj.claims) && sj.claimsSummary && typeof sj.claimsSummary.count === 'number', 'state 路由带 claims/claimsSummary', sj.claimsSummary);
const nj = await fetchJson('/api/jlc-sch/next');
check(nj.done === false && typeof nj.reason === 'string', 'next 路由可用', { done: nj.done });
const bj = await fetchJson('/api/jlc-sch/board');
check(bj.done === false && Array.isArray(bj.pages), 'board 路由可用', { done: bj.done });
const cj = await fetchJson('/api/jlc-sch/claim', { path: 'E:/Fake/Project/SCH02.esch2', owner: 'route-worker' });
check(cj.ok === true && cj.claims.some((c) => c.owner === 'route-worker'), 'claim 路由可用', cj);
const rj = await fetchJson('/api/jlc-sch/release', { path: 'E:/Fake/Project/SCH02.esch2', owner: 'route-worker' });
check(rj.ok === true && rj.released === true, 'release 路由可用', rj);

// 5) 落盘形状：claims: { path: { owner, at } }
const statePath = join(process.env.DSH_HOME, 'jlc-schematic-drawer', 'state.json');
check(existsSync(statePath), 'state.json 已写入', statePath);
const raw = JSON.parse(readFileSync(statePath, 'utf8'));
const keys = Object.keys(raw.claims || {});
check(raw.claims && typeof raw.claims === 'object' && keys.length > 0 && keys.every((k) => raw.claims[k].owner && raw.claims[k].at), 'claims 形状 {path:{owner,at}}', raw.claims);
check(raw.claimTtlMin === 30, 'claimTtlMin 默认 30', raw.claimTtlMin);

// 6) 机械门语义（用与插件同算法的判据指纹造一份 history，不改真实状态）
//    注意：这里是「构造记录」来测 next/board 的判定逻辑，不是真的跑 verify。
const ENGINE = join(dirname(process.env.PLUGIN_INDEX), 'engine');
const GATE_FILES = ['schopt/rules.py', 'schopt/verify.py', 'schopt/easyeda.py', 'schopt/model.py'];
const gateHashOf = (threshold, ncPins = '') => {
  const h = createHash('sha256');
  for (const rel of GATE_FILES) {
    h.update(rel);
    try {
      h.update(readFileSync(join(ENGINE, rel)));
    } catch {
      h.update(`${rel}:missing`);
    }
  }
  h.update(JSON.stringify({ threshold, ncPins }));
  return h.digest('hex');
};

const case2 = join(process.env.DSH_HOME, 'case2');
mkdirSync(join(case2, 'jlc-schematic-drawer'), { recursive: true });
process.env.DSH_HOME = case2;
const hash95 = gateHashOf(95);
const rec = (id, path, file, score, hard, at) => ({
  id, at, path, file, verdict: hard === 0 && score >= 95 ? 'pass' : 'fail',
  score, hard, soft: 0, passed: hard === 0 && score >= 95, threshold: 95, gateHash: hash95,
});
const writeCase = (history, threshold = 95) => {
  const hash = gateHashOf(threshold);
  writeFileSync(join(case2, 'jlc-schematic-drawer', 'state.json'), JSON.stringify({
    threshold, ncPins: '', claims: {}, claimTtlMin: 30, history, todos: [], judgeHistory: [], last: null,
  }), 'utf8');
  // 同时锁一份当前判据，验证 locked/judgeVersion 分支
  writeFileSync(join(case2, 'jlc-schematic-drawer', 'gate.lock'), JSON.stringify({
    hash, at: new Date().toISOString(), threshold, ncPins: '',
  }), 'utf8');
};
const t0 = new Date().toISOString();
writeCase([
  rec('run-a', 'E:/demo/P/SCH01.esch2', 'P/SCH01.esch2', 80, 1, t0),
  rec('run-b', 'E:/demo/P/SCH02.esch2', 'P/SCH02.esch2', 96, 0, t0),
]);
const n1 = await tool('jlc_schematic_next').execute({});
check(
  n1.done === false && n1.total === 2 && n1.passed === 1 && n1.remaining.length === 1
    && n1.remaining[0].file === 'P/SCH01.esch2' && n1.nextPageFile === 'P/SCH01.esch2'
    && n1.reason.includes('不得结束回合'),
  'next 有未达标页：done=false 且 nextPage 指向未达标页', n1,
);

// 页面归属：别人占用时不给 nextPage，占用者本人仍拿得到
await claim.execute({ path: 'E:/demo/P/SCH01.esch2', owner: 'worker-b' });
const n2 = await tool('jlc_schematic_next').execute({ owner: 'worker-a' });
check(
  n2.done === false && n2.nextPage === null && n2.blocked.length === 1
    && n2.blocked[0].holder === 'worker-b' && n2.reason.includes('不得结束回合'),
  'next 对非占用者避开他人页并保持 mustContinue', n2,
);
const n3 = await tool('jlc_schematic_next').execute({ owner: 'worker-b' });
check(n3.nextPageFile === 'P/SCH01.esch2', 'next 对占用者本人给出该页', n3);

// 全部达标：done 翻成 true，board 同步
const recC = rec('run-c', 'E:/demo/P/SCH01.esch2', 'P/SCH01.esch2', 96, 0, new Date(Date.now() + 1000).toISOString());
const cur2 = JSON.parse(readFileSync(join(case2, 'jlc-schematic-drawer', 'state.json'), 'utf8'));
writeCase([...cur2.history, recC]);
const n4 = await tool('jlc_schematic_next').execute({});
check(n4.done === true && n4.mustContinue === false && n4.reason.includes('可以结束回合'), 'next 全部达标：done=true / mustContinue=false', n4);
const b2 = await tool('jlc_schematic_board').execute({});
check(
  b2.done === true && b2.pages.length === 2 && b2.pages.every((p) => p.passed && p.judgedAt)
    && b2.judgeVersion === hash95.slice(0, 8),
  'board 全部达标且带 judgedAt/judgeVersion', b2,
);

// 判据变化：旧记录全部 stale，done 必须回到 false
const cur3 = JSON.parse(readFileSync(join(case2, 'jlc-schematic-drawer', 'state.json'), 'utf8'));
writeCase(cur3.history, 94);
const n5 = await tool('jlc_schematic_next').execute({});
check(
  n5.done === false && n5.stale === 2 && n5.mustContinue === true && n5.reason.includes('旧判据'),
  'next 判据变化后 stale 页不算达标', n5,
);

// 重锁后按新判据重新出报告：stale 必须归零、done 必须能回到 true
// （否则机械门会永远要求重测，反而制造"永不收工"）
const cur4 = JSON.parse(readFileSync(join(case2, 'jlc-schematic-drawer', 'state.json'), 'utf8'));
const h94 = gateHashOf(94);
const fresh = (id, path, file, at) => ({
  id, at, path, file, verdict: 'pass', score: 96, hard: 0, soft: 0, passed: true, threshold: 94, gateHash: h94,
});
writeCase([
  ...cur4.history,
  fresh('run-d', 'E:/demo/P/SCH01.esch2', 'P/SCH01.esch2', new Date(Date.now() + 2000).toISOString()),
  fresh('run-e', 'E:/demo/P/SCH02.esch2', 'P/SCH02.esch2', new Date(Date.now() + 3000).toISOString()),
], 94);
const n6 = await tool('jlc_schematic_next').execute({});
check(
  n6.done === true && n6.stale === 0 && n6.mustContinue === false && n6.passed === 2,
  '重测后 stale 归零且 done=true（不会无限要求重测）', n6,
);

if (failures.length) {
  console.log(`\n${failures.length} 项失败：${failures.join('；')}`);
  process.exitCode = 1;
} else {
  console.log('\n全部通过');
}
NODE
