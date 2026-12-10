/**
 * rev-e-writer —— 嘉立创EDA专业版扩展，把 schopt 的 ops 计划真正落图。
 *
 * 设计要点（全部来自 api-types.d.ts / pro-api cli.js 的静态核对，见 docs/EDA-WRITE-PATH.md）：
 *  - 扩展里 `eda` 是真实对象（extension iframe 上下文），可直呼 sch_SourcePrimitive* 写接口；
 *    CLI 的普通 `invoke --code` 沙盒不保证有 `eda`，所以把写动作放在扩展里、由 CLI 调它。
 *  - 对外暴露为 `external.reveWriter.apply(input)`（eda.sys_ExternalApi.register）。
 *  - wire.add 的坐标字段名是 **line**，不是 points；形状必须是「扁平坐标数组」
 *    或「若干段扁平坐标数组」，传 [[x,y],[x,y]] 会被当成零长度线段而静默跳过。
 *  - 源数据接口没有「当前图页」，每次调用都必须带 projectId/schematicName/pageName。
 *  - 写入只表示进了 Source；网表/DRC 异步刷新。要等磁盘文件最新，调用 waitForPersistReady。
 *
 * 本文件不执行任何隐式写：dryRun=true 时只回显将要发出的 options。
 */
(function () {
  'use strict';

  var NS = 'reveWriter';
  var API = 'apply';

  function isFiniteNum(v) {
    return typeof v === 'number' && isFinite(v);
  }

  function num(v) {
    var n = Number(v);
    return isFinite(n) ? n : null;
  }

  /**
   * 把计划里的点序列规整成 API 要的 line。
   * 接受三种输入：
   *   1) [[x,y],[x,y],...]         —— schopt ops 的实际形状（点对数组）
   *   2) [x,y,x,y,...]            —— 已扁平
   *   3) [[x,y,x,y],[x,y,x,y],...] —— 分段扁平
   * ySign = -1 表示入参是「源文件坐标」，调用前取反成画布坐标（API 声明自己做 API↔源码换算）。
   * 返回 { line, points }，points 为点数（便于回执核对）。
   */
  function toLine(pts, ySign) {
    if (!pts) return { line: null, points: 0, shape: 'none' };
    if (!Array.isArray(pts)) return { line: null, points: 0, shape: 'not-array' };

    var out = [];
    var shape = 'unknown';

    if (pts.length && Array.isArray(pts[0])) {
      if (pts[0].length === 2) {
        // 点对数组
        shape = 'pairs';
        for (var i = 0; i < pts.length; i++) {
          var p = pts[i];
          if (!Array.isArray(p) || p.length !== 2) return { line: null, points: 0, shape: 'bad-pair' };
          var x = num(p[0]);
          var y = num(p[1]);
          if (x === null || y === null) return { line: null, points: 0, shape: 'bad-number' };
          out.push(x, y * ySign);
        }
      } else {
        // 分段扁平
        shape = 'segments';
        for (var s = 0; s < pts.length; s++) {
          var seg = pts[s];
          if (!Array.isArray(seg) || seg.length < 4 || seg.length % 2 !== 0) {
            return { line: null, points: 0, shape: 'bad-segment' };
          }
          for (var j = 0; j < seg.length; j += 2) {
            var sx = num(seg[j]);
            var sy = num(seg[j + 1]);
            if (sx === null || sy === null) return { line: null, points: 0, shape: 'bad-number' };
            out.push(sx, sy * ySign);
          }
        }
      }
    } else {
      // 扁平
      shape = 'flat';
      if (pts.length < 4 || pts.length % 2 !== 0) return { line: null, points: 0, shape: 'bad-flat' };
      for (var k = 0; k < pts.length; k += 2) {
        var fx = num(pts[k]);
        var fy = num(pts[k + 1]);
        if (fx === null || fy === null) return { line: null, points: 0, shape: 'bad-number' };
        out.push(fx, fy * ySign);
      }
    }

    if (out.length < 4) {
      // 少于 2 个点等于没有线段：API 会当零长度跳过，但这里直接拒，避免"成功但页面无变化"
      return { line: null, points: out.length / 2, shape: shape + '-too-few-points' };
    }

    return { line: out, points: out.length / 2, shape: shape };
  }

  /** 一个 op 可能带多段线：wire 优先，否则 spine + drops[]。 */
  function segmentsOf(op) {
    if (op && op.wire) return [op.wire];
    var r = [];
    if (!op) return r;
    if (op.spine) r.push(op.spine);
    var drops = op.drops || [];
    for (var i = 0; i < drops.length; i++) r.push(drops[i]);
    return r;
  }

  function okOf(r) {
    return !!(r && r.ok === true);
  }

  function errOf(r) {
    if (!r) return { code: 'NO_RESULT', message: 'api returned nothing' };
    if (r.ok === true) return null;
    var e = r.error || {};
    return { code: e.code || 'UNKNOWN', message: e.message || String(e) };
  }

  function labelIdsOf(op) {
    var ids = [];
    var list = op && op.delete_labels ? op.delete_labels : [];
    for (var i = 0; i < list.length; i++) ids.push(list[i]);
    if (op && op.delete_label) ids.push(op.delete_label);
    return ids;
  }

  function stripPrefix(id) {
    return String(id == null ? '' : id).replace(/^nl:/, '');
  }

  async function apply(input) {
    input = input || {};
    var projectId = input.projectId;
    var schematicName = input.schematicName;
    var pageName = input.pageName;

    if (!projectId || !schematicName || !pageName) {
      return {
        ok: false,
        error: 'projectId / schematicName / pageName 三者必填（源数据接口没有「当前图页」隐式上下文）'
      };
    }

    // Y 轴方向：-1 = 入参是源文件坐标（schopt 读盘所得），调用前取反。必须首跑核对。
    var ySign = input.ySign === undefined ? -1 : (Number(input.ySign) < 0 ? -1 : 1);
    var dryRun = input.dryRun === true;
    var ops = input.ops || [];

    var out = {
      ok: true,
      dryRun: dryRun,
      ySignUsed: ySign,
      wires: 0,
      labelsAdded: 0,
      labelsRemoved: 0,
      errors: [],
      sent: dryRun ? [] : undefined
    };

    var H = { projectId: projectId, schematicName: schematicName, pageName: pageName };

    if (dryRun) {
      // 只回显，不碰 Source
      for (var d = 0; d < ops.length; d++) {
        var dop = ops[d];
        var dsegs = segmentsOf(dop);
        for (var ds = 0; ds < dsegs.length; ds++) {
          var conv = toLine(dsegs[ds], ySign);
          out.sent.push({
            api: 'sch_SourcePrimitiveWire.add',
            options: {
              projectId: projectId, schematicName: schematicName, pageName: pageName,
              line: conv.line,
              net: dop.wire_named === true ? (dop.net || '') : undefined
            },
            shape: conv.shape, points: conv.points
          });
        }
        var dl = labelIdsOf(dop);
        for (var dz = 0; dz < dl.length; dz++) {
          out.sent.push({
            api: 'sch_SourcePrimitiveAttribute.removeNetLabel',
            options: Object.assign({}, H, { primitiveId: stripPrefix(dl[dz].id) })
          });
        }
        if (dop.label) {
          out.sent.push({
            api: 'sch_SourcePrimitiveAttribute.addNetLabel',
            options: Object.assign({}, H, {
              net: dop.label.net, x: dop.label.x, y: dop.label.y * ySign,
              rotation: dop.label.rotation, mirror: dop.label.mirror
            })
          });
        }
      }
      return out;
    }

    for (var oi = 0; oi < ops.length; oi++) {
      var op = ops[oi];
      var opIndex = oi;

      // 1) 导线
      var segs = segmentsOf(op);
      for (var si = 0; si < segs.length; si++) {
        var c = toLine(segs[si], ySign);
        if (!c.line) {
          out.errors.push({ opIndex: opIndex, api: 'wire.add', code: 'BAD_LINE', shape: c.shape, note: '点序列无法规整成 line' });
          continue;
        }
        var wOpt = Object.assign({}, H, { line: c.line });
        // net 只对 wire_named=true 的 op 传：否则会把整段线的网络改掉
        if (op.wire_named === true && op.net) wOpt.net = op.net;
        var wr;
        try {
          wr = await eda.sch_SourcePrimitiveWire.add(wOpt);
        } catch (e) {
          out.errors.push({ opIndex: opIndex, api: 'wire.add', code: 'THROWN', message: String(e) });
          continue;
        }
        if (okOf(wr)) out.wires += 1;
        else out.errors.push({ opIndex: opIndex, api: 'wire.add', error: errOf(wr), options: wOpt });
      }

      // 2) 删标签（先画线再删，保持与计划注释同序）
      var dels = labelIdsOf(op);
      for (var di = 0; di < dels.length; di++) {
        var pid = stripPrefix(dels[di].id || dels[di]);
        if (!pid) {
          out.errors.push({ opIndex: opIndex, api: 'removeNetLabel', code: 'BAD_ID', note: '标签 id 为空' });
          continue;
        }
        var rm = await eda.sch_SourcePrimitiveAttribute.removeNetLabel(Object.assign({}, H, { primitiveId: pid }));
        if (okOf(rm)) out.labelsRemoved += 1;
        else out.errors.push({ opIndex: opIndex, api: 'removeNetLabel', primitiveId: pid, error: errOf(rm) });
      }

      // 3) 加标签
      if (op.label) {
        var aOpt = Object.assign({}, H, {
          net: op.label.net,
          x: op.label.x,
          y: op.label.y * ySign
        });
        if (op.label.rotation !== undefined) aOpt.rotation = op.label.rotation;
        if (op.label.mirror !== undefined) aOpt.mirror = op.label.mirror;
        var ar = await eda.sch_SourcePrimitiveAttribute.addNetLabel(aOpt);
        if (okOf(ar)) out.labelsAdded += 1;
        else out.errors.push({ opIndex: opIndex, api: 'addNetLabel', error: errOf(ar), options: aOpt });
      }
    }

    // 4) 等落盘：内存 ok 不代表磁盘最新
    try {
      var pr = await eda.sch_SourceDocument.waitForPersistReady({
        projectId: projectId,
        timeoutMs: Math.min(Math.max(Number(input.persistTimeoutMs) || 60000, 1000), 120000)
      });
      out.persist = okOf(pr)
        ? { ok: true, value: pr.value === undefined ? null : pr.value }
        : { ok: false, error: errOf(pr) };
      if (!okOf(pr)) out.ok = false;
    } catch (e) {
      out.persist = { ok: false, error: { code: 'THROWN', message: String(e) } };
      out.ok = false;
    }

    if (out.errors.length) out.ok = false;
    return out;
  }

  if (typeof eda === 'undefined' || !eda.sys_ExternalApi) {
    // 早退不留静默失败：控制台显式报错，便于 CLI 侧 functions/external 查不到时定位
    console.error('[rev-e-writer] eda.sys_ExternalApi 不可用，扩展需要作为编辑器扩展加载');
    return;
  }

  eda.sys_ExternalApi.register(NS, API, apply, {
    title: '按 schopt ops 落图（导线 / 删标签 / 加标签）',
    description: '读 {projectId,schematicName,pageName,ops[],ySign?,dryRun?}，逐 op 调 sch_SourcePrimitiveWire.add 与 sch_SourcePrimitiveAttribute.{remove,add}NetLabel，最后 waitForPersistReady。返回 {wires,labelsAdded,labelsRemoved,errors}。',
    params: [
      { name: 'projectId', type: 'string', description: '工程 UUID', required: true },
      { name: 'schematicName', type: 'string', description: '原理图名称（工程内唯一）', required: true },
      { name: 'pageName', type: 'string', description: '图页名称（原理图内唯一）', required: true },
      { name: 'ops', type: 'array', description: 'schopt 计划 ops 数组：{wire|spine+drops, net, wire_named, delete_labels|delete_label, label}', required: true },
      { name: 'ySign', type: '-1|1', description: 'Y 轴方向，默认 -1（入参为源文件坐标，调用前取反）；首跑必须 dryRun 核对', required: false },
      { name: 'dryRun', type: 'boolean', description: 'true 时只回显将发出的 options，不写 Source', required: false },
      { name: 'persistTimeoutMs', type: 'number', description: '落盘等待上限，默认 60000，范围 1000..120000', required: false }
    ],
    returns: {
      type: 'Promise<{ok,wires,labelsAdded,labelsRemoved,errors,persist,ySignUsed,sent?}>',
      description: '写后统计与失败明细'
    }
  });
})();
