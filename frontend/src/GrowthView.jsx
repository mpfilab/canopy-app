import { useEffect, useMemo, useRef, useState } from 'react'
import LineChart from './LineChart.jsx'
import { api, pfmt, SERIES, shortDate } from './lib.js'

// ④ 比時間 / 比植株 (backend/growth.py). mode 'time': one growth curve per treatment and the change of every plant
// between two dates. mode 'plant': one treatment, one line per plant.
const MAX_LINES = 8                                   // the palette has eight colours that stay apart; more lines are not readable

export default function GrowthView({ exp, mode, trait, label, fmtV, inclUnrev, patchExp, setErr, openLb }) {
  const [g, setG] = useState(null)
  const [batch, setBatch] = useState('')
  const [slots, setSlots] = useState(null)            // { treatment: colour slot }: a treatment keeps its colour while others come and go
  const [d0, setD0] = useState('')
  const [d1, setD1] = useState('')
  const [one, setOne] = useState('')                  // mode 'plant': the treatment shown
  const [plant, setPlant] = useState(null)            // mode 'plant': the plant picked (key)
  const [showTable, setShowTable] = useState(true)
  const seq = useRef(0)
  const chosen = useMemo(() => (slots ? Object.keys(slots) : null), [slots])
  const control = exp.control_light || ''

  useEffect(() => {
    const q = new URLSearchParams({ trait, batch, d0, d1, control, include_unreviewed: inclUnrev })
    if (mode === 'time' && chosen) q.set('lights', chosen.join(','))
    const n = ++seq.current
    const t = setTimeout(() => api(`/api/exps/${exp.id}/growth?${q}`).then(r => { if (n === seq.current) setG(r) }).catch(e => setErr(e.message)), 120)
    return () => clearTimeout(t)
  }, [exp.id, trait, batch, chosen, d0, d1, control, inclUnrev, mode, setErr])
  useEffect(() => {                                   // first answer (or another batch): choose the treatments to draw
    if (!g) return
    if (!slots || Object.keys(slots).some(l => !g.lights.includes(l))) {
      const first = [...(g.lights.includes(control) ? [control] : []), ...g.lights.filter(l => l !== control)].slice(0, MAX_LINES)
      setSlots(Object.fromEntries(first.map((l, k) => [l, k])))
    }
    if (!one || !g.lights.includes(one)) setOne(g.lights.includes(control) ? control : g.lights[0] ?? '')
  }, [g]) // eslint-disable-line react-hooks/exhaustive-deps

  if (!g || !slots) return <p className="muted">計算中…</p>
  if (g.dates.length < 2) return <div className="panel"><p>這個實驗{g.batches.length > 1 ? '的這一批' : ''}只有一個日期（{g.dates[0] ?? '沒有日期'}），沒有時間可以比。再加入其他日期的照片就會出現生長曲線。</p></div>

  const toggle = l => setSlots(s => {
    const n = { ...s }
    if (l in n) { if (Object.keys(n).length > 1) delete n[l]; return n }
    if (Object.keys(n).length >= MAX_LINES) return s
    const used = new Set(Object.values(n))
    n[l] = [...Array(MAX_LINES).keys()].find(k => !used.has(k))
    return n
  })
  const batchSel = g.batches.length > 1 && <label>批次 <select value={g.batch} onChange={e => { setBatch(e.target.value); setPlant(null) }}>
    {g.batches.map(b => <option key={b} value={b}>{b || '（沒有批次）'}</option>)}<option value="*">全部合在一起</option></select></label>
  const bySeries = Object.fromEntries(g.series.map(s => [s.light, s]))
  const ch = g.change
  const an = ch?.omnibus?.anova

  if (mode === 'time') {
    const shown = g.lights.filter(l => l in slots)
    const series = shown.map(l => ({ key: l, name: l + (l === control ? ' ★' : ''), color: SERIES[slots[l]], points: bySeries[l].points.map(p => ({ date: p.date, value: p.mean, sd: p.sd, n: p.n })) }))
    return <>
      <div className="panel">
        <div className="ctrl" style={{ marginTop: 0, gap: 12 }}>
          {batchSel}
          <label>對照處理 <select value={control} onChange={e => patchExp({ control_light: e.target.value })}>
            <option value="">（不選）</option>{g.lights.map(l => <option key={l}>{l}</option>)}</select></label>
          <span className="small muted">要畫的處理（最多 {MAX_LINES} 條線）：</span>
        </div>
        <div className="chips" style={{ marginTop: 8, marginBottom: 0 }}>
          {g.lights.map(l => <button key={l} className={`chip ${l in slots ? 'on' : ''}`} disabled={!(l in slots) && shown.length >= MAX_LINES} onClick={() => toggle(l)}>
            {l in slots && <span className="lckey" style={{ background: SERIES[slots[l]] }} />}{l}</button>)}
        </div>
      </div>
      <div className="plotwrap"><LineChart dates={g.dates} series={series} label={label} fmt={fmtV} xSub={daySub(g)} xTitle={dayTitle(g)} whiskers={shown.length <= 4} mark={ch ? [ch.d0, ch.d1] : []} /></div>
      <p className="legendline small">每個點 = 那一天這個處理所有植株的平均{shown.length <= 4 ? '，直線 = ± 1 個標準差' : '（線多於 4 條時不畫標準差，數字在下面的表）'} · 橫軸照實際日期排 · 滑過圖看每個處理當天的數值</p>
      <label className="chk small"><input type="checkbox" checked={showTable} onChange={e => setShowTable(e.target.checked)} /> 顯示數字表</label>
      {showTable && <div className="tbl"><table>
        <thead><tr><th style={{ textAlign: 'left' }}>處理｜平均 ± SD（n）</th>{g.dates.map(d => <th key={d}>{shortDate(d)}</th>)}</tr></thead>
        <tbody>{shown.map(l => <tr key={l}><td style={{ textAlign: 'left' }}><span className="lckey" style={{ background: SERIES[slots[l]] }} />{l}{l === control ? ' ★ 對照' : ''}</td>
          {g.dates.map(d => { const p = bySeries[l].points.find(x => x.date === d); return <td key={d}>{p ? <>{fmtV(p.mean)}{p.sd != null && <span className="muted"> ± {fmtV(p.sd)}</span>} <span className="muted">({p.n})</span></> : '—'}</td> })}</tr>)}</tbody>
      </table></div>}

      {ch && <>
        <div className="ch2"><h3>每一株的變化量</h3>
          <label className="small">從 <select value={ch.d0} onChange={e => setD0(e.target.value)}>{g.dates.slice(0, -1).map(d => <option key={d} value={d}>{shortDate(d)}</option>)}</select></label>
          <label className="small">到 <select value={ch.d1} onChange={e => setD1(e.target.value)}>{g.dates.filter(d => d > ch.d0).map(d => <option key={d} value={d}>{shortDate(d)}</option>)}</select></label>
          <span className="muted small">變化量 = 同一株在後面日期的數值 − 前面日期的數值。只算兩天都有的植株。</span></div>
        <div className="tbl"><table>
          <thead><tr><th style={{ textAlign: 'left' }}>處理</th><th>配對株數</th><th>{shortDate(ch.d0)} 平均</th><th>{shortDate(ch.d1)} 平均</th><th>平均變化</th><th>SD</th><th>平均變化 %</th>
            <th>有沒有變<span className="tip">ⓘ<span>配對 t 檢定：這個處理每一株的變化量是不是 0；各處理的 p 用 Holm 校正</span></span></th>
            <th>和對照差多少</th><th>Dunnett p<span className="tip">ⓘ<span>各處理的變化量和對照處理的變化量比較；p &lt; 0.05 以藍字標示</span></span></th>
            <th>分群<span className="tip">ⓘ<span>用變化量做 Tukey HSD：有共同字母的處理之間，變化量沒有顯著差異</span></span></th></tr></thead>
          <tbody>{ch.rows.map(r => <tr key={r.light} className={r.p_dunnett != null && r.p_dunnett < 0.05 ? 'hit' : ''}>
            <td style={{ textAlign: 'left' }}><span className="lckey" style={{ background: SERIES[slots[r.light]] }} />{r.light}{r.is_control ? ' ★ 對照' : ''}</td>
            <td className={r.n_pairs < Math.max(r.n_d0, r.n_d1) ? 'warnc' : ''} title={`${shortDate(ch.d0)} 有 ${r.n_d0} 株，${shortDate(ch.d1)} 有 ${r.n_d1} 株`}>{r.n_pairs}</td>
            <td>{r.mean_d0 == null ? '–' : fmtV(r.mean_d0)}</td><td>{r.mean_d1 == null ? '–' : fmtV(r.mean_d1)}</td>
            <td><b>{r.mean_change == null ? '–' : (r.mean_change > 0 ? '+' : '') + fmtV(r.mean_change)}</b></td><td>{r.sd_change == null ? '–' : fmtV(r.sd_change)}</td>
            <td>{r.mean_pct == null ? '–' : `${r.mean_pct > 0 ? '+' : ''}${r.mean_pct.toFixed(1)}%`}</td>
            <td>{r.p_paired == null ? '–' : r.p_paired < 0.001 ? 'p < 0.001' : `p = ${pfmt(r.p_paired)}`}</td>
            <td>{r.is_control ? '—' : r.vs_control == null ? '–' : (r.vs_control > 0 ? '+' : '') + fmtV(r.vs_control)}</td>
            <td>{r.is_control ? '—' : pfmt(r.p_dunnett)}</td><td className="warnc"><b>{r.letters ?? '–'}</b></td></tr>)}</tbody>
        </table></div>
        <p className="small">{an && an.F != null ? <>處理之間的變化量：ANOVA F({an.df_between}, {an.df_within}) = {an.F.toFixed(2)}，p = {pfmt(an.p)}。</> : '處理不到兩個或株數太少，沒有做處理之間的檢定。'}
          {!control && ' 還沒選對照處理：沒有 Dunnett 檢定。'}
          {ch.rows.some(r => r.n_pairs < Math.max(r.n_d0, r.n_d1)) && <span className="warnc"> 黃色的配對株數比那天的株數少：有植株只在其中一天出現（或被排除），沒有算進變化量。</span>}</p>
        {ch.rows.some(r => r.n_d0 !== r.n_d1) && <p className="small warnc">⚠️ {ch.rows.filter(r => r.n_d0 !== r.n_d1).map(r => `${r.light}（${r.n_d0} 株 → ${r.n_d1} 株）`).join('、')} 兩天的株數不一樣。如果是某張照片少數了一株，那張照片裡後面的株號會整個往前移，變化量就會配到不同的植株。請先回 ① 的「資料夾與處理」把株數修對、重新切出，再看這幾個處理的結果。</p>}
      </>}
      <Notes g={g} />
    </>
  }

  // ---- mode 'plant': one treatment, one line per plant ----
  const mine = g.plants.filter(p => p.light === one)
  const key = p => `${p.batch}|${p.plant}`
  const sel = mine.find(p => key(p) === plant) ?? null
  const first = g.dates[0], last = g.dates[g.dates.length - 1]
  const series = [
    ...mine.map(p => ({ key: key(p), name: `第 ${p.plant} 株${g.batch === '*' && p.batch ? `（${p.batch}）` : ''}`, muted: true, points: g.dates.filter(d => d in p.values).map(d => ({ date: d, value: p.values[d] })) })),
    ...(bySeries[one] ? [{ key: '__mean', name: `${one} 平均`, color: SERIES[0], bold: true, points: bySeries[one].points.map(p => ({ date: p.date, value: p.mean, sd: p.sd, n: p.n })) }] : []),
  ]
  const items = p => g.dates.filter(d => d in p.ids).map(d => ({ id: p.ids[d], rev: p.revs[d], label: shortDate(d), title: `${one} 第 ${p.plant} 株 ${d}`, group: `${one} 第 ${p.plant} 株`, sub: fmtV(p.values[d]) }))
  return <>
    <div className="panel">
      <div className="ctrl" style={{ marginTop: 0, gap: 12 }}>
        {batchSel}
        <span className="small muted">看哪一個處理：</span>
      </div>
      <div className="chips" style={{ marginTop: 8, marginBottom: 0 }}>
        {g.lights.map(l => <button key={l} className={`chip ${l === one ? 'on' : ''}`} onClick={() => { setOne(l); setPlant(null) }}>{l}</button>)}
      </div>
    </div>
    {!mine.length ? <p className="muted">這個處理沒有帶株號的植株，沒辦法一株一株追蹤。</p> : <>
      <div className="plotwrap"><LineChart dates={g.dates} series={series} label={label} fmt={fmtV} xSub={daySub(g)} xTitle={dayTitle(g)} active={plant} onPick={k => setPlant(k === plant ? null : k)} /></div>
      <p className="legendline small">灰線 = 一株（滑過去會變色，點一下選它，下面出現它每一天的樣子）· 粗線 = 這個處理的平均 · 橫軸照實際日期排</p>
      {sel && <div className="condblock">
        <div className="ch"><b>{one} 第 {sel.plant} 株</b><span className="muted small">每個日期切出的影像；點一下看大圖</span>
          <button className="ghost small" onClick={() => setPlant(null)}>取消選取</button></div>
        <div className="strip">{items(sel).map((im, k) => <button key={im.id} className="pthumb" onClick={() => openLb(items(sel), k)} title={im.title}>
          <img loading="lazy" src={`/api/exps/${exp.id}/images/${im.id}/crop.jpg?v=${im.rev ?? 0}`} alt={im.title} />
          <span className="plab">{im.label}</span><span className="psub">{im.sub}</span></button>)}</div>
      </div>}
      <div className="tbl"><table>
        <thead><tr><th style={{ textAlign: 'left' }}>株號</th>{g.dates.map(d => <th key={d}>{shortDate(d)}</th>)}<th>{shortDate(first)} → {shortDate(last)}</th></tr></thead>
        <tbody>{mine.map(p => {
          const dv = first in p.values && last in p.values ? p.values[last] - p.values[first] : null
          return <tr key={key(p)} className={key(p) === plant ? 'hit' : ''} onClick={() => setPlant(key(p) === plant ? null : key(p))} style={{ cursor: 'pointer' }}>
            <td style={{ textAlign: 'left' }}>第 {p.plant} 株{g.batch === '*' && p.batch ? `（${p.batch}）` : ''}</td>
            {g.dates.map(d => <td key={d} className={p.flagged.includes(d) ? 'warnc' : ''} title={p.flagged.includes(d) ? '這一天的影像還沒確認，或植株超出畫面' : ''}>{d in p.values ? fmtV(p.values[d]) : '—'}</td>)}
            <td><b>{dv == null ? '–' : (dv > 0 ? '+' : '') + fmtV(dv)}</b></td></tr>
        })}</tbody>
      </table></div>
      <p className="small muted">黃色數字 = 那一天的影像還沒確認，或植株超出畫面。點一列 = 選那一株。</p>
    </>}
    <Notes g={g} />
  </>
}

function Notes({ g }) {
  const sk = Object.entries(g.skipped || {})
  const WHY = { excluded: '已排除', 'no treatment': '沒有處理', 'no date': '沒有日期', 'no plant / error': '沒有找到植株', 'flagged, not reviewed': '黃框還沒確認', 'no value': '這個指標沒有數值' }
  return <>
    {(g.n_twice > 0 || g.n_no_number > 0) && <p className="small warnc">
      {g.n_twice > 0 && `${g.n_twice} 個株號在同一天出現兩次，分不出哪一張是哪一株，沒有放進每株的追蹤（回 ① 的「資料夾與處理」看株號有沒有接續）。`}
      {g.n_no_number > 0 && `${g.n_no_number} 張影像沒有株號，只算進平均。`}</p>}
    {sk.length > 0 && <p className="small muted">沒有納入：{sk.map(([k, n]) => `${WHY[k] ?? k} ${n} 張`).join('、')}。</p>}
    <div className="note">⚠️ {g.note}</div>
  </>
}

// With a transplanting / sowing date set for the batch (step 5), the dates of the charts also say the age of the plants.
const daySub = g => (Object.keys(g.days || {}).length ? d => (g.days[d] != null ? `${g.days[d]} 天` : '') : undefined)
const dayTitle = g => (Object.keys(g.days || {}).length ? `日期，下面一行是${{ sowing: '播種', start: '實驗開始' }[g.day0_kind] || '定植'}後天數` : undefined)
