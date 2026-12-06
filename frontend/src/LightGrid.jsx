import { useCallback, useEffect, useState } from 'react'
import { api, num } from './lib.js'

// Light conditions typed in by the lab: one row per batch + treatment, one column per channel (backend/lightrec.py).
// Cells are kept as text while editing; nothing is stored until "儲存". A block copied from Excel can be pasted
// into a cell: it fills the cells to the right and below.
export default function LightGrid({ eid, setErr, onSaved }) {
  const [o, setO] = useState(null)
  const [cells, setCells] = useState({})           // {row key: {channel key: text}}
  const [hours, setHours] = useState({})           // {batch: text}
  const [chan, setChan] = useState([])
  const [dirty, setDirty] = useState(false)
  const [busy, setBusy] = useState(false)
  const [edit, setEdit] = useState(false)          // editing the columns
  const take = useCallback(d => {
    setO(d); setChan(d.channels); setDirty(false)
    setCells(Object.fromEntries(d.rows.map(r => [r.key, Object.fromEntries(Object.entries(r.values).map(([k, v]) => [k, String(v)]))])))
    setHours(Object.fromEntries(d.batches.map(b => [b, d.photoperiod[b] != null ? String(d.photoperiod[b]) : ''])))
  }, [])
  useEffect(() => { api(`/api/exps/${eid}/light`).then(take).catch(e => setErr(e.message)) }, [eid, take, setErr])
  if (!o) return null
  const set = (rk, ck, v) => { setCells(c => ({ ...c, [rk]: { ...c[rk], [ck]: v } })); setDirty(true) }
  const paste = (e, ri, ci) => {
    const text = e.clipboardData.getData('text')
    if (!/[\t\n]/.test(text.trim())) return          // one value: the ordinary paste
    e.preventDefault()
    const block = text.replace(/\r/g, '').replace(/\n+$/, '').split('\n').map(l => l.split('\t'))
    setCells(c => {
      const n = { ...c }
      block.forEach((line, i) => { const row = o.rows[ri + i]; if (!row) return
        n[row.key] = { ...n[row.key] }
        line.forEach((v, j) => { const ch = chan[ci + j]; if (ch) n[row.key][ch.key] = v.trim() }) })
      return n
    })
    setDirty(true)
  }
  const save = async () => {
    setBusy(true)
    try {
      const values = Object.fromEntries(o.rows.map(r => [r.key, cells[r.key] || {}]))
      take(await api(`/api/exps/${eid}/light`, { method: 'PUT', body: JSON.stringify({ channels: chan, values, photoperiod: hours }) })); setEdit(false); onSaved?.()
    } catch (e) { setErr(e.message) }
    setBusy(false)
  }
  const total = r => { const v = chan.filter(c => c.par).map(c => parseFloat(cells[r.key]?.[c.key])).filter(x => !Number.isNaN(x)); return v.length ? v.reduce((a, b) => a + b, 0) : null }
  const dli = r => { const t = total(r), h = parseFloat(hours[r.batch]); return t != null && h > 0 ? t * h * 0.0036 : null }
  const setCh = (i, patch) => { setChan(chan.map((c, j) => j === i ? { ...c, ...patch } : c)); setDirty(true) }
  return (
    <div className="panel">
      <h3 style={{ marginTop: 0 }}>4 · 光條件：每一批、每個處理的燈怎麼設</h3>
      <p className="small muted">app 只知道處理的名稱（常常是層架的名稱）。燈實際怎麼設，在這裡一格一格填；同一個層架在下一批可以是另一種光，所以每一批各填一次。可以從 Excel 複製一整塊，點一格後貼上。這一項選填：不填，資料包就只有處理的名稱。</p>
      {!o.rows.length ? <p className="muted small">還沒有帶處理名稱的植株。</p> : <>
        <div className="ctrl" style={{ marginTop: 0 }}>
          {o.batches.map(b => <label key={b}>{b || '（沒有批次）'} 每天照光 <input className="txt num" style={{ width: 70 }} type="number" min="0" max="24" step="0.5" value={hours[b] ?? ''} placeholder="小時"
            onChange={e => { setHours({ ...hours, [b]: e.target.value }); setDirty(true) }} aria-label={`${b || '沒有批次'} 的光週期`} /> 小時</label>)}
          <button className="ghost small" onClick={() => setEdit(!edit)}>{edit ? '收起欄位設定' : '✎ 欄位（增減、改名）'}</button>
        </div>
        {edit && <div className="panel">
          <p className="small muted" style={{ marginTop: 0 }}>每一欄是一種燈或一個要記的項目。「算進總光量」的欄會相加成光合有效總光量（遠紅光、UV 這類不要勾）。刪掉一欄，它已經填的數字也會一起刪掉。</p>
          <div className="tbl short"><table className="mini">
            <thead><tr><th style={{ textAlign: 'left' }}>欄位名稱</th><th style={{ textAlign: 'left' }}>匯出欄名</th><th style={{ textAlign: 'left' }}>單位</th><th>種類</th><th>算進總光量</th><th /></tr></thead>
            <tbody>{chan.map((c, i) => <tr key={i}>
              <td style={{ textAlign: 'left' }}><input className="txt" style={{ width: 130 }} value={c.name} onChange={e => setCh(i, { name: e.target.value })} aria-label="欄位名稱" /></td>
              <td style={{ textAlign: 'left', whiteSpace: 'nowrap' }}><code className="muted">light_</code><input className="txt" style={{ width: 110 }} value={c.key} onChange={e => setCh(i, { key: e.target.value })} aria-label="匯出欄名" /></td>
              <td style={{ textAlign: 'left' }}><input className="txt" style={{ width: 130 }} value={c.unit} onChange={e => setCh(i, { unit: e.target.value })} aria-label="單位" /></td>
              <td><select className="txt" value={c.kind} onChange={e => setCh(i, { kind: e.target.value, par: e.target.value === 'number' && c.par })} aria-label="種類"><option value="number">數字</option><option value="text">文字</option></select></td>
              <td><input type="checkbox" checked={!!c.par} disabled={c.kind !== 'number'} onChange={e => setCh(i, { par: e.target.checked })} aria-label="算進總光量" /></td>
              <td><button className="ghost small" onClick={() => { setChan(chan.filter((_, j) => j !== i)); setDirty(true) }} aria-label={`刪除 ${c.name}`}>✕</button></td></tr>)}</tbody>
          </table></div>
          <div className="ctrl"><button className="ghost small" onClick={() => { setChan([...chan, { key: `ch${chan.length + 1}`, name: '', unit: 'µmol m⁻² s⁻¹', kind: 'number', par: false, note: '' }]); setDirty(true) }}>＋ 加一欄</button></div>
        </div>}
        <div className="tbl"><table className="mini lightgrid">
          <thead><tr><th style={{ textAlign: 'left' }}>批次</th><th style={{ textAlign: 'left' }}>處理</th><th>株數</th>{chan.map(c => <th key={c.key} title={`匯出欄名 light_${c.key}${c.unit ? '，單位 ' + c.unit : ''}`}>{c.name || '（未命名）'}</th>)}
            <th title="勾了「算進總光量」的各欄相加">總光量</th><th title="總光量 × 每天照光小時數 × 0.0036，單位 mol m⁻² d⁻¹">日累積光量</th></tr></thead>
          <tbody>{o.rows.map((r, ri) => <tr key={r.key}>
            <td style={{ textAlign: 'left' }}>{r.batch}</td><td style={{ textAlign: 'left' }}><b>{r.light}</b></td><td>{r.n_plants}</td>
            {chan.map((c, ci) => <td key={c.key}><input className="txt" style={{ width: c.kind === 'text' ? 96 : 64, textAlign: c.kind === 'text' ? 'left' : 'right' }} inputMode={c.kind === 'number' ? 'decimal' : 'text'}
              value={cells[r.key]?.[c.key] ?? ''} onChange={e => set(r.key, c.key, e.target.value)} onPaste={e => paste(e, ri, ci)} aria-label={`${r.batch} ${r.light} 的 ${c.name}`} /></td>)}
            <td>{total(r) == null ? <span className="muted">—</span> : num(total(r), 1)}</td><td>{dli(r) == null ? <span className="muted">—</span> : num(dli(r), 2)}</td></tr>)}</tbody>
        </table></div>
        <div className="ctrl"><button disabled={!dirty || busy} onClick={save}>{busy ? '儲存中…' : dirty ? '儲存光條件' : '已儲存'}</button>
          {dirty && <button className="ghost" onClick={() => take(o)}>放棄修改</button>}
          <span className="small muted">已填 {o.n_filled} / {o.rows.length} 個處理。空格就是沒有填（算總光量時當 0）。</span></div>
        {o.orphans.length > 0 && <p className="small muted">另外存著 {o.orphans.length} 個目前沒有照片的處理的光條件（{o.orphans.slice(0, 6).join('、')}{o.orphans.length > 6 ? ' …' : ''}）；照片加進來就會出現。</p>}
      </>}
    </div>
  )
}
