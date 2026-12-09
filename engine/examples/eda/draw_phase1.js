// schopt 绘制示例 · 第一阶段：建工程 → 建原理图页 → 放器件 → 回读几何
// 用法：lceda-pro invoke --session <id> --code-file draw_phase1.js
// 返回值原样回传；后续用返回的 projectId / schematicName / pageName / 引脚几何画线。
const args = __CLI__.args || {};
const stamp = args.stamp || Date.now().toString(36);
const friendly = args.name || 'schopt-demo-' + stamp;
const out = { steps: [], parts: [] };

async function safe(name, fn) {
  try {
    const v = await fn();
    out.steps.push({ step: name, ok: true, value: v === undefined ? null : v });
    return v;
  } catch (e) {
    out.steps.push({ step: name, ok: false, error: String((e && e.message) || e) });
    return undefined;
  }
}

// 1. 建工程（半离线/离线模式默认 eprj3，落盘后可直接被 schopt 读）
const projectId = await safe('createProject', () =>
  eda.dmt_Project.createProject(friendly, friendly, undefined, undefined,
    'schopt 自动绘制演示：电阻分压 + 去耦电容'));
if (!projectId) return { ok: false, reason: 'createProject 失败', steps: out.steps };

// 2. createSchematic 作用于「当前工程」，必须先 openProject
await safe('openProject', () => eda.dmt_Project.openProject(projectId));
await safe('waitForReady', () => eda.dmt_Project.waitForReady());

// 3. 原理图（自带图页 P1）
const schematicUuid = await safe('createSchematic', () => eda.dmt_Schematic.createSchematic());
if (!schematicUuid) return { ok: false, reason: 'createSchematic 失败', projectId, steps: out.steps };
await safe('waitForReady2', () => eda.dmt_Project.waitForReady());
const info = await safe('getSchematicInfo', () => eda.dmt_Schematic.getSchematicInfo(schematicUuid));
const schematicName = info && info.name;
const pages = ((info && info.page) || []).map((p) => p.name);
const pageName = pages[0];
if (!schematicName || !pageName) return { ok: false, reason: '图页未就绪', steps: out.steps };

// 4. 放器件：R1、R2（10k 0603）、C1（100nF 0603）
const wanted = args.parts || [
  { des: 'R1', key: '0603WAF1002T5E', x: 120, y: -100 },
  { des: 'R2', key: '0603WAF1002T5E', x: 120, y: -180 },
  { des: 'C1', key: 'CC0603KRX7R9BB104', x: 240, y: -100 },
];
for (const w of wanted) {
  const entry = { des: w.des, key: w.key, x: w.x, y: w.y };
  const found = await safe('search:' + w.des, async () => {
    const res = await eda.lib_Device.search(w.key, undefined, undefined, undefined, 10, 1);
    return (res || []).find((r) => r.name === w.key) || (res || [])[0] || null;
  });
  if (!found) { entry.error = '库中未找到'; out.parts.push(entry); continue; }
  entry.device = {
    name: found.name, uuid: found.uuid, libraryUuid: found.libraryUuid,
    supplierId: found.supplierId, symbol: found.symbol || null,
  };
  // x/y 是器件锚点，不是外形中心；先放再回读引脚，不要凭想象算
  entry.add = await safe('add:' + w.des, () => eda.sch_SourcePrimitiveComponent.add({
    projectId, schematicName, pageName,
    libraryUuid: found.libraryUuid, name: found.name,
    x: w.x, y: w.y, designator: w.des,
  }));
  if (found.symbol && found.symbol.uuid) {
    entry.geometry = await safe('geometry:' + w.des, () =>
      eda.lib_Symbol.getGeometry(found.symbol.uuid, found.symbol.libraryUuid));
  }
  out.parts.push(entry);
}

// 5. 强制落盘（必须带 projectId）
await safe('waitForPersistReady', () => eda.sch_SourceDocument.waitForPersistReady({ projectId }));

return {
  ok: out.parts.length > 0 && out.parts.every((p) => !p.error),
  projectId, schematicUuid, schematicName, pageName,
  parts: out.parts, steps: out.steps,
};
