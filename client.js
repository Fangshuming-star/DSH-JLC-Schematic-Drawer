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

    /** 最近 N 次的迷你折线：横轴时间、纵轴分数，虚线为通过分 */
    function Sparkline({ entries, threshold, width = 320, height = 64 }) {
      if (!entries.length) return h('div', { style: cardHint }, '还没有数据点。');
      const pts = entries.slice(-12);
      const stepX = pts.length > 1 ? (width - 8) / (pts.length - 1) : 0;
      const y = (v) => height - 8 - (pct(v) / 100) * (height - 16);
      const coords = pts.map((p, i) => [4 + i * stepX, y(p.score)]);
      const line = coords.map(([x, yy]) => `${x.toFixed(1)},${yy.toFixed(1)}`).join(' ');
      const ty = y(threshold);
      return h('svg', { width: '100%', height, viewBox: `0 0 ${width} ${height}`, preserveAspectRatio: 'none', role: 'img', 'aria-label': '分数趋势' },
        h('line', { x1: 4, x2: width - 4, y1: ty, y2: ty, stroke: 'currentColor', strokeOpacity: 0.35, strokeDasharray: '4 4', strokeWidth: 1 }),
        h('polyline', { points: line, fill: 'none', stroke: '#247bbf', strokeWidth: 2, strokeLinejoin: 'round' }),
        coords.map(([x, yy], i) => h('circle', { key: i, cx: x, cy: yy, r: 2.6, fill: pts[i].score >= threshold ? '#2e7d32' : '#e08a00' })),
      );
    }


    /** 横向条形：按页最佳分，最多 8 页；宽度按分数比例 */
    function Bars({ items, threshold }) {
      if (!items.length) return h('div', { style: cardHint }, '还没有可统计的页面。');
      const top = items.slice(0, 8);
      return h('div', { style: { display: 'flex', flexDirection: 'column', gap: 6, marginTop: 6 } },
        top.map((it) => {
          const v = pct(it.value);
          return h('div', { key: it.label, style: { display: 'flex', alignItems: 'center', gap: 8 } },
            h('span', { style: { width: 120, flex: '0 0 120px', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap', fontSize: 12, opacity: 0.8 }, title: it.label }, it.label),
            h('div', { style: { flex: 1, height: 12, borderRadius: 999, background: 'var(--dsh-border-color, rgba(127,127,127,.25))', overflow: 'hidden' } },
              h('div', { style: { width: `${v}%`, height: '100%', background: it.value >= threshold ? '#2e7d32' : '#e08a00' } })),
            h('span', { style: { width: 42, textAlign: 'right', fontSize: 12, fontWeight: 600 } }, it.value.toFixed(1)),
          );
        }));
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

      const threshold = state?.threshold ?? 95;
      const history = state?.history || [];
      const todos = state?.todos || [];
      const pendingTodos = todos.filter((t) => !t.done);
      const selected = selectedId ? history.find((x) => x.id === selectedId) : state?.last;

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
        ),

        /* ── 分数趋势 ── */
        h('div', { style: card },
          h('div', { style: cardHead },
            h('span', { style: cardTitle }, '分数趋势'),
            h('span', { style: cardHint }, `最近 ${Math.min(12, history.length)} 次；虚线为通过分 ${threshold}`)),
          h(Sparkline, { entries: history.slice(0, 12).reverse(), threshold }),
          history.length ? h('div', { style: { ...cardHint, marginTop: 4 } },
            `最低 ${Math.min(...history.slice(0, 12).map((x) => x.score)).toFixed(1)} · 最高 ${Math.max(...history.slice(0, 12).map((x) => x.score)).toFixed(1)}`) : null,
          h('div', { style: { marginTop: 12, paddingTop: 10, borderTop: '1px solid var(--dsh-border-color, rgba(127,127,127,.18))' } },
            h('div', { style: { ...row, marginBottom: 2 } },
              h('span', { style: { fontWeight: 600 } }, '按页最佳分'),
              h('span', { style: cardHint }, '条形越长越好；绿=达标')),
            h(Bars, { items: perPage.map((p) => ({ label: p.file, value: p.best })), threshold }),
          ),
        ),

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
              ),
              h('div', { style: { ...cardHint, marginTop: 4 } }, `${selected.file} · ${new Date(selected.at).toLocaleString()}`),
            )
            : h('div', { style: cardHint }, '还没有跑过审核。填一页原理图路径，点“重新审核”。'),
        ),

        /* ── 待办 ── */
        h('div', { style: card },
          h('div', { style: cardHead },
            h('span', { style: cardTitle }, '待办'),
            pendingTodos.length ? chip(`${pendingTodos.length} 条待修`, '#b3261e') : chip('无待办', '#2e7d32'),
            h('span', { style: cardHint }, '硬违规会自动入列；软建议可点“转待办”加入'),
            h('span', { style: { flex: 1 } }),
            h('button', { style: btn, onClick: () => void clearDone() }, '清除已完成'),
          ),
          todos.length === 0 ? h('div', { style: cardHint }, '还没有待办。跑一次审核，硬违规会自动变成待办。') : null,
          todos.slice(0, 20).map((t) => h('div', { key: t.id, style: { display: 'flex', alignItems: 'flex-start', gap: 8, padding: '6px 0', borderTop: '1px solid var(--dsh-border-color, rgba(127,127,127,.18))', opacity: t.done ? 0.5 : 1 } },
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
        ),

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
              h('div', { style: { fontWeight: 600 } }, '我先看图再放行'),
              h('div', { style: cardHint }, '打开：即使达标也先停下来，等你看完预览点继续；适合终版或投板前。'),
            ),
          ),
        ),

        /* ── 审核对象 ── */
        h('div', { style: card },
          h('div', { style: cardHead }, h('span', { style: cardTitle }, '审核对象'), h('span', { style: cardHint }, '一页原理图或整个工程文件')),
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
          h('div', { style: cardHead }, h('span', { style: cardTitle }, '图纸预览'), h('span', { style: cardHint }, '引擎渲染的 SVG，和 EDA 显示有细微差别')),
          selected?.svgPath
            ? h('div', { style: { background: '#fff', borderRadius: 8, padding: 8, display: 'flex', justifyContent: 'center' } },
              h('img', {
                alt: '原理图预览',
                src: `${ROUTE}/preview.svg?id=${encodeURIComponent(selected.id)}`,
                style: { maxWidth: '100%', maxHeight: 460, objectFit: 'contain' },
              }))
            : h('div', { style: cardHint }, '审核一页后这里会画出它的 SVG。'),
          selected ? h('div', { style: { marginTop: 6 } },
            h('a', { href: `${ROUTE}/report.json?id=${encodeURIComponent(selected.id)}`, target: '_blank', rel: 'noreferrer', style: { opacity: 0.75 } }, '打开完整报告 JSON')) : null,
        ),

        /* ── 按页汇总 ── */
        h('div', { style: card },
          h('div', { style: cardHead }, h('span', { style: cardTitle }, '按页汇总'), h('span', { style: cardHint }, '同一页只看最佳与最近，不看流水账')),
          perPage.length === 0 ? h('div', { style: cardHint }, '还没有记录。') : null,
          perPage.slice(0, 10).map((p) => h('div', { key: p.path, style: { ...row, padding: '6px 0', borderTop: '1px solid var(--dsh-border-color, rgba(127,127,127,.18))' } },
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
          `待办 ${pending.length}`,
          h('span', { style: { opacity: 0.6 } }, open ? '收起' : '展开'),
        ),
        open ? h('div', {
          style: {
            marginTop: 6, border: '1px solid var(--dsh-border-color, rgba(127,127,127,.3))', borderRadius: 10,
            padding: '8px 10px', background: 'var(--dsh-panel-bg, rgba(127,127,127,.05))', maxHeight: 260, overflow: 'auto',
          },
        },
          pending.length === 0 ? h('div', { style: { opacity: 0.65 } }, '没有未完成待办。审核出的硬违规会自动出现在这里。') : null,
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
          ctx.slots.inject('main', () => ctx.slots.register({ name: 'main', key: 'jlc-schematic-drawer' }, Panel));
        } catch { /* ignore */ }
      },
    };
  },
});
