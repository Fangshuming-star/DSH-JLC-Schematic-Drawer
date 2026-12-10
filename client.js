/**
 * Client half: a full panel in the left sidebar list (same placement pattern as
 * PCB Forge), organized as graphical cards:
 *
 *   Hero（分数 + 通过分 + 档位） / 分数趋势 / 本轮结果 / 审核设置 /
 *   审核对象 / 问题与建议（可转待办） / 图纸预览 / 按页汇总 / 项目记录（可导出）
 */
window.__ModuleLoader__.load({
  id: 'dsh-jlc-schematic-drawer',
  factory(require) {
    const React = require('react');
    const h = React.createElement;
    const ROUTE = '/api/jlc-sch';
    const PRESETS = [{ label: '草稿', value: 85 }, { label: '送审', value: 92 }, { label: '投板', value: 95 }];


    class ErrorBoundary extends React.Component {
      constructor(props) { super(props); this.state = { error: null }; }
      static getDerivedStateFromError(error) { return { error }; }
      render() {
        if (this.state.error) {
          return h('div', { style: { padding: 16, fontSize: 12, lineHeight: 1.6 } },
            h('div', { style: { color: '#b3261e', fontWeight: 700, marginBottom: 6 } }, '面板渲染出错'),
            h('pre', { style: { whiteSpace: 'pre-wrap' } }, String(this.state.error && this.state.error.stack || this.state.error)),
            h('button', { style: { marginTop: 8 }, onClick: () => this.setState({ error: null }) }, '重试'));
        }
        return this.props.children;
      }
    }

    const I18N = {
      '嘉立创原理图核查': 'JLC schematic review',
      '通过分': 'Pass score',
      '达标自动继续': 'Auto-continue when passed',
      '我先看图再放行': 'Review the drawing first',
      '审核设置': 'Review settings',
      '审核对象': 'Target',
      '重新审核': 'Re-run audit',
      '问题与建议': 'Findings',
      '图纸预览': 'Preview',
      '按页汇总': 'Per page',
      '项目记录': 'Run history',
      '分数趋势': 'Score trend',
      '原理图待办': 'Schematic todos',
      '待办': 'Todos',
      '清除已完成': 'Clear done',
      '删除': 'Delete',
      '转待办': 'Add to todos',
      '导出 CSV': 'Export CSV',
      '导出 Markdown': 'Export Markdown',
      '回到最新一次': 'Back to latest',
      '开启后，硬违规会自动变成原理图待办': 'When on, hard violations become schematic todos automatically',
      '按页': 'Page',
      '按周': 'Week',
      '按月': 'Month',
      '按年': 'Year',
      '语言': 'Language',
      '中文': 'Chinese',
      '英文': 'English',
      '本轮结果': 'This run',
      '未审核': 'Not audited',
      '这一页的判定、数量与耗时': 'Verdict, counts and duration of this page',
      '决定 AI 什么时候可以自己往下走': 'Controls when the AI may continue on its own',
      '一页原理图或整个工程文件': 'One page, or a whole project file',
      '引擎渲染的 SVG，和 EDA 显示有细微差别': 'SVG rendered by the engine; minor differences vs EDA',
      '打开：分数达标且无硬违规，AI 直接继续画，不回来问你。关闭：每轮都要你点头。': 'On: passed and zero hard violations, the AI continues without asking. Off: it asks every round.',
      '打开：即使达标也先停下来，等你看完预览点继续；适合终版或投板前。': 'On: even when passed, stop and wait for your approval; good before release.',
      '硬违规必须为 0；软违规只降分。分数是趋势指标，不是精确测量。': 'Hard violations must be zero; soft ones only reduce the score. The score is a trend, not a measurement.',
      '同一页只看最佳与最近，不看流水账': 'Best and latest per page, no raw log',
      '条形越长越好；绿=达标': 'Longer bar is better; green = passed',
      '有空：这里是原理图待办': 'Schematic todos appear here',
    };
    const tr = (lang, s) => (lang === 'en' ? (I18N[s] || s) : s);

    const RULE_HELP = {
      'H-COMP-OVERLAP': '器件本体互相压住，必须挪开',
      'H-WIRE-BODY': '导线穿过器件本体，必须改线',
      'H-LABEL-COMP': '网络标签被器件盖住大半，必须挪标签',
      'H-LABEL-LABEL': '两个标签互相压住大半，必须分开',
      'H-OFF-PAGE': '元素超出图纸可用区，必须移回',
      'H-DUP-REF': '位号重复，必须重新编号（多单元器件除外）',
      'S-PIN-FLOAT': '引脚没接：要么补线/标签，要么标 NC',
      'S-BENDS': '拐角偏多，可先对齐引脚再走线',
      'S-CROSS': '两根线交叉，建议改走线或改用网络标签',
      'S-PARALLEL': '两条线贴得太近，建议拉开间距',
      'S-WIRE-CORRIDOR': '导线贴着器件本体走，建议外移',
      'S-COMP-TIGHT': '器件间距太小，建议拉开',
      'S-LABEL-COMP': '标签轻微压到器件，建议挪一点',
      'S-LABEL-LABEL': '标签轻微重叠，建议合并或错开',
      'S-LABEL-WIRE': '标签压在导线上，建议移到桩端',
      'S-LABEL-HEAVY': '同一网络标签过多，建议用一条总线代替',
      'S-LABEL-REDUNDANT': '同一网络近距离有多个标签，建议删掉多余的',
      'S-PLACEMENT-GAIN': '这个器件转个方向或挪一点就能少拐角',
      'S-MISALIGNED': '与同组器件没对齐，视觉上会乱',
      'S-GRID': '端点不在网格上，建议对齐栅格',
      'S-MODULE-SPARSE': '模块内器件太分散，建议收紧列间距',
    };
    const ruleHelp = (rule) => RULE_HELP[rule] || '';

    const page = { display: 'flex', flexDirection: 'column', gap: 12, padding: 16, height: '100%', boxSizing: 'border-box', overflow: 'auto', color: 'inherit', font: '13px/1.6 system-ui, -apple-system, "Segoe UI", sans-serif' };
    const row = { display: 'flex', alignItems: 'center', gap: 10, flexWrap: 'wrap' };
    const card = { border: '1px solid var(--dsh-border-color, rgba(127,127,127,.3))', borderRadius: 12, padding: '12px 14px', background: 'var(--dsh-panel-bg, rgba(127,127,127,.05))' };
    const cardHead = { display: 'flex', alignItems: 'baseline', gap: 8, marginBottom: 8, flexWrap: 'wrap' };
    const cardTitle = { fontWeight: 650, fontSize: 14 };
    const cardHint = { opacity: 0.6, fontSize: 12 };
    const btn = { padding: '5px 12px', borderRadius: 8, cursor: 'pointer', border: '1px solid var(--dsh-border-color, rgba(127,127,127,.45))', background: 'transparent', color: 'inherit', font: 'inherit' };
    const btnPrimary = { ...btn, background: 'var(--dsh-accent-color, #247bbf)', borderColor: 'transparent', color: '#fff', fontWeight: 600 };
    const chip = (text, color) => h('span', { style: { padding: '0 8px', borderRadius: 999, fontSize: 12, color: '#fff', background: color } }, text);
    const pct = (v) => Math.max(0, Math.min(100, Number(v) || 0));

    const meter = (score, threshold) => h('div', { style: { position: 'relative', height: 10, borderRadius: 999, background: 'var(--dsh-border-color, rgba(127,127,127,.25))', overflow: 'hidden', marginTop: 10 } },
      h('div', { style: { width: `${pct(score)}%`, height: '100%', background: pct(score) >= threshold ? '#2e7d32' : '#e08a00' } }),
      h('div', { title: `通过分 ${threshold}`, style: { position: 'absolute', left: `calc(${pct(threshold)}% - 1px)`, top: -2, bottom: -2, width: 2, background: 'currentColor', opacity: 0.55 } }));

    /** 把留档整理成一条连续序列：日历模式补齐空档为 0，按次数模式取最近 N 次 */
    function buildSeries(history, opts) {
      const { mode, bucket, anchor, windowN } = opts;
      const dayKey = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
      const byDay = new Map();
      for (const h of history) {
        const k = dayKey(new Date(h.at));
        if (!byDay.has(k) || h.score > byDay.get(k)) byDay.set(k, h.score);
      }
      if (mode === 'runs') {
        const list = history.slice(0, windowN || history.length).reverse();
        return list.map((x) => ({
          label: new Date(x.at).toLocaleDateString(undefined, { month: 'numeric', day: 'numeric' }),
          full: `${x.file || x.path}\n${new Date(x.at).toLocaleString()}`,
          value: x.score, path: x.path, file: x.file,
        }));
      }
      const a = new Date(anchor);
      const out = [];
      if (bucket === 'day') {
        const y = a.getFullYear(), m = a.getMonth();
        const days = new Date(y, m + 1, 0).getDate();
        for (let d = 1; d <= days; d++) {
          const key = `${y}-${String(m + 1).padStart(2, '0')}-${String(d).padStart(2, '0')}`;
          out.push({ label: String(d), full: key, value: byDay.get(key) ?? 0, empty: !byDay.has(key) });
        }
        return out;
      }
      if (bucket === 'week') {
        const startDay = new Date(a);
        startDay.setDate(startDay.getDate() - ((startDay.getDay() + 6) % 7));
        for (let i = 0; i < 7; i++) {
          const d = new Date(startDay); d.setDate(startDay.getDate() + i);
          const key = dayKey(d);
          out.push({ label: ['一二三四五六日'][i], full: key, value: byDay.get(key) ?? 0, empty: !byDay.has(key) });
        }
        return out;
      }
      if (bucket === 'month') {
        const y = a.getFullYear();
        for (let m = 0; m < 12; m++) {
          const prefix = `${y}-${String(m + 1).padStart(2, '0')}`;
          let v = 0, has = false;
          for (const [k, score] of byDay) if (k.startsWith(prefix)) { has = true; if (score > v) v = score; }
          out.push({ label: `${m + 1}`, full: prefix, value: has ? v : 0, empty: !has });
        }
        return out;
      }
      const y = a.getFullYear();
      for (let i = -2; i <= 0; i++) {
        const year = y + i;
        const prefix = `${year}-`;
        let v = 0, has = false;
        for (const [k, score] of byDay) if (k.startsWith(prefix)) { has = true; if (score > v) v = score; }
        out.push({ label: String(year), full: String(year), value: has ? v : 0, empty: !has });
      }
      return out;
    }

    /** 分组：把若干次核查合成一根 K 线（开=组内首分，收=组内末分，高/低=组内极值） */
    function toCandles(points, group) {
      const out = [];
      for (let i = 0; i < points.length; i += group) {
        const bucket = points.slice(i, i + group).filter((p) => !p.empty);
        const all = points.slice(i, i + group);
        if (!bucket.length) { out.push({ empty: true, label: all[0]?.label || '' }); continue; }
        const vals = bucket.map((p) => p.value);
        out.push({
          label: bucket[0].label,
          full: `${all[0].full || all[0].label}${all.length > 1 ? ` ~ ${all[all.length - 1].full || all[all.length - 1].label}` : ''}`,
          open: vals[0], close: vals[vals.length - 1],
          high: Math.max(...vals), low: Math.min(...vals), count: bucket.length,
        });
      }
      return out;
    }

    function maLine(candles, n) {
      const out = [];
      for (let i = 0; i < candles.length; i++) {
        const win = candles.slice(Math.max(0, i - n + 1), i + 1).filter((c) => !c.empty);
        if (win.length < Math.min(n, 2)) { out.push(null); continue; }
        out.push(win.reduce((a, c) => a + c.close, 0) / win.length);
      }
      return out;
    }

    /** 可横向滚动的画布：内容比容器宽时可拖动/滚动 */
    function ScrollBox({ minWidth, height, children }) {
      const box = React.useRef ? React.useRef(null) : { current: null };
      const drag = React.useRef ? React.useRef({ on: false, x: 0, left: 0 }) : { current: {} };
      const onDown = (e) => { drag.current = { on: true, x: e.clientX, left: box.current ? box.current.scrollLeft : 0 }; };
      const onMove = (e) => {
        if (!drag.current.on || !box.current) return;
        box.current.scrollLeft = drag.current.left - (e.clientX - drag.current.x);
      };
      const onUp = () => { drag.current.on = false; };
      return h('div', {
        ref: box, onMouseDown: onDown, onMouseMove: onMove, onMouseUp: onUp, onMouseLeave: onUp,
        style: { overflowX: 'auto', overflowY: 'hidden', cursor: 'grab', paddingBottom: 2 },
      }, h('div', { style: { minWidth: minWidth, height } }, children));
    }

    /** 同花顺风格 K 线：红涨绿跌 + MA5/MA10 + 通过线 + 十字光标 + 下方量柱 */
    function KLineChart({ points, threshold, height = 130 }) {
      const n = points.length;
      if (!n) return h('div', { style: cardHint }, '还没有数据点。');
      const [zoom, setZoom] = React.useState(0);
      const [hover, setHover] = React.useState(-1);
      const auto = Math.max(1, Math.ceil(n / 90));
      const group = zoom > 0 ? zoom : auto;
      const candles = toCandles(points, group);
      const ma5 = maLine(candles, 5), ma10 = maLine(candles, 10);
      const W = Math.max(360, candles.length * 9);
      const H = height, padT = 8, padB = 18;
      const volH = 34;
      const up = '#d64541', down = '#2e9b52';        // 同花顺：红涨绿跌
      const y = (v) => padT + (1 - pct(v) / 100) * (H - padT - padB);
      const step = W / Math.max(candles.length, 1);
      const cw = Math.max(2, Math.min(9, step * 0.62));
      const ty = y(threshold);
      const hovered = hover >= 0 && hover < candles.length ? candles[hover] : null;
      return h('div', null,
        h('div', { style: { ...row, gap: 4, marginBottom: 2 } },
          [0, 1, 3, 5, 10].map((g) => h('button', {
            key: g, onClick: () => setZoom(g),
            style: { ...btn, padding: '0 6px', fontSize: 11, fontWeight: (zoom === g) ? 700 : 400,
                     borderColor: zoom === g ? 'var(--dsh-accent-color, #247bbf)' : undefined },
          }, g === 0 ? '自动' : `${g} 次/根`)),
          h('span', { style: { flex: 1 } }),
          h('span', { style: cardHint }, hovered && !hovered.empty
            ? `${hovered.full}　开 ${hovered.open.toFixed(1)} 收 ${hovered.close.toFixed(1)} 高 ${hovered.high.toFixed(1)} 低 ${hovered.low.toFixed(1)}（${hovered.count} 次）`
            : `共 ${candles.length} 根，${n} 次核查`),
        ),
        h(ScrollBox, { minWidth: W, height: H + volH + 6 },
          h('div', { style: { position: 'relative', width: W } },
            h('svg', { width: W, height: H, role: 'img', 'aria-label': '分数 K 线' },
              h('line', { x1: 0, x2: W, y1: ty, y2: ty, stroke: '#2e9b52', strokeOpacity: 0.55, strokeDasharray: '4 4', strokeWidth: 1 }),
              candles.map((c, i) => {
                if (c.empty) return null;
                const x = i * step + step / 2;
                const color = c.close >= c.open ? up : down;
                const top = y(Math.max(c.open, c.close)), bot = y(Math.min(c.open, c.close));
                return h('g', { key: i, onMouseEnter: () => setHover(i) },
                  h('rect', { x: x - cw / 2, y: top, width: cw, height: Math.max(1, bot - top), fill: color, opacity: 0.95 }),
                  h('line', { x1: x, x2: x, y1: y(c.high), y2: y(c.low), stroke: color, strokeWidth: 1 }),
                );
              }),
              ma5.map((v, i) => v == null ? null : [i, v]).filter(Boolean).length > 1
                ? h('polyline', { fill: 'none', stroke: '#e0a800', strokeWidth: 1.2, opacity: 0.9,
                    points: ma5.map((v, i) => v == null ? null : `${(i * step + step / 2).toFixed(1)},${y(v).toFixed(1)}`).filter(Boolean).join(' ') })
                : null,
              ma10.map((v, i) => v == null ? null : [i, v]).filter(Boolean).length > 1
                ? h('polyline', { fill: 'none', stroke: '#7c5cd6', strokeWidth: 1.2, opacity: 0.75,
                    points: ma10.map((v, i) => v == null ? null : `${(i * step + step / 2).toFixed(1)},${y(v).toFixed(1)}`).filter(Boolean).join(' ') })
                : null,
              hovered && hover >= 0 ? h('line', { x1: hover * step + step / 2, x2: hover * step + step / 2, y1: 0, y2: H, stroke: '#888', strokeDasharray: '3 3', strokeWidth: 1 }) : null,
            ),
            h('svg', { width: W, height: volH, role: 'img', 'aria-label': '核查次数' },
              candles.map((c, i) => {
                if (c.empty) return null;
                const hh = Math.max(1, (c.count / Math.max(1, ...candles.map((x) => x.count || 0))) * (volH - 4));
                return h('rect', { key: i, x: i * step + step / 2 - cw / 2, y: volH - hh, width: cw, height: hh,
                                   fill: c.close >= c.open ? up : down, opacity: 0.55 });
              }),
            ),
          )),
      );
    }

    /** 分数柱：按窗口 min/max 归一，差异才明显；低于前一根为红，反之为绿 */
    function ColumnChart({ points, threshold, height = 96, onPick }) {
      const list = points.filter((p) => !p.empty);
      if (!list.length) return h('div', { style: cardHint }, '还没有数据。');
      const group = Math.max(1, Math.ceil(list.length / 90));
      const candles = toCandles(list.map((p) => ({ ...p, empty: false })), group);
      const vals = candles.filter((c) => !c.empty);
      const lo = Math.min(...vals.map((c) => c.close), threshold - 6);
      const hi = Math.max(...vals.map((c) => c.close), threshold + 2);
      const span = Math.max(4, hi - lo);
      const W = Math.max(320, candles.length * 9);
      const step = W / Math.max(candles.length, 1);
      const barW = Math.max(3, Math.min(9, step * 0.62));
      const up = '#2e9b52', down = '#c9453f';
      const ty = height - ((threshold - lo) / span) * (height - 6) - 2;
      return h('div', null,
        h(ScrollBox, { minWidth: W, height: height + 4 },
          h('div', { style: { position: 'relative', width: W, height } },
            h('div', { style: { position: 'absolute', left: 0, right: 0, top: Math.max(0, Math.min(height - 1, ty)),
                                borderTop: '1px dashed #2e9b52', opacity: 0.6 } }),
            candles.map((c, i) => {
              if (c.empty) return null;
              const prev = i > 0 ? candles[i - 1] : null;
              const base = prev && !prev.empty ? prev.close : c.close;
              const hgt = Math.max(2, ((c.close - lo) / span) * (height - 6));
              return h('div', {
                key: i, title: `${c.full}\n分数 ${c.close.toFixed(1)}（较上一次 ${c.close >= base ? '+' : ''}${(c.close - base).toFixed(1)}）`,
                onClick: () => onPick && onPick({ path: undefined, ...c }),
                style: { position: 'absolute', left: i * step + step / 2 - barW / 2, bottom: 0, width: barW,
                         height: hgt, background: c.close >= base ? up : down, opacity: 0.9,
                         borderRadius: '2px 2px 0 0', cursor: onPick ? 'pointer' : 'default' },
              });
            }),
          )),
        h('div', { style: { ...cardHint, marginTop: 2 } },
          `柱高按 ${lo.toFixed(0)}~${hi.toFixed(0)} 分区间铺满；绿色上升、红色下降；虚线为通过分 ${threshold}`),
      );
    }

    async function getState() {
      const res = await fetch(`${ROUTE}/state`, { headers: { accept: 'application/json' } });
      if (!res.ok) throw new Error(`state ${res.status}`);
      return res.json();
    }
    async function post(path, body) {
      const res = await fetch(`${ROUTE}${path}`, { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify(body) });
      return res.json();
    }
    async function copyText(text) {
      try {
        if (navigator.clipboard?.writeText) { await navigator.clipboard.writeText(text); return true; }
      } catch { /* 落到下面的兜底 */ }
      try {
        const ta = document.createElement('textarea');
        ta.value = text; ta.style.position = 'fixed'; ta.style.opacity = '0';
        document.body.appendChild(ta); ta.select();
        const ok = document.execCommand('copy');
        document.body.removeChild(ta);
        return ok;
      } catch {
        return false;
      }
    }

    function Panel() {
      const [state, setState] = React.useState(null);
      const [error, setError] = React.useState(null);
      const [busy, setBusy] = React.useState(false);
      const [path, setPath] = React.useState('');
      const [selectedId, setSelectedId] = React.useState(null);
      const [toast, setToast] = React.useState('');
      const [projRoot, setProjRoot] = React.useState('');

      const refresh = React.useCallback(async () => {
        try {
          const next = await getState();
          setState(next);
          setPath((prev) => prev || next?.last?.path || '');
          setError(null);
        } catch (e) {
          setError(String(e.message || e));
        }
      }, []);

      React.useEffect(() => {
        void refresh();
        const id = setInterval(() => void refresh(), 10000);
        return () => clearInterval(id);
      }, [refresh]);

      React.useEffect(() => {
        if (!toast) return undefined;
        const id = setTimeout(() => setToast(''), 2600);
        return () => clearTimeout(id);
      }, [toast]);

      React.useEffect(() => {
        if (uiSynced.current || !state?.ui) return;
        uiSynced.current = true;
        const u = state.ui;
        if (u.chartMode) setChartMode(u.chartMode);
        if (u.bucket) setBucket(u.bucket);
        if (typeof u.windowN === 'number') setWindowN(u.windowN);
        if (u.focusPath !== undefined) setFocusPath(u.focusPath);
        if (typeof u.zoom === 'number') setZoom(u.zoom);
        if (u.projectRoot) setProjRoot(u.projectRoot);
        setPan({ x: Number(u.panX) || 0, y: Number(u.panY) || 0 });
      }, [state]);

      const saveUi = (patchUi) => void patch({ ui: patchUi });

      // 预览区滚轮只缩放，不滚动整个面板
      React.useEffect(() => {
        const el = previewRef.current;
        if (!el || typeof window === 'undefined') return undefined;
        const onWheel = (e) => {
          e.preventDefault();
          e.stopPropagation();
          setZoom((z) => {
            const next = Math.min(8, Math.max(0.3, z * (e.deltaY < 0 ? 1.15 : 0.87)));
            saveUi({ zoom: next });
            return next;
          });
        };
        el.addEventListener('wheel', onWheel, { passive: false });
        return () => el.removeEventListener('wheel', onWheel);
      }, [state?.last?.id]);

      const patch = async (body) => {
        setBusy(true);
        try {
          const next = await post('/config', body);
          if (next?.ok) setState(next);
        } finally {
          setBusy(false);
        }
      };
      const verify = async () => {
        if (!path.trim()) return;
        setBusy(true);
        try {
          const next = await post('/verify', { path: path.trim() });
          if (next?.ok) { setState(next); setSelectedId(null); } else setError(next?.error || '审核失败');
        } catch (e) {
          setError(String(e.message || e));
        } finally {
          setBusy(false);
        }
      };

      const t = (x) => tr(state?.lang, x);
      const threshold = state?.threshold ?? 95;
      const [chartMode, setChartMode] = React.useState('runs');
      const [bucket, setBucket] = React.useState('month');
      const [windowN, setWindowN] = React.useState(0);
      const [anchor, setAnchor] = React.useState(() => new Date());
      const [focusPath, setFocusPath] = React.useState(null);
      const [zoom, setZoom] = React.useState(1);
      const [pan, setPan] = React.useState({ x: 0, y: 0 });
      const dragRef = React.useRef(null);
      const previewRef = React.useRef(null);
      const uiSynced = React.useRef(false);
      const projectRootOf = (p) => {
        const s2 = String(p || '').replace(/\\/g, '/');
        const i = s2.toLowerCase().indexOf('/sch/');
        return i > 0 ? s2.slice(0, i) : s2;
      };
      const allHistory = state?.history || [];
      const projects = Array.from(new Set(allHistory.map((x) => projectRootOf(x.path)).filter(Boolean)));
      const history = projRoot ? allHistory.filter((x) => projectRootOf(x.path) === projRoot) : allHistory;
      const todos = state?.todos || [];
      const todoCat = (rule) => {
        if (/^S-(LABEL|NET-LABEL)/.test(rule)) return '标签';
        if (/^(H-WIRE|S-WIRE|S-CROSS|S-PARALLEL|S-BENDS|S-GRID|H-DIAGONAL)/.test(rule)) return '走线';
        if (/^(S-MODULE|S-PLACEMENT|S-MISALIGNED|S-COMP|H-COMP)/.test(rule)) return '布局';
        if (/^(S-PIN|H-OFF-PAGE)/.test(rule)) return '连通';
        return '其他';
      };
      const [todoOpen, setTodoOpen] = React.useState(false);
      const currentPath = focusPath || state?.last?.path || null;
      const pendingTodos = todos.filter((t) => !t.done).sort((a, b) => {
        const cur = (x) => (x.path === currentPath ? 0 : 1);
        if (cur(a) !== cur(b)) return cur(a) - cur(b);
        if (a.severity !== b.severity) return a.severity === 'hard' ? -1 : 1;
        return new Date(b.createdAt) - new Date(a.createdAt);
      });
      const selected = selectedId ? history.find((x) => x.id === selectedId) : state?.last;

      const pageHistory = React.useMemo(
        () => (focusPath ? history.filter((x) => x.path === focusPath).slice().reverse() : []),
        [focusPath, history],
      );
      const pageStats = React.useMemo(() => {
        if (!pageHistory.length) return null;
        const scores = pageHistory.map((x) => x.score);
        return {
          runs: pageHistory.length,
          best: Math.max(...scores),
          latest: scores[scores.length - 1],
          file: pageHistory[pageHistory.length - 1].file,
        };
      }, [pageHistory]);

      const groups = React.useMemo(() => {
        const map = new Map();
        for (const f of selected?.findings || []) {
          const key = f.rule;
          if (!map.has(key)) map.set(key, { rule: key, severity: f.severity, count: 0, sample: f.message });
          const g = map.get(key);
          g.count += 1;
          if (f.severity === 'hard') g.severity = 'hard';
        }
        return [...map.values()].sort((a, b) => (a.severity === b.severity ? b.count - a.count : a.severity === 'hard' ? -1 : 1));
      }, [selected]);

      const series = React.useMemo(
        () => buildSeries(history, { mode: chartMode, bucket, anchor, windowN }),
        [history, chartMode, bucket, anchor, windowN],
      );

      const perPage = React.useMemo(() => {
        const map = new Map();
        for (const item of history) {
          const key = item.path;
          const cur = map.get(key);
          if (!cur) map.set(key, { path: key, file: item.file, best: item.score, latest: item.score, latestAt: item.at, runs: 1 });
          else {
            cur.runs += 1;
            if (item.score > cur.best) cur.best = item.score;
            if (new Date(item.at) > new Date(cur.latestAt)) { cur.latest = item.score; cur.latestAt = item.at; cur.file = item.file; }
          }
        }
        return [...map.values()].sort((a, b) => new Date(b.latestAt) - new Date(a.latestAt));
      }, [history]);

      const todoFor = async (g) => {
        try {
          const next = await post('/todo/add', {
            path: selected?.path || path,
            rule: g.rule, severity: g.severity, message: g.sample, runId: selected?.id,
          });
          if (next?.ok) {
            setState((prev) => (prev ? { ...prev, todos: next.todos } : prev));
            setToast(next.duplicate ? '这条已在待办里了' : '已加入待办');
          }
        } catch (e) {
          setError(String(e.message || e));
        }
      };

      const toggleTodo = async (item) => {
        const next = await post('/todo/toggle', { id: item.id, done: !item.done });
        if (next?.ok) setState((prev) => (prev ? { ...prev, todos: next.todos } : prev));
      };
      const removeTodo = async (item) => {
        const next = await post('/todo/remove', { id: item.id });
        if (next?.ok) setState((prev) => (prev ? { ...prev, todos: next.todos } : prev));
      };
      const clearDone = async () => {
        const next = await post('/todo/clear', { doneOnly: true });
        if (next?.ok) setState((prev) => (prev ? { ...prev, todos: next.todos } : prev));
      };

      return h('div', { style: page },

        /* ── Hero ── */
        h('div', { style: { ...card, padding: '16px 18px' } },
          h('div', { style: { ...row, gap: 16 } },
            h('div', { style: { display: 'flex', alignItems: 'baseline', gap: 8 } },
              h('div', { style: { fontSize: 42, fontWeight: 750, lineHeight: 1 } }, selected ? selected.score.toFixed(1) : '—'),
              h('div', { style: { opacity: 0.6 } }, '/ 100'),
            ),
            selected ? chip(selected.hard === 0 && selected.score >= threshold ? 'PASS' : 'FAIL',
              selected.hard === 0 && selected.score >= threshold ? '#2e7d32' : '#b3261e') : chip('未审核', '#6b7280'),
            (!state?.gate?.locked)
              ? chip('判据未锁定', '#8a6d00')
              : (state.gate.ok ? chip('判据已锁定', '#2e7d32') : chip('判据被改动', '#b3261e')),
            state?.judgeVersion ? chip(`判据 v${state.judgeVersion}`, '#6b7280') : null,
            state?.progress
              ? chip(
                `页达标 ${state.progress.passed}/${state.progress.total}`
                  + (state.progress.stale ? `（${state.progress.stale} 页需重测）` : ''),
                state.progress.remaining.length || state.progress.stale ? '#8a6d00' : '#2e7d32')
              : null,
            h('div', { style: { flex: 1 } }),
            h('div', { style: { display: 'flex', flexDirection: 'column', alignItems: 'flex-end', gap: 4 } },
              h('label', { style: { ...row, gap: 8 } },
                h('span', { style: { fontWeight: 600 } }, '通过分'),
                h('input', {
                  type: 'number', min: 0, max: 100, value: threshold, disabled: busy,
                  style: { width: 88, padding: '6px 10px', fontSize: 24, fontWeight: 700, textAlign: 'center', borderRadius: 10 },
                  onChange: (e) => void patch({ threshold: Number(e.target.value) }),
                }),
              ),
              h('span', { style: { ...cardHint, fontSize: 11 } }, '≥ 该分且硬违规为 0 才放行'),
            ),
          ),
          selected ? meter(selected.score, threshold) : null,
          h('div', { style: { ...row, gap: 8, marginTop: 8 } },
            h('button', {
              style: btn,
              onClick: async () => {
                const next = await post('/lock', { action: 'lock' });
                if (next?.ok) setState((prev) => (prev ? { ...prev, gate: next.gate } : prev));
              },
            }, state?.gate?.locked ? '按当前判据重新锁定' : '锁定当前判据'),
            h('button', {
              style: btn,
              disabled: !state?.gate?.locked,
              onClick: async () => {
                const next = await post('/lock', { action: 'clear' });
                if (next?.ok) setState((prev) => (prev ? { ...prev, gate: next.gate } : prev));
              },
            }, '解除锁定'),
            h('span', { style: cardHint }, '锁定后，引擎/阈值/NC 任一被改，分数都不予认可'),
          ),
          h('div', { style: { ...row, gap: 6, marginTop: 10 } },
            h('span', { style: cardHint }, '档位：'),
            PRESETS.map((p) => h('button', {
              key: p.value, style: { ...btn, padding: '2px 10px', fontWeight: threshold === p.value ? 700 : 400, borderColor: threshold === p.value ? 'var(--dsh-accent-color, #247bbf)' : undefined },
              disabled: busy, onClick: () => void patch({ threshold: p.value }),
            }, `${p.label} ${p.value}`)),
            h('span', { style: { flex: 1 } }),
            h('a', { href: `${ROUTE}/export.csv`, download: true, style: { opacity: 0.75 } }, '导出 CSV'),
            h('span', { style: { opacity: 0.3 } }, '·'),
            h('a', { href: `${ROUTE}/export.md`, download: true, style: { opacity: 0.75 } }, '导出 Markdown'),
          ),
          (() => {
            const claims = Array.isArray(state?.claims) ? state.claims : [];
            const holders = [...new Set(claims.map((c) => String(c.owner || '').trim()).filter(Boolean))];
            return h('div', { style: { ...row, gap: 8, marginTop: 8, fontSize: 12 } },
              h('span', { style: { fontWeight: 600 } }, '并行占用'),
              claims.length
                ? h('span', { style: { display: 'flex', alignItems: 'center', gap: 6, flexWrap: 'wrap' } },
                  chip(`${claims.length} 页被占用`, '#8a5a00'),
                  h('span', { style: cardHint }, `占用者：${holders.join('、') || '未知'}`),
                  h('span', {
                    style: { opacity: 0.75, cursor: 'help' },
                    title: claims.map((c) => `${c.file || c.pagePath || c.path} → ${c.owner}（${c.ageSec ?? 0}s）`).join(' | '),
                  }, '明细'),
                )
                : h('span', { style: cardHint }, '0 页被占用（多代理画图时，写前先 claim）'),
              h('span', { style: { flex: 1 } }),
              h('span', { style: cardHint }, `判据 ${state?.judgeVersion ? `v${state.judgeVersion}` : '未锁定'}`),
            );
          })(),
        ),

        /* ── 分数趋势 ── */
        h('div', { style: card },
          h('div', { style: cardHead },
            h('span', { style: cardTitle }, '分数趋势'),
            h('span', { style: cardHint }, `虚线为通过分 ${threshold}`),
            h('span', { style: { flex: 1 } }),
            [['calendar', '日历'], ['runs', '按次数']].map(([k, label]) => h('button', {
              key: k, onClick: () => { setChartMode(k); saveUi({ chartMode: k }); },
              style: { ...btn, padding: '1px 8px', fontSize: 12, fontWeight: chartMode === k ? 700 : 400, borderColor: chartMode === k ? 'var(--dsh-accent-color, #247bbf)' : undefined },
            }, label)),
          ),
          chartMode === 'calendar'
            ? h('div', { style: { ...row, gap: 6, marginBottom: 4 } },
              [['day', '日'], ['week', '周'], ['month', '月'], ['year', '年']].map(([k, label]) => h('button', {
                key: k, onClick: () => { setBucket(k); saveUi({ bucket: k }); },
                style: { ...btn, padding: '1px 8px', fontSize: 12, fontWeight: bucket === k ? 700 : 400, borderColor: bucket === k ? 'var(--dsh-accent-color, #247bbf)' : undefined },
              }, label)),
              h('span', { style: { flex: 1 } }),
              h('button', { style: { ...btn, padding: '0 8px' }, onClick: () => {
                const d = new Date(anchor);
                if (bucket === 'day') d.setMonth(d.getMonth() - 1);
                else if (bucket === 'week') d.setDate(d.getDate() - 7);
                else if (bucket === 'month') d.setFullYear(d.getFullYear() - 1);
                else d.setFullYear(d.getFullYear() - 3);
                setAnchor(d);
              } }, '◀'),
              h('span', { style: { ...cardHint, minWidth: 96, textAlign: 'center' } },
                bucket === 'day' ? `${anchor.getFullYear()}-${String(anchor.getMonth() + 1).padStart(2, '0')}`
                  : bucket === 'week' ? '当周'
                    : bucket === 'month' ? `${anchor.getFullYear()} 年`
                      : `${anchor.getFullYear() - 2}—${anchor.getFullYear()}`),
              h('button', { style: { ...btn, padding: '0 8px' }, onClick: () => {
                const d = new Date(anchor);
                if (bucket === 'day') d.setMonth(d.getMonth() + 1);
                else if (bucket === 'week') d.setDate(d.getDate() + 7);
                else if (bucket === 'month') d.setFullYear(d.getFullYear() + 1);
                else d.setFullYear(d.getFullYear() + 3);
                setAnchor(d);
              } }, '▶'),
            )
            : h('div', { style: { ...row, gap: 6, marginBottom: 4 } },
              h('span', { style: cardHint }, '最近'),
              [5, 10, 15, 30, 0].map((n) => h('button', {
                key: n, onClick: () => { setWindowN(n); saveUi({ windowN: n }); },
                style: { ...btn, padding: '1px 8px', fontSize: 12, fontWeight: windowN === n ? 700 : 400, borderColor: windowN === n ? 'var(--dsh-accent-color, #247bbf)' : undefined },
              }, n === 0 ? '全部' : `${n} 次`)),
            ),
          h(KLineChart, { points: series, threshold }),
          h('div', { style: { marginTop: 10, paddingTop: 8, borderTop: '1px solid var(--dsh-border-color, rgba(127,127,127,.18))' } },
            h('div', { style: { ...row, marginBottom: 2 } },
              h('span', { style: { fontWeight: 600 } }, '柱状对比'),
              h('span', { style: cardHint }, '一次画满整个区间；空档为 0，虚线柱表示当天无记录'),
            ),
            h(ColumnChart, {
              points: series, threshold,
              onPick: (p) => { if (p.path) { setFocusPath(p.path); saveUi({ focusPath: p.path }); } },
            }),
          ),
        ),

        /* ── 专项查看：某一页的曲线与统计 ── */
        focusPath && pageStats ? h('div', { style: card },
          h('div', { style: cardHead },
            h('span', { style: cardTitle }, '专项查看'),
            h('span', { style: cardHint }, pageStats.file || focusPath),
            h('span', { style: { flex: 1 } }),
            h('button', { style: btn, onClick: () => { setFocusPath(null); saveUi({ focusPath: null }); } }, '返回全部'),
          ),
          h('div', { style: row },
            h('span', null, `次数 ${pageStats.runs}`),
            h('span', null, `最佳 ${pageStats.best.toFixed(1)}`),
            h('span', null, `最近 ${pageStats.latest.toFixed(1)}`),
            chip(pageStats.best >= threshold ? '达标' : '未达标', pageStats.best >= threshold ? '#2e7d32' : '#8a6d00'),
          ),
          h(KLineChart, { points: buildSeries(pageHistory, { mode: 'runs', windowN: 0 }), threshold }),
          h(ColumnChart, { points: buildSeries(pageHistory, { mode: 'runs', windowN: 0 }), threshold, height: 72 }),
        ) : null,

        state?.gate?.locked && !state.gate.ok
          ? h('div', { style: { ...card, borderColor: '#b3261e' } },
            h('div', { style: { color: '#b3261e', fontWeight: 650 } }, '判据被改动'),
            h('div', { style: cardHint }, '当前引擎文件 / 阈值 / NC 配置与锁定值不一致，本次分数不予认可；请核对后点「按当前判据重新锁定」。'))
          : null,

        state?.reminder ? h('div', {
          style: { ...card, borderColor: '#b3261e', background: 'rgba(179,38,30,.08)' },
        },
          h('div', { style: { color: '#b3261e', fontWeight: 700, marginBottom: 4 } },
            `未达标 ${state.reminder.remaining.length} 页 —— 不得收工`),
          h('div', { style: cardHint }, state.reminder.text),
          h('div', { style: { fontSize: 12, marginTop: 4 } }, state.reminder.remaining.slice(0, 8).join(' · ')),
        ) : null,

        /* ── 本轮结果 ── */
        h('div', { style: card },
          h('div', { style: cardHead }, h('span', { style: cardTitle }, '本轮结果'), h('span', { style: cardHint }, '这一页的判定、数量与耗时')),
          selected
            ? h('div', null,
              h('div', { style: row },
                h('span', null, `判定 ${selected.verdict.toUpperCase()}`),
                h('span', null, `硬违规 ${selected.hard}`),
                h('span', null, `软违规 ${selected.soft}`),
                h('span', { style: { opacity: 0.7 } }, `${selected.durationMs ?? '—'} ms`),
                selected.mustContinue ? chip('未达标·须继续', '#b3261e') : null,
              ),
              h('div', { style: { ...cardHint, marginTop: 4 } }, `${selected.file} · ${new Date(selected.at).toLocaleString()}`),
            )
            : h('div', { style: cardHint }, '还没有跑过审核。填一页原理图路径，点“重新审核”。'),
        ),

        /* ── 原理图待办（开关打开后才显示） ── */
        state?.autoTodo !== 'off' ? h('div', { style: card },
          h('div', { style: cardHead },
            h('span', { style: cardTitle }, t('原理图待办')),
            pendingTodos.length ? chip(`${pendingTodos.length} 条待修`, '#b3261e') : chip('无待办', '#2e7d32'),
            h('span', { style: cardHint }, state?.autoTodo === 'all' ? '全自动：所有问题都在列' : '只收硬违规；软建议可点“转待办”'),
            h('span', { style: { flex: 1 } }),
            h('button', { style: btn, onClick: () => setTodoOpen((v) => !v) }, todoOpen ? '收起' : '展开/收起'),
            h('button', { style: btn, onClick: () => void clearDone() }, '清除已完成'),
          ),
          todos.length === 0 ? h('div', { style: cardHint }, '还没有待办。跑一次审核，硬违规会自动变成待办。') : null,
          pendingTodos.length ? h('div', {
            onClick: () => setTodoOpen((v) => !v),
            style: { display: 'flex', flexWrap: 'wrap', gap: 6, alignItems: 'center', padding: '6px 0',
              cursor: 'pointer', fontSize: 12, opacity: 0.85, borderTop: '1px solid var(--dsh-border-color, rgba(127,127,127,.18))' },
          },
            h('span', { style: { fontWeight: 600 } }, todoOpen ? '收起列表' : `展开全部 ${pendingTodos.length} 条`),
            ...[(() => {
              const c = {};
              for (const t of pendingTodos) c[todoCat(t.rule)] = (c[todoCat(t.rule)] || 0) + 1;
              return ['硬违规', ...Object.keys(c)].filter((k, i, a) => a.indexOf(k) === i);
            })()].map((k) => {
              const n = k === '硬违规' ? pendingTodos.filter((t) => t.severity === 'hard').length
                : pendingTodos.filter((t) => todoCat(t.rule) === k).length;
              if (!n) return null;
              return h('span', { key: k, style: { padding: '0 6px', borderRadius: 8, background: 'rgba(127,127,127,.16)' } }, `${k} ${n}`);
            }),
          ) : null,
          (todoOpen ? pendingTodos : pendingTodos.slice(0, 5)).map((t) => h('div', { key: t.id, style: { display: 'flex', alignItems: 'flex-start', gap: 8, padding: '6px 0', borderTop: '1px solid var(--dsh-border-color, rgba(127,127,127,.18))', opacity: t.done ? 0.5 : 1 } },
            h('input', { type: 'checkbox', checked: !!t.done, onChange: () => void toggleTodo(t) }),
            h('div', { style: { flex: 1, minWidth: 0 } },
              h('div', { style: row },
                chip(t.severity === 'hard' ? '硬' : '软', t.severity === 'hard' ? '#b3261e' : '#8a6d00'),
                h('code', { style: { fontSize: 12 } }, t.rule),
                h('span', { style: { ...cardHint, marginLeft: 4 } }, t.file || ''),
              ),
              h('div', { style: { fontSize: 12, opacity: 0.85, textDecoration: t.done ? 'line-through' : 'none' } }, t.message),
            ),
            h('button', { style: { ...btn, padding: '1px 8px', fontSize: 12 }, onClick: () => void removeTodo(t) }, '删除'),
          )),
          toast ? h('div', { style: { ...cardHint, color: '#2e7d32', marginTop: 4 } }, toast) : null,
        ) : null,

        /* ── 审核设置 ── */
        h('div', { style: card },
          h('div', { style: cardHead }, h('span', { style: cardTitle }, '审核设置'), h('span', { style: cardHint }, '决定 AI 什么时候可以自己往下走')),
          h('label', { style: { ...row, marginBottom: 6 } },
            h('input', { type: 'checkbox', checked: !!state?.autoProceed, disabled: busy, onChange: (e) => void patch({ autoProceed: e.target.checked }) }),
            h('div', null,
              h('div', { style: { fontWeight: 600 } }, '达标自动继续'),
              h('div', { style: cardHint }, '打开：分数达标且无硬违规，AI 直接继续画，不回来问你。关闭：每轮都要你点头。'),
            ),
          ),
          h('label', { style: row },
            h('input', { type: 'checkbox', checked: !!state?.allowReview, disabled: busy, onChange: (e) => void patch({ allowReview: e.target.checked }) }),
            h('div', null,
              h('div', { style: { fontWeight: 600 } }, t('我先看图再放行')),
              h('div', { style: cardHint }, '打开：即使达标也先停下来，等你看完预览点继续；适合终版或投板前。'),
            ),
          ),
          h('div', { style: { ...row, marginTop: 6 } },
            h('div', null,
              h('div', { style: { fontWeight: 600 } }, '原理图待办（自动模式）'),
              h('div', { style: cardHint }, '关闭 / 只收硬违规 / 全部自动（含软建议，改完直接打钩即可）'),
            ),
            h('span', { style: { flex: 1 } }),
            h('select', {
              value: state?.autoTodo || 'off', disabled: busy,
              onChange: (e) => void patch({ autoTodo: e.target.value }),
              style: { padding: '3px 8px', borderRadius: 8 },
            },
              h('option', { value: 'off' }, '关闭'),
              h('option', { value: 'hard' }, '只收硬违规'),
              h('option', { value: 'all' }, '全部自动'),
            ),
          ),
          h('div', { style: { ...row, marginTop: 8 } },
            h('span', { style: { fontWeight: 600 } }, 'NC 脚'),
            h('input', {
              type: 'text', value: state?.ncPins ?? '', disabled: busy,
              placeholder: '如 J1.3,J1.4,J2.3,J2.4 或 J*.3',
              style: { flex: 1, minWidth: 220, padding: '4px 8px', borderRadius: 8 },
              onChange: (e) => void patch({ ncPins: e.target.value }),
            }),
          ),
          h('div', { style: cardHint }, '列在这里的引脚视为有意悬空，不再计未连接；支持通配符。'),
        ),

        /* ── 分科目 ── */
        selected && selected.subjects && Object.keys(selected.subjects).length
          ? h('div', { style: card },
            h('div', { style: cardHead },
              h('span', { style: cardTitle }, '分科目'),
              h('span', { style: cardHint }, selected.subjectsPass ? '全部科目通过' : '有科目未通过：总分达标也不判通过')),
            ...Object.entries(selected.subjects).map(([k, v]) => h('div', {
              key: k, style: { display: 'flex', alignItems: 'center', gap: 8, padding: '4px 0' },
            },
              chip(v.pass ? '过' : '未过', v.pass ? '#2e7d32' : '#b3261e'),
              h('span', { style: { flex: 1 } }, v.label),
              h('span', { style: { opacity: 0.7, fontSize: 12 } }, `硬 ${v.hard} · 软 ${v.soft}`),
              h('span', { style: { fontWeight: 600 } }, String(v.score)),
            )),
          )
          : null,

        /* ── 审核对象 ── */
        h('div', { style: card },
          h('div', { style: cardHead }, h('span', { style: cardTitle }, '审核对象'), h('span', { style: cardHint }, '一页原理图或整个工程文件')),
          h('details', { style: { margin: '6px 0' } },
            h('summary', { style: { cursor: 'pointer', fontWeight: 600 } }, '规则与权重（高级，默认即可）'),
            h('div', { style: cardHint }, '留空 = 引擎默认；改动会写进 state.rules，并随每次审核传给引擎。'),
            ...[
              ['overlap_tolerance', '导线重合容差', 1],
              ['wire_body_tolerance', '穿体容差', 0.5],
            ].map(([key, label, def]) => h('div', { key, style: { ...row, marginTop: 4 } },
              h('span', { style: { flex: 1, fontSize: 12 } }, label),
              h('input', {
                type: 'number', step: '0.5', placeholder: String(def),
                value: (state?.rules && state.rules[key] !== undefined) ? state.rules[key] : '',
                onChange: (e) => {
                  const v = e.target.value === '' ? undefined : Number(e.target.value);
                  const next = { ...(state?.rules || {}) };
                  if (v === undefined) delete next[key]; else next[key] = v;
                  void patch({ rules: next });
                },
                style: { width: 72, padding: '2px 6px', borderRadius: 6 },
              }),
            )),
            h('div', { style: { ...row, marginTop: 6 } },
              h('span', { style: { flex: 1, fontSize: 12 } }, '跨页信号网（允许保留 1 个标签）'),
              h('input', {
                type: 'text', placeholder: '如 I2C_*,CAM_*,UART_*',
                value: (state?.globalNets || []).join(','),
                onChange: (e) => void patch({ globalNets: e.target.value.split(',').map((x) => x.trim()).filter(Boolean) }),
                style: { width: 200, padding: '2px 6px', borderRadius: 6 },
              }),
            ),
            h('div', { style: { ...row, marginTop: 6 } },
              h('span', { style: { flex: 1, fontSize: 12 } }, '标签文字倒置检查'),
              h('input', {
                type: 'checkbox',
                checked: state?.rules?.label_rot_penalty_on !== false,
                onChange: (e) => void patch({ rules: { ...(state?.rules || {}), label_rot_penalty_on: e.target.checked } }),
              }),
            ),
            ...[['S-LABEL-COMP', '标签压件', 1.5], ['S-LABEL-LABEL', '标签互压', 1.5],
              ['S-NET-LABEL-LIMIT', '同网标签超限', 1.5], ['S-MODULE-SPARSE', '模块过散', 0.5]]
              .map(([rule, label, def]) => h('div', { key: rule, style: { ...row, marginTop: 4 } },
                h('span', { style: { flex: 1, fontSize: 12 } }, `权重·${label}`),
                h('input', {
                  type: 'number', step: '0.5', placeholder: String(def),
                  value: state?.rules?.weight?.[rule] ?? '',
                  onChange: (e) => {
                    const w = { ...((state?.rules || {}).weight || {}) };
                    if (e.target.value === '') delete w[rule]; else w[rule] = Number(e.target.value);
                    void patch({ rules: { ...(state?.rules || {}), weight: w } });
                  },
                  style: { width: 72, padding: '2px 6px', borderRadius: 6 },
                }),
              )),
            h('button', {
              style: { ...btn, marginTop: 8 },
              onClick: () => void patch({ rules: {} }),
            }, '恢复默认'),
            (Array.isArray(state?.judgeHistory) ? state.judgeHistory.filter((x) => x && x.hash) : []).length
              ? h('div', { style: { marginTop: 8 } },
                h('div', { style: { ...cardHint, marginBottom: 4 } }, '判据历史（最近 5 次锁定）'),
                ...state.judgeHistory.filter((x) => x && x.hash).map((it, i) => h('div', {
                  key: it.hash + it.at,
                  style: { display: 'flex', gap: 8, fontSize: 12, padding: '2px 0',
                    opacity: i === 0 ? 1 : 0.65 },
                },
                  h('code', null, it.hash),
                  h('span', { style: { flex: 1 } }, new Date(it.at).toLocaleString()),
                  h('span', null, `阈值 ${it.threshold}`),
                  i === 0 ? chip('当前', '#2e7d32') : null,
                )))
              : null,
          ),
          h('div', { style: { ...row, gap: 8 } },
            h('input', {
              type: 'text', value: path, placeholder: 'E:/…/sch/页名/P1.esch2',
              style: { flex: 1, minWidth: 240, padding: '6px 10px', borderRadius: 8 },
              onChange: (e) => setPath(e.target.value),
            }),
            h('button', { style: btnPrimary, disabled: busy || !path.trim(), onClick: verify }, busy ? '审核中…' : '重新审核'),
          ),
          h('div', { style: { ...cardHint, marginTop: 6 } }, '支持 .esch2 图页、.eprj3 / .eprj2 工程、.epru 文件。'),
        ),

        /* ── 问题与建议 ── */
        h('div', { style: card },
          h('div', { style: cardHead }, h('span', { style: cardTitle }, '问题与建议'), h('span', { style: cardHint }, groups.length ? `共 ${groups.length} 类，按严重度排序` : '暂无问题')),
          groups.length === 0 ? h('div', { style: cardHint }, '这一页没有报出问题（或还没审核）。') : null,
          groups.map((g) => h('div', { key: g.rule, style: { display: 'flex', alignItems: 'flex-start', gap: 10, padding: '8px 0', borderTop: '1px solid var(--dsh-border-color, rgba(127,127,127,.18))' } },
            chip(g.severity === 'hard' ? '硬' : '软', g.severity === 'hard' ? '#b3261e' : '#8a6d00'),
            h('div', { style: { flex: 1, minWidth: 0 } },
              h('div', { style: row },
                h('code', { style: { fontSize: 12, fontWeight: 600 } }, g.rule),
                h('span', { style: { opacity: 0.65, fontSize: 12 } }, `×${g.count}`),
              ),
              h('div', { style: cardHint }, ruleHelp(g.rule)),
              h('div', { style: { fontSize: 12, opacity: 0.8 } }, g.sample),
            ),
            h('button', { style: { ...btn, padding: '2px 8px', fontSize: 12 }, onClick: () => void todoFor(g) }, '转待办'),
          )),
        ),

        /* ── 预览 ── */
        h('div', { style: card },
          h('div', { style: cardHead },
            h('span', { style: cardTitle }, '图纸预览'),
            h('span', { style: cardHint }, '引擎渲染的 SVG，和 EDA 显示有细微差别'),
            h('span', { style: { flex: 1 } }),
            projects.length ? h('select', {
              value: projRoot, title: '选择项目',
              onChange: (e) => { setProjRoot(e.target.value); saveUi({ projectRoot: e.target.value }); setSelectedId(null); },
              style: { ...btn, padding: '1px 6px', fontSize: 12, maxWidth: 220 },
            }, h('option', { value: '' }, '全部项目'),
               projects.map((r) => h('option', { key: r, value: r }, r.split('/').slice(-1)[0] || r))) : null,
            h('select', {
              value: (selectedId ? (history.find((x) => x.id === selectedId)?.path || '') : (selected?.path || '')),
              title: '选择图纸',
              onChange: (e) => {
                const hit = [...history].reverse().find((x) => x.path === e.target.value);
                if (hit) { setSelectedId(hit.id); setPath(hit.path); }
              },
              style: { ...btn, padding: '1px 6px', fontSize: 12, maxWidth: 240 },
            }, history.length
              ? Array.from(new Map([...history].reverse().map((x) => [x.path, x])).values())
                  .map((x) => h('option', { key: x.path, value: x.path }, x.file || x.path.split('/').pop()))
              : h('option', { value: '' }, '（还没有图纸）')),
          ),
          selected
            ? h('div', {
              ref: previewRef,
              style: { position: 'relative', background: '#fff', borderRadius: 8, height: 420, overflow: 'hidden', cursor: 'grab', touchAction: 'none', overscrollBehavior: 'contain' },
              onMouseDown: (e) => { dragRef.current = { x: e.clientX - pan.x, y: e.clientY - pan.y }; },
              onMouseMove: (e) => {
                if (!dragRef.current) return;
                setPan({ x: e.clientX - dragRef.current.x, y: e.clientY - dragRef.current.y });
              },
              onMouseUp: () => {
                if (!dragRef.current) return;
                dragRef.current = null;
                saveUi({ panX: pan.x, panY: pan.y });
              },
              onMouseLeave: () => { dragRef.current = null; },
            },
              h('img', {
                alt: '原理图预览', draggable: false,
                src: `${ROUTE}/preview.svg?id=${encodeURIComponent(selected.id)}&path=${encodeURIComponent(selected.path || '')}`,
                style: {
                  position: 'absolute', left: '50%', top: '50%', maxWidth: '96%', maxHeight: '96%',
                  transform: `translate(calc(-50% + ${pan.x}px), calc(-50% + ${pan.y}px)) scale(${zoom})`,
                  transformOrigin: 'center center', userSelect: 'none',
                },
              }),
              h('div', { style: { position: 'absolute', right: 8, top: 8, display: 'flex', gap: 6 } },
                h('button', { style: { ...btn, padding: '1px 8px', fontSize: 12, background: 'rgba(255,255,255,.85)', color: '#333' }, onClick: () => { setZoom(1); setPan({ x: 0, y: 0 }); saveUi({ zoom: 1, panX: 0, panY: 0 }); } }, '复位'),
                h('span', { style: { ...cardHint, alignSelf: 'center', color: '#333' } }, `${Math.round(zoom * 100)}%`),
              ),
            )
            : h('div', { style: cardHint }, '审核一页后这里会画出它的 SVG。'),
          selected ? h('div', { style: { marginTop: 6 } },
            h('a', { href: `${ROUTE}/report.json?id=${encodeURIComponent(selected.id)}`, target: '_blank', rel: 'noreferrer', style: { opacity: 0.75 } }, '打开完整报告 JSON')) : null,
        ),

        /* ── 按页汇总 ── */
        h('div', { style: card },
          h('div', { style: cardHead }, h('span', { style: cardTitle }, '按页汇总'), h('span', { style: cardHint }, '同一页只看最佳与最近，不看流水账')),
          perPage.length === 0 ? h('div', { style: cardHint }, '还没有记录。') : null,
          perPage.slice(0, 30).map((p) => h('div', {
            key: p.path,
            onClick: () => { setFocusPath(p.path); saveUi({ focusPath: p.path }); },
            title: '点击只查看这一页',
            style: { ...row, padding: '6px 0', cursor: 'pointer', borderTop: '1px solid var(--dsh-border-color, rgba(127,127,127,.18))', background: focusPath === p.path ? 'var(--dsh-panel-bg, rgba(127,127,127,.12))' : 'transparent' },
          },
            h('span', { style: { flex: 1, minWidth: 0, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' } }, p.file),
            h('span', { style: { opacity: 0.65, fontSize: 12 } }, `${p.runs} 次`),
            h('span', { style: { fontWeight: 600 } }, `最近 ${p.latest.toFixed(1)}`),
            h('span', { style: { opacity: 0.75 } }, `最佳 ${p.best.toFixed(1)}`),
            chip(p.best >= threshold ? '达标' : '未达标', p.best >= threshold ? '#2e7d32' : '#8a6d00'),
          )),
        ),

        /* ── 项目记录 ── */
        h('div', { style: card },
          h('div', { style: cardHead },
            h('span', { style: cardTitle }, '项目记录'),
            h('span', { style: cardHint }, history.length ? `最近 ${history.length} 次（保留 50 条）` : '审核过的页会记在这里')),
          history.length === 0 ? h('div', { style: cardHint }, '还没有记录。') : null,
          history.slice(0, 12).map((item) => {
            const ok = item.hard === 0 && item.score >= threshold;
            const active = selected?.id === item.id;
            return h('button', {
              key: item.id,
              onClick: () => setSelectedId(item.id),
              style: {
                display: 'flex', alignItems: 'center', gap: 8, width: '100%', padding: '6px 8px', marginTop: 4,
                textAlign: 'left', cursor: 'pointer', font: 'inherit', color: 'inherit', borderRadius: 8,
                border: `1px solid ${active ? 'var(--dsh-accent-color, #247bbf)' : 'transparent'}`,
                background: active ? 'var(--dsh-panel-bg, rgba(127,127,127,.12))' : 'transparent',
              },
            },
              chip(ok ? 'PASS' : 'FAIL', ok ? '#2e7d32' : '#b3261e'),
              h('span', { style: { fontWeight: 600, minWidth: 48 } }, item.score.toFixed(1)),
              h('span', { style: { flex: 1, minWidth: 0, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' } }, item.file || item.path),
              h('span', { style: { opacity: 0.6, fontSize: 12 } }, new Date(item.at).toLocaleString()),
            );
          }),
          selectedId ? h('div', { style: { marginTop: 8 } },
            h('button', { style: btn, onClick: () => setSelectedId(null) }, '回到最新一次')) : null,
        ),

        error ? h('div', { style: { color: '#b3261e' } }, error) : null,
        h('div', { style: { ...cardHint, textAlign: 'center', paddingBottom: 8 } }, '硬违规必须为 0；软违规只降分。分数是趋势指标，不是精确测量。'),
        h('div', { style: { ...row, justifyContent: 'center', paddingBottom: 8 } },
          h('span', { style: cardHint }, t('语言')),
          h('button', { style: { ...btn, padding: '2px 10px', fontWeight: (state?.lang ?? 'zh') === 'zh' ? 700 : 400 }, onClick: () => void patch({ lang: 'zh' }) }, t('中文')),
          h('button', { style: { ...btn, padding: '2px 10px', fontWeight: state?.lang === 'en' ? 700 : 400 }, onClick: () => void patch({ lang: 'en' }) }, t('英文')),
        ),
      );
    }

    /** 输入框下方的待办开关：点一下展开逐条待办，再点一下收起 */
    function TodoDock() {
      const [state, setState] = React.useState(null);
      const [open, setOpen] = React.useState(false);
      const [busy, setBusy] = React.useState(false);

      const refresh = React.useCallback(async () => {
        try { setState(await getState()); } catch { /* 面板不可用时静默 */ }
      }, []);
      React.useEffect(() => {
        void refresh();
        const id = setInterval(() => void refresh(), 12000);
        return () => clearInterval(id);
      }, [refresh]);

      const todos = state?.todos || [];
      const pending = todos.filter((t) => !t.done);
      if (!state?.autoTodo) return null;
      const act = async (path, body) => {
        setBusy(true);
        try {
          const next = await post(path, body);
          if (next?.ok) setState((prev) => (prev ? { ...prev, todos: next.todos } : prev));
        } finally { setBusy(false); }
      };

      return h('div', { style: { margin: '6px 0 0', font: '12px/1.5 system-ui, -apple-system, "Segoe UI", sans-serif', color: 'inherit' } },
        h('button', {
          onClick: () => setOpen((v) => !v),
          style: {
            display: 'inline-flex', alignItems: 'center', gap: 6, padding: '3px 10px', borderRadius: 999,
            cursor: 'pointer', font: 'inherit', color: 'inherit',
            border: '1px solid var(--dsh-border-color, rgba(127,127,127,.4))', background: 'transparent',
          },
        },
          h('span', { style: { width: 7, height: 7, borderRadius: 999, background: pending.length ? '#b3261e' : '#2e7d32' } }),
          `原理图待办 ${pending.length}`,
          h('span', { style: { opacity: 0.6 } }, open ? '收起' : '展开'),
        ),
        open ? h('div', {
          style: {
            marginTop: 6, border: '1px solid var(--dsh-border-color, rgba(127,127,127,.3))', borderRadius: 10,
            padding: '8px 10px', background: 'var(--dsh-panel-bg, rgba(127,127,127,.05))', maxHeight: 260, overflow: 'auto',
          },
        },
          pending.length === 0 ? h('div', { style: { opacity: 0.65 } }, '没有未完成的原理图待办。审核出的硬违规会自动出现在这里。') : null,
          pending.map((t) => h('div', { key: t.id, style: { display: 'flex', alignItems: 'flex-start', gap: 8, padding: '5px 0', borderTop: '1px solid var(--dsh-border-color, rgba(127,127,127,.16))' } },
            h('input', { type: 'checkbox', checked: false, disabled: busy, onChange: () => void act('/todo/toggle', { id: t.id, done: true }) }),
            h('div', { style: { flex: 1, minWidth: 0 } },
              h('div', { style: { opacity: 0.75 } }, `${t.severity === 'hard' ? '硬' : '软'} · ${t.rule} · ${t.file || ''}`),
              h('div', null, t.message),
            ),
            h('button', { style: { cursor: 'pointer', border: 'none', background: 'transparent', color: 'inherit', opacity: 0.6 }, disabled: busy, onClick: () => void act('/todo/remove', { id: t.id }) }, '×'),
          )),
          h('div', { style: { display: 'flex', gap: 8, marginTop: 8 } },
            h('button', { style: { cursor: 'pointer', padding: '2px 10px', borderRadius: 6, border: '1px solid var(--dsh-border-color, rgba(127,127,127,.4))', background: 'transparent', color: 'inherit', font: 'inherit' }, disabled: busy, onClick: () => void act('/todo/clear', { doneOnly: true }) }, '清除已完成'),
            h('a', { href: '/api/jlc-sch/state', target: '_blank', rel: 'noreferrer', style: { opacity: 0.6, alignSelf: 'center' } }, '状态 JSON'),
          ),
        ) : null,
      );
    }

    /** 侧栏图标：有未完成待办时带红点 */
    function DrawerIcon() {
      const [alert, setAlert] = React.useState(false);
      React.useEffect(() => {
        let alive = true;
        const tick = async () => {
          try {
            const s = await getState();
            const pending = (s?.todos || []).filter((t) => !t.done).length;
            if (alive) setAlert(pending > 0);
          } catch { /* 忽略 */ }
        };
        void tick();
        const id = setInterval(() => void tick(), 15000);
        return () => { alive = false; clearInterval(id); };
      }, []);
      return h('div', { style: { position: 'relative', display: 'inline-flex' } },
        h('svg', { width: 16, height: 16, viewBox: '0 0 16 16', fill: 'currentColor', 'aria-hidden': true },
          h('path', { d: 'M2 3h5v1.8H3.8v4.4H2V3zm12 0v6.2h-1.8V4.8H9V3h5zM2 13V8.6h1.8v2.6H7V13H2zm12 0H9v-1.8h3.2V8.6H14V13zM5.6 7.2h4.8v1.6H5.6V7.2z' })),
        alert ? h('span', {
          title: '有未完成的待办',
          style: { position: 'absolute', right: -3, top: -3, width: 7, height: 7, borderRadius: 999, background: '#b3261e', boxShadow: '0 0 0 2px var(--dsh-panel-bg, #fff)' },
        }) : null,
      );
    }

    return {
      inject: ['slots'],
      apply(ctx) {
        try {
          ctx.slots.inject('sidebar.panellist', () => ctx.slots.register({
            name: 'sidebar.panellist', id: 'jlc-schematic-drawer', order: 57,
            label: () => '嘉立创原理图',
          }, DrawerIcon));
        } catch { /* ignore */ }
        try {
          ctx.slots.inject('conversation.composer.dock', () => ctx.slots.register({
            name: 'conversation.composer.dock', id: 'jlc-todos', order: 21,
          }, TodoDock));
        } catch { /* ignore */ }
        try {
          ctx.slots.inject('main', () => ctx.slots.register({ name: 'main', key: 'jlc-schematic-drawer' }, () => h(ErrorBoundary, null, h(Panel))));
        } catch { /* ignore */ }
      },
    };
  },
});
