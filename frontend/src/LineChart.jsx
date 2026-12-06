import { useRef, useState } from 'react'
import { SERIES, shortDate } from './lib.js'

// Line chart in plain SVG for values over dates.
//   series: [{ key, name, color, muted, bold, points: [{ date, value, sd, n }] }]
//   muted series are drawn thin and grey (one line per plant); the pointer picks the nearest one.
// Hover: a vertical hairline snaps to the nearest date and one tooltip lists every coloured series at that date.
// The eight series colours are the dark steps of the chart palette, checked against this app's card colour
// (scripts of the dataviz skill: lightness band, CVD separation of neighbours, contrast >= 3:1).
const DAY = 86400000
const iso = d => /^\d{4}-\d{2}-\d{2}$/.test(d)

// xNum: numbers parallel to `dates` (e.g. wavelengths): the x axis is then spaced by them. xLabel: text of an x value. xTitle: axis title.
// xSub: a second line under each x label (e.g. the age of the plants on that date); it is also shown in the tooltip.
export default function LineChart({ dates, series, label, fmt, whiskers, active, onPick, mark = [], xNum, xLabel = shortDate, xTitle, xSub }) {
  const W = 960, H = xSub ? 376 : 360, L = 64, T = 18, B = xSub ? 62 : 46
  const coloured = series.filter(s => !s.muted)
  const direct = coloured.length <= 4                      // few lines: name them at their right end as well
  const R = direct ? 96 : 18
  const box = useRef(null)
  const [hov, setHov] = useState(null)                     // { i: date index, key: nearest muted series }
  const all = series.flatMap(s => s.points.flatMap(p => (whiskers && !s.muted && p.sd != null ? [p.value - p.sd, p.value + p.sd] : [p.value])))
  if (!all.length || !dates.length) return <p className="muted">沒有可畫的資料</p>
  let lo = Math.min(...all), hi = Math.max(...all)
  const pad = (hi - lo || Math.abs(hi) || 1) * 0.08; lo -= pad; hi += pad
  const y = v => T + (H - T - B) * (1 - (v - lo) / (hi - lo))
  const real = !xNum && dates.every(iso) && dates.length > 1  // real dates: the spacing shows the days between visits
  const t0 = real ? Date.parse(dates[0]) : 0, span = real ? (Date.parse(dates[dates.length - 1]) - t0) / DAY : dates.length - 1
  const xi = i => L + (W - L - R) * (xNum && xNum.length > 1 ? (xNum[i] - xNum[0]) / (xNum[xNum.length - 1] - xNum[0]) : span ? (real ? (Date.parse(dates[i]) - t0) / DAY : i) / span : 0.5)
  const xOf = Object.fromEntries(dates.map((d, i) => [d, xi(i)]))
  const ticks = Array.from({ length: 5 }, (_, i) => lo + (hi - lo) * (i / 4))
  const every = xNum ? 1 : Math.ceil(dates.length / 12)
  const path = pts => pts.map((p, k) => `${k ? 'L' : 'M'}${xOf[p.date].toFixed(1)},${y(p.value).toFixed(1)}`).join(' ')
  const at = (s, d) => s.points.find(p => p.date === d)

  const move = e => {
    const r = box.current.getBoundingClientRect()
    const px = (e.clientX - r.left) / r.width * W, py = (e.clientY - r.top) / r.height * H
    let i = 0
    dates.forEach((_, k) => { if (Math.abs(xi(k) - px) < Math.abs(xi(i) - px)) i = k })
    let key = null, best = 28                              // a plant line is picked when the pointer is within 28 px of it
    for (const s of series) {
      if (!s.muted) continue
      const p = at(s, dates[i])
      if (p && Math.abs(y(p.value) - py) < best) { best = Math.abs(y(p.value) - py); key = s.key }
    }
    setHov({ i, key })
  }
  const lit = hov?.key ?? active
  const hd = hov ? dates[hov.i] : null
  const tipRows = hov ? [...series.filter(s => s.muted && s.key === lit), ...coloured].map(s => ({ s, p: at(s, hd) })).filter(x => x.p) : []
  const ends = direct ? coloured.map(s => ({ s, p: s.points[s.points.length - 1] })).filter(x => x.p).sort((a, b) => y(a.p.value) - y(b.p.value)) : []
  let lastY = -99
  return (
    <div className="lc" ref={box}>
      <svg viewBox={`0 0 ${W} ${H}`} width="100%" role="img" aria-label={`${label} ${xTitle ?? 'over dates'}`}
        onPointerMove={move} onPointerLeave={() => setHov(null)} onClick={() => hov?.key && onPick?.(hov.key)} style={{ cursor: hov?.key && onPick ? 'pointer' : 'default' }}>
        {ticks.map(t => <g key={t}><line x1={L} x2={W - R} y1={y(t)} y2={y(t)} stroke="var(--line)" />
          <text x={L - 8} y={y(t) + 4} textAnchor="end" fontSize="12" fill="var(--muted)">{fmt(t)}</text></g>)}
        <text x={14} y={(T + H - B) / 2} fontSize="12" fill="var(--muted)" transform={`rotate(-90 14 ${(T + H - B) / 2})`} textAnchor="middle">{label}</text>
        {dates.map((d, i) => (i % every === 0 || mark.includes(d)) && <text key={d} x={xi(i)} y={H - B + 18} textAnchor="middle" fontSize="12"
          fill={mark.includes(d) ? 'var(--text)' : 'var(--muted)'} fontWeight={mark.includes(d) ? 700 : 400}>{xLabel(d)}{xSub?.(d) && <tspan x={xi(i)} dy="15" fontWeight="400" fill="var(--muted)">{xSub(d)}</tspan>}</text>)}
        {xTitle && <text x={(L + W - R) / 2} y={H - 6} textAnchor="middle" fontSize="12" fill="var(--muted)">{xTitle}</text>}
        {hov && <line x1={xi(hov.i)} x2={xi(hov.i)} y1={T} y2={H - B} stroke="var(--muted)" />}
        {series.filter(s => s.muted && s.key !== lit).map(s => <path key={s.key} d={path(s.points)} fill="none" stroke="var(--muted)" strokeWidth="1.2" opacity=".45" strokeLinejoin="round" strokeLinecap="round" />)}
        {coloured.map(s => <g key={s.key}>
          {whiskers && s.points.map(p => p.sd != null && <line key={p.date} x1={xOf[p.date]} x2={xOf[p.date]} y1={y(p.value - p.sd)} y2={y(p.value + p.sd)} stroke={s.color} strokeWidth="1.2" opacity=".7" />)}
          <path d={path(s.points)} fill="none" stroke={s.color} strokeWidth={s.bold ? 3 : 2} strokeLinejoin="round" strokeLinecap="round" />
          {s.points.map(p => <circle key={p.date} cx={xOf[p.date]} cy={y(p.value)} r={hd === p.date ? 5.5 : 4} fill={s.color} stroke="var(--card)" strokeWidth="2" />)}
        </g>)}
        {series.filter(s => s.muted && s.key === lit).map(s => <g key={s.key}>
          <path d={path(s.points)} fill="none" stroke={SERIES[1]} strokeWidth="2.5" strokeLinejoin="round" strokeLinecap="round" />
          {s.points.map(p => <circle key={p.date} cx={xOf[p.date]} cy={y(p.value)} r="4" fill={SERIES[1]} stroke="var(--card)" strokeWidth="2" />)}
        </g>)}
        {ends.map(({ s, p }) => {
          const yy = Math.max(y(p.value), lastY + 14); lastY = yy
          return <text key={s.key} x={xOf[p.date] + 10} y={yy + 4} fontSize="12" fill="var(--text)">{s.name}</text>
        })}
      </svg>
      {hov && tipRows.length > 0 && <div className="lctip" style={xi(hov.i) / W > 0.6 ? { right: `${100 - xi(hov.i) / W * 100 + 1.5}%` } : { left: `${xi(hov.i) / W * 100 + 1.5}%` }}>
        <div className="muted">{xNum ? `${xLabel(hd)}${xTitle ? ` ${xTitle.replace(/^.*（|）$/g, '')}` : ''}` : `${hd}${xSub?.(hd) ? `（${xSub(hd)}）` : ''}`}</div>
        {tipRows.map(({ s, p }) => <div key={s.key} className="lcrow">
          <span className="lckey" style={{ background: s.muted ? SERIES[1] : s.color }} /><b>{fmt(p.value)}</b>
          {p.sd != null && <span className="muted">± {fmt(p.sd)}</span>}<span>{s.name}</span>{p.n != null && <span className="muted">n={p.n}</span>}</div>)}
      </div>}
      {(coloured.length > 1 || series.some(s => s.muted)) && <div className="lclegend">{coloured.map(s => <span key={s.key}><span className="lckey" style={{ background: s.color }} />{s.name}</span>)}
        {series.some(s => s.muted) && <span><span className="lckey" style={{ background: 'var(--muted)' }} />每一株</span>}</div>}
    </div>
  )
}
