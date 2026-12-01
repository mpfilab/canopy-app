import { useCallback, useEffect, useState } from 'react'
import TrayMode from './TrayMode.jsx'
import SingleMode from './SingleMode.jsx'
import Guide from './Guide.jsx'
import ScaleMode from './ScaleMode.jsx'
import UpdateBar from './UpdateBar.jsx'
import { useUpdate } from './useUpdate.js'
import { api } from './lib.js'

const ls = { get: k => { try { return localStorage.getItem(k) } catch { return null } }, set: (k, v) => { try { localStorage.setItem(k, v) } catch { /* private window */ } } }
// pages before v0.9 ('single', 'frames', 'library') are all inside the analysis flow now
const startPage = () => { const m = ls.get('canopy.mode'); return ['tray', 'scale'].includes(m) ? m : 'analysis' }

export default function App() {
  const [page, setPage] = useState(startPage)
  const [meta, setMeta] = useState(null)
  const [anchor, setAnchor] = useState(null)
  const [from, setFrom] = useState('analysis')
  const [exps, setExps] = useState([])
  const [eid, setEid] = useState(() => ls.get('canopy.eid') || '')
  const [err, setErr] = useState(null)
  const update = useUpdate()
  useEffect(() => { fetch('/api/meta').then(r => r.json()).then(setMeta).catch(() => {}) }, [])
  const refreshExps = useCallback(() => api('/api/exps').then(l => { setExps(l); return l }).catch(e => { setErr(e.message); return [] }), [])
  useEffect(() => { refreshExps().then(l => setEid(id => (id && !l.some(e => e.id === id) ? '' : id))) }, [refreshExps])
  useEffect(() => { ls.set('canopy.eid', eid) }, [eid])
  const pick = p => { setPage(p); setAnchor(null); if (p !== 'guide') ls.set('canopy.mode', p) }
  const openGuide = a => { setFrom(page === 'guide' ? from : page); setAnchor(a); setPage('guide'); window.scrollTo(0, 0) }
  const tab = (p, label) => <button role="tab" aria-selected={page === p} className={page === p ? 'on' : ''} onClick={() => (p === 'guide' ? openGuide('quick') : pick(p))}>{label}</button>
  return (
    <div className="wrap">
      <header>
        <h1>🌱 冠層徒長分析 <span style={{ color: 'var(--muted)', fontWeight: 400 }}>Canopy Elongation</span> <span className="ver">v{meta?.version ?? ''}</span></h1>
        {update.upd?.local && <button className="chip" onClick={update.check} disabled={update.checking} title="向 GitHub 查詢有沒有新版">{update.checking ? '查詢中…' : '檢查更新'}</button>}
        <div className="modes" role="tablist">
          {tab('analysis', '分析 Analysis')}
          <span className="navsep">工具</span>
          {tab('scale', '比例尺 Scale')}
          {tab('tray', '整盤快速看 Tray')}
          <span className="navsep" />
          {tab('guide', '說明 Guide')}
        </div>
      </header>
      <UpdateBar upd={update.upd} note={update.note} setNote={update.setNote} />
      {err && <div className="msg errbar" onClick={() => setErr(null)}>⚠️ {err}（點一下關閉）</div>}
      {page === 'analysis' && <>
        <ExperimentBar exps={exps} eid={eid} setEid={setEid} refreshExps={refreshExps} setErr={setErr} openGuide={openGuide} />
        <SingleMode key={eid} eid={eid} meta={meta} refreshExps={refreshExps} openGuide={openGuide} openScale={() => { pick('scale'); window.scrollTo(0, 0) }} />
      </>}
      {page === 'tray' && <><p className="lead">一張照片很多株，只想快速看每株的數值（不存檔、不分組）。要存檔比較請用「分析」。 <a href="#" onClick={e => { e.preventDefault(); openGuide('tray') }}>使用說明</a></p><TrayMode /></>}
      {page === 'scale' && <ScaleMode openGuide={openGuide} />}
      {page === 'guide' && <Guide meta={meta} anchor={anchor} back={() => pick(from)} />}
    </div>
  )
}

// The one place to choose, create, rename and delete experiments.
function ExperimentBar({ exps, eid, setEid, refreshExps, setErr, openGuide }) {
  const [newName, setNewName] = useState('')
  const [manage, setManage] = useState(false)
  const [rename, setRename] = useState('')
  const cur = exps.find(e => e.id === eid)
  useEffect(() => { setRename(cur?.name ?? ''); setManage(false) }, [eid]) // eslint-disable-line react-hooks/exhaustive-deps
  const create = async () => {
    try { const e = await api('/api/exps', { method: 'POST', body: JSON.stringify({ name: newName.trim() }) }); setNewName(''); await refreshExps(); setEid(e.id) }
    catch (e) { setErr(e.message) }
  }
  const saveName = async () => {
    try { await api(`/api/exps/${eid}`, { method: 'PATCH', body: JSON.stringify({ name: rename.trim() }) }); await refreshExps() } catch (e) { setErr(e.message) }
  }
  const del = async () => {
    if (!window.confirm(`刪除實驗「${cur.name}」？\n裡面有 ${cur.n_images} 張單株影像、${cur.n_frames ?? 0} 張整張照片，以及所有確認、分組的紀錄。\n刪除後 app 裡不會再出現（資料夾會先移到主機的回收區，沒有立刻清掉）。`)) return
    try { await api(`/api/exps/${eid}`, { method: 'DELETE' }); setEid(''); await refreshExps() } catch (e) { setErr(e.message) }
  }
  return (
    <section className="card expbar">
      <div className="ctrl">
        <label><b>實驗</b> <select value={eid} onChange={e => setEid(e.target.value)}>
          <option value="">— 選一個實驗 —</option>
          {exps.map(e => <option key={e.id} value={e.id}>{e.name}（{e.n_images} 株{e.n_frames ? `，${e.n_frames} 張整張照片` : ''}，{e.created.slice(0, 10)}）</option>)}
        </select></label>
        {cur && <button className="ghost small" onClick={() => setManage(!manage)}>{manage ? '收起' : '改名／刪除'}</button>}
        <span className="muted">或</span>
        <input className="txt" value={newName} placeholder="新實驗名稱，例如 lettuce_R1_0626" onChange={e => setNewName(e.target.value)}
          onKeyDown={e => e.key === 'Enter' && newName.trim() && create()} style={{ width: 250 }} />
        <button className={eid ? 'ghost' : ''} disabled={!newName.trim()} onClick={create}>建立新實驗</button>
        <a href="#" className="small" onClick={e => { e.preventDefault(); openGuide('quick') }}>第一次用？看使用說明 →</a>
      </div>
      {cur && manage && <div className="panel">
        <div className="ctrl" style={{ marginTop: 0 }}>
          <label>名稱 <input className="txt" style={{ width: 300 }} value={rename} onChange={e => setRename(e.target.value)} onKeyDown={e => e.key === 'Enter' && rename.trim() && rename.trim() !== cur.name && saveName()} /></label>
          <button disabled={!rename.trim() || rename.trim() === cur.name} onClick={saveName}>改名</button>
          <span className="muted small">建立於 {cur.created.replace('T', ' ')} · {cur.n_images} 張單株影像 · {cur.n_frames ?? 0} 張整張照片</span>
          <button className="ghost danger" style={{ marginLeft: 'auto' }} onClick={del}>刪除這個實驗</button>
        </div>
        <p className="small muted">只想拿掉其中幾張照片：到 ② 檢查圈選打開那張，按「刪除這張」。整張照片在 ① 照片來源 → 整張照片 → 設定裡刪。</p>
      </div>}
      {!eid && <p className="purpose">一個「實驗」= 一次要一起比較的照片（例如同一批、同一天拍的 12 種光照）。先選一個或建立新的，再照著 ①–④ 做。</p>}
    </section>
  )
}
