/**
 * Client half: a right-side panel (sidebar entry + main panel), same placement
 * pattern as PCB Forge — not a strip under the composer.
 *
 * It shows the last verdict/score, lets the user set the pass threshold and the
 * two switches, re-runs the audit, and (only when the review switch is on)
 * shows the SVG preview so the user can eyeball the drawing before accepting.
 */
window.__ModuleLoader__.load({
  id: 'dsh-jlc-schematic-drawer',
  factory(require) {
    const React = require('react');
    const h = React.createElement;
    const ROUTE = '/api/jlc-sch';

    const page = { display: 'flex', flexDirection: 'column', gap: 10, padding: 16, height: '100%', boxSizing: 'border-box', overflow: 'auto', color: 'inherit', font: '13px/1.6 system-ui, -apple-system, "Segoe UI", sans-serif' };
    const row = { display: 'flex', alignItems: 'center', gap: 10, flexWrap: 'wrap' };
    const card = { border: '1px solid var(--dsh-border-color, rgba(127,127,127,.3))', borderRadius: 10, padding: '10px 12px' };
    const btn = { padding: '4px 12px', borderRadius: 6, cursor: 'pointer', border: '1px solid var(--dsh-border-color, rgba(127,127,127,.45))', background: 'transparent', color: 'inherit', font: 'inherit' };

    const badge = (ok, text) => h('span', {
      style: { padding: '1px 10px', borderRadius: 999, fontWeight: 600, color: '#fff', background: ok ? '#2e7d32' : '#b3261e' },
    }, text);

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
        const id = setInterval(() => void refresh(), 8000);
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
          if (next?.ok) setState(next);
          else setError(next?.error || '审核失败');
        } catch (e) {
          setError(String(e.message || e));
        } finally {
          setBusy(false);
        }
      };

      const last = state?.last;
      const threshold = state?.threshold ?? 95;
      const passed = last ? last.hard === 0 && last.score >= threshold : false;

      return h('div', { style: page },
        h('div', { style: row },
          h('strong', { style: { fontSize: 16, fontWeight: 650 } }, '嘉立创原理图核查'),
          last ? badge(passed, `${passed ? 'PASS' : 'FAIL'} ${last.score.toFixed(1)}`) : h('span', { style: { opacity: 0.7 } }, '尚未审核'),
          last ? h('span', { style: { opacity: 0.7 } }, `硬 ${last.hard} · 软 ${last.soft}`) : null,
          h('span', { style: { flex: 1 } }),
          h('label', { style: row }, '通过分',
            h('input', {
              type: 'number', min: 0, max: 100, value: threshold, disabled: busy,
              style: { width: 64, padding: '2px 6px' },
              onChange: (e) => void patch({ threshold: Number(e.target.value) }),
            })),
        ),
        h('div', { style: { ...row, gap: 16 } },
          h('label', { style: row },
            h('input', { type: 'checkbox', checked: !!state?.autoProceed, disabled: busy, onChange: (e) => void patch({ autoProceed: e.target.checked }) }),
            '达标自动继续（不打断会话）'),
          h('label', { style: row },
            h('input', { type: 'checkbox', checked: !!state?.allowReview, disabled: busy, onChange: (e) => void patch({ allowReview: e.target.checked }) }),
            '我先看图再放行'),
        ),
        h('div', { style: { ...row, ...card } },
          h('input', {
            type: 'text', value: path, placeholder: '原理图绝对路径，例如 E:/…/sch/页名/P1.esch2',
            style: { flex: 1, minWidth: 260, padding: '4px 8px' },
            onChange: (e) => setPath(e.target.value),
          }),
          h('button', { style: btn, disabled: busy || !path.trim(), onClick: verify }, busy ? '审核中…' : '重新审核'),
          last ? h('a', { href: `${ROUTE}/report.json`, target: '_blank', rel: 'noreferrer', style: { opacity: 0.75 } }, '报告 JSON') : null,
        ),
        error ? h('div', { style: { color: '#b3261e' } }, error) : null,
        last
          ? h('div', { style: { opacity: 0.7 } }, `${new Date(last.at).toLocaleString()} · ${last.durationMs} ms · ${last.verdict.toUpperCase()}${last.passed ? '（达标）' : '（未达标）'}`)
          : null,
        last?.findings?.length
          ? h('div', { style: { ...card } },
            h('div', { style: { fontWeight: 600, marginBottom: 4 } }, `问题 ${last.findings.length} 条`),
            last.findings.map((f, i) => h('div', { key: i, style: { padding: '2px 0' } }, `· [${f.severity}] ${f.rule} ${f.message}`)))
          : null,
        last?.svgPath
          ? h('div', { style: { ...card, flex: 1, minHeight: 320, display: 'flex', justifyContent: 'center', alignItems: 'center', background: '#fff' } },
            h('img', {
              alt: '原理图预览', src: `${ROUTE}/preview.svg?v=${encodeURIComponent(last.at)}`,
              style: { maxWidth: '100%', maxHeight: '100%', objectFit: 'contain' },
            }))
          : h('div', { style: { ...card, opacity: 0.65 } }, '还没有预览。审核一页后这里会画出它的 SVG。'),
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
