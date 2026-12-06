import { useCallback, useEffect, useState } from 'react'
import { api, num } from './lib.js'

// The list of spectral index formulas (backend/indices.py): the rows shipped with the app (PlantCV's definitions) and
// this computer's own changes. Add, edit, delete, restore, try a formula before saving, export the list for everybody.
const BLANK = { key: '', name: '', formula: '', source: '', meaning: '', note: '', tolerance: 10 }

export default function IndexManager({ onClose, onChanged }) {
  const [list, setList] = useState(null)
  const [form, setForm] = useState(null)              // the row being added or edited
  const [isNew, setIsNew] = useState(false)
  const [chk, setChk] = useState(null)
  const [err, setErr] = useState('')
  const [dirty, setDirty] = useState(false)
  const load = useCallback(() => api('/api/indices').then(setList).catch(e => setErr(e.message)), [])
  useEffect(() => { load() }, [load])
  const close = () => { onClose(dirty) }
  useEffect(() => {
    const h = e => { if (e.key === 'Escape') onClose(dirty) }
    window.addEventListener('keydown', h); return () => window.removeEventListener('keydown', h)
  }, [dirty, onClose])
  const done = async () => { setDirty(true); setForm(null); setChk(null); await load(); onChanged?.() }
  const check = async () => {
    setErr('')
    try { setChk(await api('/api/indices/check', { method: 'POST', body: JSON.stringify({ ...form, key: form.key || 'x' }) })) } catch (e) { setChk(null); setErr(e.message) }
  }
  const save = async () => {
    setErr('')
    try { await api(`/api/indices/${encodeURIComponent(form.key.trim().toLowerCase())}`, { method: 'PUT', body: JSON.stringify({ ...form, key: form.key.trim().toLowerCase(), tolerance: +form.tolerance }) }); await done() } catch (e) { setErr(e.message) }
  }
  const del = async r => {
    if (!window.confirm(r.origin === 'custom' ? `刪除自訂公式「${r.name}」？` : `不使用「${r.name}」？（之後可以按「全部還原」拿回來）`)) return
    try { await api(`/api/indices/${r.key}`, { method: 'DELETE' }); await done() } catch (e) { setErr(e.message) }
  }
  const restore = async key => {
    if (!key && !window.confirm('把 app 內建的公式全部還原成原本的定義？（自己新增的公式會保留）')) return
    try { await api(`/api/indices/restore?key=${key || ''}`, { method: 'POST' }); await done() } catch (e) { setErr(e.message) }
  }
  const set = (k, v) => { setForm(f => ({ ...f, [k]: v })); setChk(null) }
  const uses = r => Object.entries(r.uses || {}).filter(([w, b]) => +w !== b).map(([w, b]) => `R${w}→${b}`).join('、')
  return (
    <div className="lbox-back" onClick={close}>
      <div className="lbox idxm" onClick={e => e.stopPropagation()} role="dialog" aria-label="光譜指數公式">
        <div className="vbar">
          <b>光譜指數公式</b>
          <span className="muted small">預設是 PlantCV spectral_index 的定義；可以修改、刪除、新增</span>
          <button className="ghost lbox-x" onClick={close} aria-label="關閉">✕</button>
        </div>
        {err && <p className="warnc small">{err}</p>}
        {!list ? <p className="muted">載入中…</p> : <>
          <div className="ctrl" style={{ marginTop: 0 }}>
            <button onClick={() => { setForm({ ...BLANK }); setIsNew(true); setChk(null); setErr('') }}>＋ 新增公式</button>
            <a className="btn ghost" href="/api/indices/export.json" download>⬇ 匯出公式檔</a>
            <button className="ghost" onClick={() => restore('')}>全部還原成內建{list.hidden ? `（有 ${list.hidden} 條被刪除）` : ''}</button>
          </div>
          <p className="small muted">算式裡的 R800 = 800 nm 的反射率（0–1）。儀器的波段：{list.bands.join('、')} nm。寫的波長沒有剛好的波段時，用最近的波段，但只在相差不超過「容許波長差」時才算（預設 {list.tolerance} nm），否則這個指數不提供。
            這裡的修改只存在這台電腦；要讓所有人都用同一份，按「匯出公式檔」把檔案交給管理 app 的人，放進下一次更新。</p>
          {form && <div className="panel idxform">
            <div className="ctrl" style={{ marginTop: 0 }}>
              <label>代號 <input value={form.key} disabled={!isNew} onChange={e => set('key', e.target.value)} placeholder="例如 ndvi_770" size={14} /></label>
              <label>名稱 <input value={form.name} onChange={e => set('name', e.target.value)} placeholder="顯示在選單上的名字" size={24} /></label>
              <label>容許波長差 <input type="number" min={0} max={50} value={form.tolerance} onChange={e => set('tolerance', e.target.value)} style={{ width: 64 }} /> nm</label>
            </div>
            <label className="idxf">算式 <input value={form.formula} onChange={e => set('formula', e.target.value)} placeholder="(R800 - R680) / (R800 + R680)" spellCheck={false} /></label>
            <p className="small muted">可以用 + − × ÷（或 * /）、次方 ^、括號、數字，以及 {(list.functions || []).join('、')}。每個像素先算，再對整株取平均。</p>
            <label className="idxf">出處 <input value={form.source} onChange={e => set('source', e.target.value)} placeholder="文獻或來源（會寫進 Excel）" /></label>
            <label className="idxf">代表什麼 <input value={form.meaning} onChange={e => set('meaning', e.target.value)} /></label>
            <label className="idxf">注意事項 <input value={form.note} onChange={e => set('note', e.target.value)} /></label>
            {chk && <p className={`small ${chk.missing.length ? 'warnc' : 'okmsg'}`}>{chk.missing.length
              ? `儀器沒有夠近的波段：${chk.missing.map(w => w + ' nm').join('、')}。這個指數存了也不會有數值；可以改波長，或放寬容許波長差。`
              : `可以算。實際用的波段：${Object.entries(chk.uses).map(([w, b]) => (+w === b ? `${b}` : `R${w}→${b}`)).join('、')} nm。用一條典型的葉片光譜試算 = ${chk.example == null ? '算不出來（除以 0？）' : num(chk.example, 4)}`}</p>}
            <div className="ctrl">
              <button className="ghost" onClick={check} disabled={!form.formula.trim()}>試算</button>
              <button onClick={save} disabled={!form.formula.trim() || !form.key.trim()}>儲存</button>
              <button className="ghost" onClick={() => { setForm(null); setChk(null); setErr('') }}>取消</button>
            </div>
          </div>}
          <div className="tbl idxtbl"><table>
            <thead><tr><th style={{ textAlign: 'left' }}>名稱</th><th style={{ textAlign: 'left' }}>代號</th><th style={{ textAlign: 'left' }}>算式</th><th style={{ textAlign: 'left' }}>實際用的波段</th><th style={{ textAlign: 'left' }}>出處</th><th /></tr></thead>
            <tbody>{list.rows.map(r => <tr key={r.key} className={r.available ? '' : 'off'}>
              <td style={{ textAlign: 'left' }}>{r.name}{r.origin === 'edited' && <span className="tagx">改過</span>}{r.origin === 'custom' && <span className="tagx new">自訂</span>}</td>
              <td style={{ textAlign: 'left' }}><code>{r.key}</code></td>
              <td style={{ textAlign: 'left' }} className="mono">{r.formula}</td>
              <td style={{ textAlign: 'left' }} className="small">{r.error ? <span className="warnc">{r.error}</span> : r.available ? (uses(r) || '剛好') : <span className="warnc">沒有 {r.missing.map(w => w + ' nm').join('、')}：不提供</span>}</td>
              <td style={{ textAlign: 'left' }} className="small muted">{r.source}</td>
              <td className="idxact">
                <button className="ghost small" onClick={() => { setForm({ key: r.key, name: r.name, formula: r.formula, source: r.source, meaning: r.meaning, note: r.note, tolerance: r.tolerance }); setIsNew(false); setChk(null); setErr('') }}>修改</button>
                {r.origin === 'edited' && <button className="ghost small" onClick={() => restore(r.key)}>還原</button>}
                <button className="ghost small" onClick={() => del(r)}>刪除</button>
              </td></tr>)}</tbody>
          </table></div>
        </>}
      </div>
    </div>
  )
}
