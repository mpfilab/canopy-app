import { useEffect, useMemo, useRef, useState } from 'react'
import LineChart from './LineChart.jsx'
import { api, num, SERIES, shortDate } from './lib.js'

// ④ 看光譜 (backend/growth.spectrum): the mean reflectance curve of every treatment on one date.
// Only plants cut from a photo that came with band photos have a spectrum (backend/spectral.py).
const MAX_LINES = 8

export default function SpectrumView({ exp, inclUnrev, setInclUnrev, setErr, openGuide }) {
  const [g, setG] = useState(null)
  const [batch, setBatch] = useState('')
  const [date, setDate] = useState('')
  const [slots, setSlots] = useState(null)            // { treatment: colour slot }
  const [showTable, setShowTable] = useState(true)
  const seq = useRef(0)
  const control = exp.control_light || ''

  useEffect(() => {
    const q = new URLSearchParams({ batch, date, include_unreviewed: inclUnrev })
    const n = ++seq.current
    api(`/api/exps/${exp.id}/spectrum?${q}`).then(r => { if (n === seq.current) setG(r) }).catch(e => setErr(e.message))
  }, [exp.id, batch, date, inclUnrev, setErr])
  useEffect(() => {
    if (!g) return
    if (!slots || Object.keys(slots).some(l => !g.lights.includes(l)) || !Object.keys(slots).length) {
      const first = [...(g.lights.includes(control) ? [control] : []), ...g.lights.filter(l => l !== control)].slice(0, MAX_LINES)
      setSlots(Object.fromEntries(first.map((l, k) => [l, k])))
    }
  }, [g]) // eslint-disable-line react-hooks/exhaustive-deps
  const xs = useMemo(() => (g?.wavelengths ?? []).map(String), [g])

  if (!g || !slots) return <p className="muted">計算中…</p>
  if (!g.series.length) return <div className="panel"><p>這個{g.batches.length > 1 ? '批次' : '實驗'}還沒有帶光譜的植株。整張切株上傳時要連同波段照片（<code>…__L630.png</code>）一起上傳，切株後才有反射率。</p></div>
  const toggle = l => setSlots(s => {
    const n = { ...s }
    if (l in n) { if (Object.keys(n).length > 1) delete n[l]; return n }
    if (Object.keys(n).length >= MAX_LINES) return s
    const used = new Set(Object.values(n))
    n[l] = [...Array(MAX_LINES).keys()].find(k => !used.has(k))
    return n
  })
  const shown = g.lights.filter(l => l in slots)
  const by = Object.fromEntries(g.series.map(s => [s.light, s]))
  const series = shown.map(l => ({ key: l, name: l + (l === control ? ' ★' : ''), color: SERIES[slots[l]],
    points: by[l].points.map(p => ({ date: String(p.nm), value: p.mean, sd: p.sd, n: p.n })) }))
  const fmt = v => num(v, 1)
  const noBands = g.skipped?.['no band photos'] ?? 0
  const over = Object.entries(g.overexposed ?? {})
  return <>
    <div className="panel">
      <div className="ctrl" style={{ marginTop: 0, gap: 12 }}>
        {g.batches.length > 1 && <label>批次 <select value={g.batch} onChange={e => setBatch(e.target.value)}>
          {g.batches.map(b => <option key={b} value={b}>{b || '（沒有批次）'}</option>)}<option value="*">全部合在一起</option></select></label>}
        {g.dates.length > 1 && <label>日期 <select value={g.date} onChange={e => setDate(e.target.value)}>
          {g.dates.map(d => <option key={d} value={d}>{shortDate(d) || '（沒有日期）'}</option>)}</select></label>}
        <label className="chk"><input type="checkbox" checked={inclUnrev} onChange={e => setInclUnrev(e.target.checked)} /> 納入還沒確認的黃框照片</label>
        <span className="small muted">要畫的處理（最多 {MAX_LINES} 條線）：</span>
      </div>
      <div className="chips" style={{ marginTop: 8, marginBottom: 0 }}>
        {g.lights.map(l => <button key={l} className={`chip ${l in slots ? 'on' : ''}`} disabled={!(l in slots) && shown.length >= MAX_LINES} onClick={() => toggle(l)}>
          {l in slots && <span className="lckey" style={{ background: SERIES[slots[l]] }} />}{l}<span className="muted small"> n={by[l].n}</span></button>)}
      </div>
    </div>
    <div className="plotwrap"><LineChart dates={xs} xNum={g.wavelengths} xLabel={d => d} xTitle="波長（nm）" series={series} label="反射率 (%)" fmt={fmt} whiskers={shown.length <= 4} /></div>
    <p className="legendline small">每個點 = {shortDate(g.date) || '這一天'}這個處理所有植株在該波段的平均反射率{shown.length <= 4 ? '，直線 = ± 1 個標準差' : '（線多於 4 條時不畫標準差，數字在下面的表）'} · 橫軸照實際波長排 · 滑過圖看數值</p>
    <p className="small muted spec-note">反射率 = 波段照片上屬於這一株的像素平均（100% = 儀器的白色參考）。要做檢定，回到「比處理」在指標選單選某個波段或光譜指數。{noBands > 0 ? ` 有 ${noBands} 株沒有波段照片，不在圖上。` : ''} <a href="#" onClick={e => { e.preventDefault(); openGuide('spectral') }}>光譜怎麼算 →</a></p>
    {over.length > 0 && <p className="small warnc spec-note">波段照片過曝：{over.map(([nm, n]) => `${nm} nm 有 ${n} 株`).join('、')}超過 1% 的像素達到上限，這些植株在該波段沒有數值（表中的 n 會比較少），用到該波段的指數也留空。Excel 的 spectral_dropped_bands 會列出是哪幾株。</p>}
    <label className="chk small"><input type="checkbox" checked={showTable} onChange={e => setShowTable(e.target.checked)} /> 顯示數字表</label>
    {showTable && <div className="tbl"><table className="spec-tbl">
      <thead><tr><th style={{ textAlign: 'left' }}>處理｜平均反射率 (%)</th><th>n</th>{g.wavelengths.map(w => <th key={w}>{w}</th>)}</tr></thead>
      <tbody>{shown.map(l => <tr key={l}><td style={{ textAlign: 'left' }}><span className="lckey" style={{ background: SERIES[slots[l]] }} />{l}{l === control ? ' ★' : ''}</td><td>{by[l].n}</td>
        {g.wavelengths.map(w => { const p = by[l].points.find(x => x.nm === w); return <td key={w} title={p?.sd != null ? `± ${num(p.sd, 2)}（n=${p.n}）` : ''}>{p ? num(p.mean, 1) : '–'}</td> })}</tr>)}</tbody>
    </table></div>}
  </>
}
