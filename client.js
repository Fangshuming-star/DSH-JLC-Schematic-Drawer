/**
 * Client half: a full panel in the left sidebar list (same placement pattern as
 * PCB Forge), organized as graphical cards:
 *
 *   hero（分数 + 通过分） / 本轮结果 / 审核设置 / 审核对象 / 问题与建议 / 图纸预览 / 项目记录
 *
 * The pass score is the hero control, not a stray input: it is the number the
 * whole gate turns on.
 */
window.__ModuleLoader__.load({
  id: 'dsh-jlc-schematic-drawer',
  factory(require) {
    const React = require('react');
    const h = React.createElement;
    const ROUTE = '/api/jlc-sch';

    // 规则说明：面板里每条问题都要让人看懂“这是什么、要不要改”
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
    const cardHead = { display: 'flex', alignItems: 'baseline', gap: 8, marginBottom: 8 };
    const cardTitle = { fontWeight: 650, fontSize: 14 };
    const cardHint = { opacity: 0.6, fontSize: 12 };
    const btn = { padding: '5px 14px', borderRadius: 8, cursor: 'pointer', border: '1px solid var(--dsh-border-color, rgba(127,127,127,.45))', background: 'transparent', color: 'inherit', font: 'inherit' };
    const btnPrimary = { ...btn, background: 'var(--dsh-accent-color, #247bbf)', borderColor: 'transparent', color: '#fff', fontWeight: 600 };
    const chip = (text, color) => h('span', { style: { padding: '0 8px', borderRadius: 999, fontSize: 12, color: '#fff', background: color } }, text);
    const meter = (score, threshold) => {
      const pct = Math.max(0, Math.min(100, score));
      return h('div', { style: { position: 'relative', height: 10, borderRadius: 999, background: 'var(--dsh-border-color, rgba(127,127,127,.25))', overflow: 'hidden', marginTop: 10 } },
        h('div', { style: { width: `${pct}%`, height: '100%', background: pct >= threshold ? '#2e7d32' : '#e08a00' } }),
        h('div', { title: `通过分 ${threshold}`, style: { position: 'absolute', left: `calc(${threshold}% - 1px)`, top: -2, bottom: -2, width: 2, background: 'currentColor', opacity: 0.55 } }));
    };

    async function getState() {
      const res = await fetch(`${ROUTE}/state`, { headers: { accept: 'application/json' } });
      if (!res.ok) throw new Error(`state ${res.status}`);
      return res.json();
    }
    async function post(path, body) {
      const res = await fetch(`${ROUTE}${path}`, { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify(body) });
      return res.json();
    }

    function Panel() {
      const [state, setState] = React.useState(null);
      const [error, setError] = React.useState(null);
      const [busy, setBusy] = React.useState(false);
      const [path, setPath] = React.useState('');
      const [selectedId, setSelectedId] = React.useState(null);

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
      const selected = selectedId ? history.find((x) => x.id === selectedId) : state?.last;
      const last = state?.last;
      const score = selected?.score;
      const passed = selected ? selected.hard === 0 && selected.score >= threshold : false;

      // 按规则汇总问题，便于按类修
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

      return h('div', { style: page },

        /* ── Hero：分数与通过分 ── */
        h('div', { style: { ...card, padding: '16px 18px' } },
          h('div', { style: { ...row, gap: 16 } },
            h('div', { style: { display: 'flex', alignItems: 'baseline', gap: 8 } },
              h('div', { style: { fontSize: 40, fontWeight: 750, lineHeight: 1 } }, score != null ? score.toFixed(1) : '—'),
              h('div', { style: { opacity: 0.6 } }, '/ 100'),
            ),
            selected ? chip(passed ? 'PASS' : 'FAIL', passed ? '#2e7d32' : '#b3261e') : chip('未审核', '#6b7280'),
            h('div', { style: { flex: 1 } }),
            h('div', { style: { display: 'flex', flexDirection: 'column', alignItems: 'flex-end', gap: 2 } },
              h('label', { style: { ...row, gap: 8 } },
                h('span', { style: { fontWeight: 600 } }, '通过分'),
                h('input', {
                  type: 'number', min: 0, max: 100, value: threshold, disabled: busy,
                  style: { width: 84, padding: '6px 10px', fontSize: 22, fontWeight: 700, textAlign: 'center', borderRadius: 10 },
                  onChange: (e) => void patch({ threshold: Number(e.target.value) }),
                }),
              ),
              h('span', { style: { ...cardHint, fontSize: 11 } }, '≥ 该分且硬违规为 0 才放行'),
            ),
          ),
          score != null ? meter(score, threshold) : null,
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
          groups.map((g) => h('div', { key: g.rule, style: { ...row, alignItems: 'flex-start', padding: '6px 0', borderTop: '1px solid var(--dsh-border-color, rgba(127,127,127,.18))' } },
            chip(g.severity === 'hard' ? '硬' : '软', g.severity === 'hard' ? '#b3261e' : '#8a6d00'),
            h('div', { style: { flex: 1, minWidth: 0 } },
              h('div', { style: row },
                h('code', { style: { fontSize: 12, fontWeight: 600 } }, g.rule),
                h('span', { style: { opacity: 0.65, fontSize: 12 } }, `×${g.count}`),
              ),
              h('div', { style: cardHint }, ruleHelp(g.rule)),
              h('div', { style: { fontSize: 12, opacity: 0.8 } }, g.sample),
            ),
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

        /* ── 项目记录 ── */
        h('div', { style: card },
          h('div', { style: cardHead },
            h('span', { style: cardTitle }, '项目记录'),
            h('span', { style: cardHint }, history.length ? `最近 ${history.length} 次（保留 50 条）` : '审核过的页会记在这里')),
          history.length === 0 ? h('div', { style: cardHint }, '还没有记录。') : null,
          history.map((item) => {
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

    function DrawerIcon() {
      return h('svg', { width: 16, height: 16, viewBox: '0 0 16 16', fill: 'currentColor', 'aria-hidden': true },
        h('path', { d: 'M2 3h5v1.8H3.8v4.4H2V3zm12 0v6.2h-1.8V4.8H9V3h5zM2 13V8.6h1.8v2.6H7V13H2zm12 0H9v-1.8h3.2V8.6H14V13zM5.6 7.2h4.8v1.6H5.6V7.2z' }));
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
          ctx.slots.inject('main', () => ctx.slots.register({ name: 'main', key: 'jlc-schematic-drawer' }, Panel));
        } catch { /* ignore */ }
      },
    };
  },
});
