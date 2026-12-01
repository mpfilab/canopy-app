import { useEffect, useRef, useState } from 'react'
import { api } from './lib.js'

// "資料夾與處理" (backend/folders.py): one row per folder and date. The treatment of every photo comes from the folder
// name; "每個處理幾株" cuts a folder into treatments in capture order. Nobody types per photo:
//   ✂ between two photos = start a new treatment there     ⇆ between two treatments = join them
const thumb = (eid, f) => `/api/exps/${eid}/frames/${f.id}/thumb.jpg?v=${f.rev}`
const runsOf = fs => {
  const out = []
  for (const f of fs) {
    const last = out[out.length - 1]
    if (last && last.light === (f.light || null)) last.frames.push(f); else out.push({ light: f.light || null, frames: [f] })
  }
  return out
}

export default function FolderPanel({ eid, stamp, setErr, onApplied, openFrame }) {
  const [t, setT] = useState(null)
  const [busy, setBusy] = useState(false)
  const [msg, setMsg] = useState(null)
  const [form, setForm] = useState(null)          // { batch, each, names } as typed
  const [typed, setTyped] = useState({})          // folder -> group being typed
  const [names, setNames] = useState({})          // run key -> treatment name being typed
  const lock = useRef(false)                      // one request at a time (Enter is followed by a blur of the same field)
  useEffect(() => {
    let on = true
    api(`/api/exps/${eid}/frames/folders`).then(r => { if (on) setT(r) }).catch(e => setErr(e.message))
    return () => { on = false }
  }, [eid, stamp, setErr])
  useEffect(() => { if (t && !form) setForm({ batch: t.batch || '', each: t.rule.plants_each || '', names: t.rule.names.join(', ') }) }, [t, form])
  if (!t || !form || !t.rows.length) return null

  const each = +form.each || 0
  const call = async (path, body, done) => {
    if (lock.current) return
    lock.current = true; setBusy(true); setMsg(null)
    try {
      const r = await api(`/api/exps/${eid}/frames/${path}`, { method: 'POST', body: JSON.stringify(body) })
      setT(r.table); setNames({}); setMsg(done ? done(r) : null); onApplied()
    } catch (e) { setErr(e.message) }
    lock.current = false; setBusy(false)
  }
  const nameList = () => form.names.split(/[,，、\s]+/).map(s => s.trim()).filter(Boolean)
  const nCut = t.rows.reduce((s, r) => s + r.frames.filter(f => f.cut && !f.stale).length, 0)
  // the rule applies itself: Enter or leaving a field is enough. Rows a person arranged by hand are left alone
  // unless `force` (the "照規則重排" buttons).
  const nManual = t.rows.filter(r => r.manual).length
  const dirty = each !== t.rule.plants_each || form.batch.trim() !== (t.batch || '') || nameList().join(',') !== t.rule.names.join(',')
  const applyRule = force => {
    if (!force && !dirty) return
    const back = () => setForm({ batch: t.batch || '', each: t.rule.plants_each || '', names: t.rule.names.join(', ') })
    if (force && !window.confirm(`手動調過的 ${nManual} 列會照「每個處理幾株」重新分，移過的分隔和改過的名稱會不見。繼續？`)) return
    if (nCut && each !== t.rule.plants_each && !window.confirm(`已經切出的照片有 ${nCut} 張。處理變了的照片會標成「改過，要重切」（重切會取代之前切出的植株）。繼續？`)) { back(); return }
    const groups = Object.fromEntries(Object.entries(typed).map(([f, v]) => [f, v.trim()]))
    call('folders', { plants_each: each, names: nameList(), batch: form.batch.trim(), groups, keep_manual: !force }, r => {
      setTyped({}); setForm({ batch: r.table.batch || '', each: r.table.rule.plants_each || '', names: r.table.rule.names.join(', ') })
      const kept = r.table.rows.filter(x => x.manual).length
      return `已套用${r.table.rule.plants_each ? `：每 ${r.table.rule.plants_each} 株一個處理` : '：一個資料夾一個處理'}，${r.changed.length} 張照片更新。${kept ? `手動調過的 ${kept} 列沒有動。` : ''}${r.table.n_blank ? `還有 ${r.table.n_blank} 張沒有處理：它們的資料夾名稱看不出處理，請在那一列填上。` : ''}`
    })
  }
  const onKey = e => { if (e.key === 'Enter') e.target.blur() }
  const setGroup = row => {
    const v = (typed[row.folder] ?? '').trim()
    if (v === (row.group ?? '')) return
    call('folders', { groups: { [row.folder]: v }, folders: [row.folder] },
      r => {
        setTyped(x => { const y = { ...x }; delete y[row.folder]; return y })
        const now = [...new Set(r.table.rows.filter(x => x.folder === row.folder).flatMap(x => x.frames.map(f => f.light)).filter(Boolean))]
        return `「${row.folder || '沒有資料夾的照片'}」的處理現在是 ${now.slice(0, 6).join('、')}${now.length > 6 ? ' …' : ''}。`
      })
  }
  // names that follow the rule: a border that moves renames every treatment of the row in order
  const auto = (row, k, n) => t.rule.names[k] ?? (n === 1 && !t.rule.plants_each ? row.group : row.group ? `${row.group}-${k + 1}` : `T${k + 1}`)
  const patterned = (row, runs) => runs.every((r, k) => !r.light || r.light === auto(row, k, runs.length))
  const freeName = row => {
    const used = new Set(row.frames.map(f => f.light).filter(Boolean))
    for (let k = 0; k < 200; k++) { const n = auto(row, k, 2); if (n && !used.has(n)) return n }
    return 'T1'
  }
  const relabel = (row, runs) => runs.map((r, k) => ({ ids: r.frames.map(f => f.id), light: auto(row, k, runs.length) })).filter(x => x.light)
  const splitAt = (row, runs, j, i) => {
    const a = { light: runs[j].light, frames: runs[j].frames.slice(0, i) }, b = { light: null, frames: runs[j].frames.slice(i) }
    const next = [...runs.slice(0, j), a, b, ...runs.slice(j + 1)]
    call('assign', { items: patterned(row, runs) && runs[j].light ? relabel(row, next) : [{ ids: b.frames.map(f => f.id), light: freeName(row) }] })
  }
  const join = (row, runs, j) => {
    const keep = runs[j].light || runs[j + 1].light
    if (!keep) return
    const next = [...runs.slice(0, j), { light: keep, frames: [...runs[j].frames, ...runs[j + 1].frames] }, ...runs.slice(j + 2)]
    call('assign', { items: patterned(row, runs) ? relabel(row, next) : [{ ids: next[j].frames.map(f => f.id), light: keep }] })
  }
  const rename = (row, run, key) => {
    const v = (names[key] ?? '').trim()
    if (!v || v === run.light) { setNames(x => { const y = { ...x }; delete y[key]; return y }); return }
    call('assign', { items: [{ ids: run.frames.map(f => f.id), light: v }] })
  }
  const dates = [...new Set(t.rows.map(r => r.date || ''))]
  const nBad = t.rows.reduce((s, r) => s + r.lights.filter(l => !l.ok).length, 0)

  return (
    <div className="panel foldp">
      <div className="ctrl" style={{ marginTop: 0, gap: 12 }}>
        <b>資料夾與處理</b>
        <label>批次 <input className="txt" style={{ width: 110 }} placeholder="例如 run1" disabled={busy} value={form.batch} onChange={e => setForm({ ...form, batch: e.target.value })} onKeyDown={onKey} onBlur={() => applyRule(false)} /></label>
        <label title="一個資料夾裡有好幾個處理時填：照拍攝順序，每數到這麼多株就換下一個處理（A → A-1、A-2、A-3）。留白 = 一個資料夾就是一個處理。">
          每個處理 <input className="txt num" type="number" min="0" max="200" style={{ width: 64 }} placeholder="—" disabled={busy} value={form.each} onChange={e => setForm({ ...form, each: e.target.value })} onKeyDown={onKey} onBlur={() => applyRule(false)} /> 株</label>
        <button disabled={busy || !dirty} title="填好後按 Enter 或點別的地方也會套用" onClick={() => applyRule(false)}>套用</button>
        {nManual > 0 && <button className="ghost" disabled={busy} onClick={() => applyRule(true)}>全部照規則重排（含手動調過的 {nManual} 列）</button>}
        {t.n_renumber > 0 && <button className="ghost" disabled={busy} title="有照片的株數改過，後面照片的株號沒有接上。按一下重新接續。" onClick={() => call('renumber', {}, r => `株號已重新接續（${r.changed.length} 張）。`)}>株號重新接續（{t.n_renumber} 張沒接上）</button>}
        {busy && <span className="small muted">處理中…照片多時要幾十秒</span>}
      </div>
      <details className="rx" style={{ marginTop: 6 }}>
        <summary>處理名稱想自己取（選填）</summary>
        <div className="ctrl" style={{ marginTop: 6 }}>
          <label>照拍攝順序 <input className="txt" style={{ width: 'min(520px, 80vw)' }} placeholder="A-1, A-2, A-3, B-1 …" disabled={busy} value={form.names} onChange={e => setForm({ ...form, names: e.target.value })} onKeyDown={onKey} onBlur={() => applyRule(false)} /></label>
        </div>
        <p className="small muted" style={{ margin: '4px 0 0' }}>不填：用「資料夾的處理-1、-2 …」（A-1、A-2）。填了：每個資料夾裡的第 1、2、3 … 個處理照這裡的名稱。整天的照片都放在同一個資料夾（或沒有資料夾）時，在這裡照拍攝順序寫出全部處理。</p>
      </details>
      <p className="small" style={{ margin: '8px 0 4px' }}>
        {t.n_blank ? <span className="warnc">{t.n_blank} 張照片還沒有處理</span> : <span className="okmsg">每張照片都有處理 ✓</span>}
        {each > 0 && nBad > 0 && <span className="warnc"> · {nBad} 個處理的株數不是 {each}（黃色框）：看那幾張照片株數有沒有數錯，或移動分隔</span>}
        {msg && <span className="okmsg"> · {msg}</span>}
      </p>
      <p className="small muted" style={{ margin: '0 0 6px' }}>一列是一個資料夾在一天裡的照片，照拍攝順序排。填「每個處理幾株」按 Enter，每一列就自動分成 A-1、A-2、A-3 …；名稱猜錯 → 改那一列左邊的欄位按 Enter，後面的名稱會跟著變。兩張照片中間的 <b style={{ minWidth: 0 }}>✂</b> = 從這裡開始另一個處理；兩個處理中間的 <b style={{ minWidth: 0 }}>⇆</b> = 合併。點照片可以打開來調整。</p>
      {dates.map(d => <div key={d} className="fold-date">
        <div className="fold-dh">{d || '沒有日期'}</div>
        {t.rows.filter(r => (r.date || '') === d).map(row => {
          const runs = runsOf(row.frames)
          const tot = Object.fromEntries(row.lights.map(l => [l.light || '', l]))
          return (
            <div key={row.folder} className="fold-row">
              <div className="fold-name">
                <span className="mono small" title={row.folder}>{row.folder || '（沒有資料夾）'}</span>
                <label className="small">{t.rule.plants_each ? '大組' : '處理'} <input className="txt" style={{ width: 92 }} disabled={busy} placeholder="填名稱"
                  value={typed[row.folder] ?? row.group ?? ''} onChange={e => setTyped({ ...typed, [row.folder]: e.target.value })}
                  onKeyDown={e => e.key === 'Enter' && setGroup(row)} onBlur={() => setGroup(row)} /></label>
                <span className="small muted">{row.group_source === 'guess' ? '從資料夾名稱猜的' : row.group_source === 'typed' ? '你填的' : <span className="warnc">名稱裡看不出處理</span>} · {row.n_frames} 張 {row.n_plants} 株</span>
                {row.manual && <span className="small"><span className="warnc">手動調過</span>：改規則時這一列不會動 <button className="ghost small" disabled={busy} onClick={() => {
                  if (window.confirm('這一列（這個資料夾的每個日期）照「每個處理幾株」重新分，移過的分隔和改過的名稱會不見。繼續？')) call('folders', { folders: [row.folder], keep_manual: false }, () => '已照規則重排這一列。')
                }}>照規則重排</button></span>}
              </div>
              <div className="fold-runs">
                {runs.map((run, j) => {
                  const key = `${row.folder}|${d}|${j}`
                  const l = tot[run.light || '']
                  const bad = !run.light || (l && !l.ok)
                  return <div key={key} className="fold-seg">
                    {j > 0 && <button className="fold-join" disabled={busy || !(runs[j - 1].light || run.light)} title="合併左右這兩個處理" onClick={() => join(row, runs, j - 1)}>⇆</button>}
                    <div className={`fold-run ${bad ? 'bad' : ''}`}>
                      <div className="fold-thumbs">
                        {run.frames.map((f, i) => <span key={f.id} className="fold-cell">
                          {i > 0 && <button className="fold-cut" disabled={busy} title="從這張照片開始另一個處理" onClick={() => splitAt(row, runs, j, i)}>✂</button>}
                          <button className={`fold-thumb ${f.hold ? 'hold' : ''}`} title={`${f.filename}\n株號 ${f.start}–${f.start + Math.max(f.n, 1) - 1}`} onClick={() => openFrame(f.id)}>
                            {f.error ? <span className="warnc small">讀取錯誤</span> : <img loading="lazy" src={thumb(eid, f)} alt={f.filename} />}
                            <small>{(f.time || '').slice(0, 5)} · {f.n} 株{f.cut && !f.stale ? ' ✓' : ''}</small>
                          </button>
                        </span>)}
                      </div>
                      <div className="fold-cap">
                        <input className="txt" disabled={busy} placeholder="未填處理" value={names[key] ?? run.light ?? ''} onChange={e => setNames({ ...names, [key]: e.target.value })}
                          onKeyDown={e => e.key === 'Enter' && e.target.blur()} onBlur={() => rename(row, run, key)} />
                        <span className={bad ? 'warnc' : 'muted'}>{run.frames.reduce((s, f) => s + f.n, 0)} 株{l && l.n_frames > run.frames.length ? `（這個處理共 ${l.n_plants} 株）` : ''}{each > 0 && l && !l.ok && run.light ? ` ≠ ${each}` : ''}</span>
                      </div>
                    </div>
                  </div>
                })}
              </div>
            </div>
          )
        })}
      </div>)}
    </div>
  )
}
