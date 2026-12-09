/**
 * Client half: a compact reviewer panel docked under the composer.
 *
 * It shows the last verdict/score, lets the user set the pass threshold and the
 * two switches, re-runs the audit, and (only when the review switch is on)
 * expands the SVG preview so the user can eyeball the drawing before accepting.
 */
window.__ModuleLoader__.load({
  id: 'dsh-jlc-schematic-drawer',
  factory(require) {
    const React = require('react');
    const h = React.createElement;
    const ROUTE = '/api/jlc-sch';

    const box = {
      margin: '4px 0 0', padding: '8px 10px', borderRadius: 10,
      border: '1px solid var(--dsh-border-color, rgba(127,127,127,.35))',
      background: 'var(--dsh-panel-bg, rgba(127,127,127,.06))',
      font: '12px/1.5 system-ui, -apple-system, "Segoe UI", sans-serif',
      color: 'inherit',
    };
    const row = { display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' };
    const badge = (ok, text) => h('span', {
      style: {
        padding: '1px 8px', borderRadius: 999, fontWeight: 600,
        color: '#fff', background: ok ? '#2e7d32' : '#b3261e',
      },
    }, text);
    const btn = {
      padding: '2px 10px', borderRadius: 6, cursor: 'pointer',
      border: '1px solid var(--dsh-border-color, rgba(127,127,127,.45))',
      background: 'transparent', color: 'inherit', font: 'inherit',
    };

    async function getState() {
      const res = await fetch(`${ROUTE}/state`, { headers: { accept: 'application/json' } });
      if (!res.ok) throw new Error(`state ${res.status}`);
      return res.json();
    }
    async function post(path, body) {
      const res = await fetch(`${ROUTE}${path}`, {
        method: 'POST',
        headers: { 'content-type': 'application/json' },
        body: JSON.stringify(body),
      });
      return res.json();
    }

    function Panel() {
      const [state, setState] = React.useState(null);
      const [error, setError] = React.useState(null);
      const [busy, setBusy] = React.useState(false);
      const [open, setOpen] = React.useState(false);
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
      const threshold = state?.threshold ?? 85;
      const passed = last ? last.hard === 0 && last.score >= threshold : false;

      return h('div', { style: box },
        h('div', { style: row },
          h('strong', { style: { fontWeight: 600 } }, '嘉立创原理图核查'),
          last
            ? badge(passed, `${passed ? 'PASS' : 'FAIL'} ${last.score.toFixed(1)}`)
            : h('span', { style: { opacity: 0.7 } }, '尚未审核'),
          last ? h('span', { style: { opacity: 0.7 } },
            `硬 ${last.hard} · 软 ${last.soft} · 阈值 ${threshold}`) : null,
          h('span', { style: { flex: 1 } }),
          h('label', { style: row }, '通过分',
            h('input', {
              type: 'number', min: 0, max: 100, value: threshold, disabled: busy,
              style: { width: 56, padding: '1px 4px' },
              onChange: (e) => void patch({ threshold: Number(e.target.value) }),
            })),
          h('label', { style: row },
            h('input', {
              type: 'checkbox', checked: !!state?.autoProceed, disabled: busy,
              onChange: (e) => void patch({ autoProceed: e.target.checked }),
            }), '达标自动继续'),
          h('label', { style: row },
            h('input', {
              type: 'checkbox', checked: !!state?.allowReview, disabled: busy,
              onChange: (e) => {
                void patch({ allowReview: e.target.checked });
                setOpen(e.target.checked);
              },
            }), '我先看图'),
        ),
        h('div', { style: { ...row, marginTop: 6 } },
          h('input', {
            type: 'text', value: path, placeholder: '原理图绝对路径，例如 E:/…/sch/页名/P1.esch2',
            style: { flex: 1, minWidth: 240, padding: '2px 6px' },
            onChange: (e) => setPath(e.target.value),
          }),
          h('button', { style: btn, disabled: busy || !path.trim(), onClick: verify }, busy ? '审核中…' : '重新审核'),
          last ? h('button', { style: btn, onClick: () => setOpen((v) => !v) }, open ? '收起预览' : '看预览') : null,
          last ? h('a', { href: `${ROUTE}/report.json`, target: '_blank', rel: 'noreferrer', style: { opacity: 0.75 } }, '报告 JSON') : null,
        ),
        error ? h('div', { style: { marginTop: 4, color: '#b3261e' } }, error) : null,
        last?.findings?.length
          ? h('div', { style: { marginTop: 4, opacity: 0.85 } },
            last.findings.slice(0, 3).map((f, i) => h('div', { key: i }, `· ${f.rule} ${f.message}`)))
          : null,
        open && last?.svgPath
          ? h('img', {
            alt: '原理图预览', src: `${ROUTE}/preview.svg?v=${encodeURIComponent(last.at)}`,
            style: { marginTop: 8, width: '100%', maxHeight: 420, objectFit: 'contain', background: '#fff', borderRadius: 6 },
          })
          : null,
      );
    }

    return {
      inject: ['slots'],
      apply(ctx) {
        ctx.slots.inject('conversation.composer.dock', () => ctx.slots.register({
          name: 'conversation.composer.dock', id: 'jlc-schematic-drawer', order: 20,
        }, Panel));
      },
    };
  },
});
