// Box + strip plot in plain SVG: every plant is a dot, so n=12 groups stay honest.
const q = (s, p) => { const i = (s.length - 1) * p, lo = Math.floor(i), hi = Math.ceil(i); return s[lo] + (s[hi] - s[lo]) * (i - lo) }

export default function BoxPlot({ points, order, control, label, onPick, onHover, active, letters }) {
  const W = 960, H = 340, L = 64, R = 16, T = letters ? 30 : 16, B = 70
  const vals = points.map(p => p.value)
  if (!vals.length) return <p className="muted">沒有可畫的資料 / nothing to plot</p>
  let lo = Math.min(...vals), hi = Math.max(...vals)
  const pad = (hi - lo || Math.abs(hi) || 1) * 0.08; lo -= pad; hi += pad
  const y = v => T + (H - T - B) * (1 - (v - lo) / (hi - lo))
  const bw = (W - L - R) / Math.max(order.length, 1)
  const x = i => L + bw * (i + 0.5)
  const ticks = Array.from({ length: 5 }, (_, i) => lo + (hi - lo) * (i / 4))
  const fmt = v => Math.abs(v) >= 1000 ? Math.round(v).toLocaleString() : v.toFixed(Math.abs(v) < 10 ? 3 : 1)
  const ctrlPts = points.filter(p => p.condition === control).map(p => p.value)
  const ctrlMean = ctrlPts.length ? ctrlPts.reduce((a, b) => a + b, 0) / ctrlPts.length : null
  return (
    <svg viewBox={`0 0 ${W} ${H}`} width="100%" role="img" aria-label={`${label} by condition`}>
      {ticks.map(t => <g key={t}><line x1={L} x2={W - R} y1={y(t)} y2={y(t)} stroke="var(--line)" />
        <text x={L - 8} y={y(t) + 4} textAnchor="end" fontSize="12" fill="var(--muted)">{fmt(t)}</text></g>)}
      <text x={14} y={(T + H - B) / 2} fontSize="12" fill="var(--muted)" transform={`rotate(-90 14 ${(T + H - B) / 2})`} textAnchor="middle">{label}</text>
      {ctrlMean !== null && <line x1={L} x2={W - R} y1={y(ctrlMean)} y2={y(ctrlMean)} stroke="var(--muted)" strokeDasharray="5 4" />}
      {order.map((c, i) => {
        const s = points.filter(p => p.condition === c).map(p => p.value).sort((a, b) => a - b)
        const cx = x(i), w = Math.min(46, bw * 0.55)
        const box = s.length >= 3 ? [q(s, 0.25), q(s, 0.5), q(s, 0.75)] : null
        return <g key={c}>
          {letters?.[c] && s.length > 0 && <text x={cx} y={y(s[s.length - 1]) - 9} textAnchor="middle" fontSize="13" fontWeight="700" fill="var(--checkc)">{letters[c]}</text>}
          {box && <>
            <line x1={cx} x2={cx} y1={y(s[0])} y2={y(s[s.length - 1])} stroke="var(--accent2)" />
            <rect x={cx - w / 2} y={y(box[2])} width={w} height={Math.max(1, y(box[0]) - y(box[2]))} fill="none" stroke="var(--accent2)" strokeWidth="1.5" />
            <line x1={cx - w / 2} x2={cx + w / 2} y1={y(box[1])} y2={y(box[1])} stroke="var(--accent2)" strokeWidth="2.5" />
          </>}
          {points.filter(p => p.condition === c).map((p, k) => {
            const jx = cx + ((k * 7919) % 23 - 11) * (w / 30)
            return <circle key={p.id} cx={jx} cy={y(p.value)} r={p.id === active ? 7 : 4.5} onClick={() => onPick?.(p)} style={{ cursor: 'pointer', pointerEvents: 'all' }}
              onMouseEnter={() => onHover?.(p)} onMouseLeave={() => onHover?.(null)}
              fill={p.flagged ? 'none' : 'var(--accent)'} stroke={p.lower_bound ? 'var(--orange)' : 'var(--accent)'} strokeWidth={p.lower_bound ? 2 : 1.2}>
              <title>{`${p.filename}\n${fmt(p.value)}${p.flagged ? '\n未確認 not reviewed' : ''}${p.lower_bound ? '\n超出畫面：低估值 cut by frame' : ''}`}</title></circle>
          })}
          <text x={cx} y={H - B + 18} textAnchor="middle" fontSize="12" fill={c === control ? 'var(--text)' : 'var(--muted)'}
            fontWeight={c === control ? 700 : 400} transform={order.length > 14 ? `rotate(-45 ${cx} ${H - B + 18})` : undefined}>{c}{c === control ? ' ★' : ''}</text>
        </g>
      })}
    </svg>
  )
}
