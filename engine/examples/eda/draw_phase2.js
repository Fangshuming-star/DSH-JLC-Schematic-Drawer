// schopt 绘制示例 · 第二阶段：按第一阶段回读的引脚连接点画导线
// 用法：lceda-pro invoke --session <id> --code-file draw_phase2.js \
//        --args '{"projectId":"<uuid>","schematicName":"Schematic1","pageName":"P1"}'
// 坐标单位 10 mil；R 符号引脚在 ±20，C 引脚在 ±20（来自 lib_Symbol.getGeometry）。
const a = __CLI__.args || {};
const projectId = a.projectId;
const schematicName = a.schematicName || 'Schematic1';
const pageName = a.pageName || 'P1';

// 电阻分压 + 去耦：R1(120,-100) R2(120,-180) C1(240,-100)
const plan = a.wires || [
  { net: 'MID', line: [[100, -100], [100, -180]] },
  { net: 'MID', line: [[100, -140], [220, -140], [220, -100]] },
  { net: 'GND', line: [[140, -180], [260, -180], [260, -100]] },
  { net: 'VIN', line: [[140, -100], [140, -60]] },
];

const results = [];
for (const w of plan) {
  let r;
  try {
    r = await eda.sch_SourcePrimitiveWire.add({
      projectId, schematicName, pageName, line: w.line, net: w.net,
    });
  } catch (e) {
    r = { thrown: String((e && e.message) || e) };
  }
  results.push({ net: w.net, line: w.line, result: r });
}

// 落盘等待：对象参数（带 projectId）是本机 4.1.126 的正确形状
let persist;
try {
  persist = await eda.sch_SourceDocument.waitForPersistReady({ projectId });
} catch (e) {
  persist = { error: String((e && e.message) || e) };
}
return { ok: true, wires: results, persist };
