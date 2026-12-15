import { useCallback, useEffect, useState } from 'react'
import TrayMode from './TrayMode.jsx'
import SingleMode from './SingleMode.jsx'
import Guide from './Guide.jsx'
import ScaleMode from './ScaleMode.jsx'
import UpdateBar from './UpdateBar.jsx'
import { useUpdate } from './useUpdate.js'
import { api } from './lib.js'
import { TypeIcon, StressCards } from './PlantType.jsx'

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
        <ExperimentBar exps={exps} eid={eid} setEid={setEid} refreshExps={refreshExps} setErr={setErr} openGuide={openGuide} meta={meta} />
        <SingleMode key={eid} eid={eid} meta={meta} refreshExps={refreshExps} openGuide={openGuide} openScale={() => { pick('scale'); window.scrollTo(0, 0) }} />
      </>}
      {page === 'tray' && <><p className="lead">一張照片很多株，只想快速看每株的數值（不存檔、不分組）。要存檔比較請用「分析」。 <a href="#" onClick={e => { e.preventDefault(); openGuide('tray') }}>使用說明</a></p><TrayMode /></>}
      {page === 'scale' && <ScaleMode openGuide={openGuide} />}
      {page === 'guide' && <Guide meta={meta} anchor={anchor} back={() => pick(from)} />}
    </div>
  )
}

// The one place to choose, create, rename and delete experiments.
function ExperimentBar({ exps, eid, setEid, refreshExps, setErr, openGuide, meta }) {
  const [newName, setNewName] = useState('')
  const [ptype, setPtype] = useState(null)             // the mode of the experiment being created: chosen, never assumed
  const [stress, setStress] = useState(false)          // v0.16: yellow / brown tissue counts as plant
  const [creating, setCreating] = useState(false)
  const [manage, setManage] = useState(false)
  const [rename, setRename] = useState('')
  const cur = exps.find(e => e.id === eid)
  const types = meta?.plant_types?.types ?? []
  const typeOf = e => types.find(t => t.key === (e?.plant_type || meta?.plant_types?.default))
  useEffect(() => { setRename(cur?.name ?? ''); setManage(false); setCreating(false) }, [eid]) // eslint-disable-line react-hooks/exhaustive-deps
  const create = async () => {
    try {
      const e = await api('/api/exps', { method: 'POST', body: JSON.stringify({ name: newName.trim(), stress, ...(ptype ? { plant_type: ptype } : {}) }) })
      setNewName(''); setPtype(null); setStress(false); setCreating(false); await refreshExps(); setEid(e.id)
    } catch (e) { setErr(e.message) }
  }
  const saveName = async () => {
    try { await api(`/api/exps/${eid}`, { method: 'PATCH', body: JSON.stringify({ name: rename.trim() }) }); await refreshExps() } catch (e) { setErr(e.message) }
  }
  const del = async () => {
    if (!window.confirm(`刪除實驗「${cur.name}」？\n裡面有 ${cur.n_images} 張單株影像、${cur.n_frames ?? 0} 張整張照片，以及所有確認、分組的紀錄。\n刪除後 app 裡不會再出現（資料夾會先移到主機的回收區，沒有立刻清掉）。`)) return
    try { await api(`/api/exps/${eid}`, { method: 'DELETE' }); setEid(''); await refreshExps() } catch (e) { setErr(e.message) }
  }
  const ready = newName.trim() && (ptype || !types.length)
  const showStart = !eid || creating
  return (
    <section className="card expbar">
      <div className="ctrl">
        <label><b>實驗</b> <select value={eid} onChange={e => setEid(e.target.value)}>
          <option value="">— 選一個實驗 —</option>
          {exps.map(e => <option key={e.id} value={e.id}>{types.length > 1 ? `【${typeOf(e)?.zh.split('（')[0] ?? ''}${e.stress ? '・逆境' : ''}】` : ''}{e.name}（{e.n_images} 株{e.n_frames ? `，${e.n_frames} 張整張照片` : ''}，{e.created.slice(0, 10)}）</option>)}
        </select></label>
        {cur && typeOf(cur) && <span className="modebadge" title="這個實驗的模式（植物類型）。要改：① 照片來源 → 整張照片 → a"><TypeIcon kind={typeOf(cur).key} size={26} />模式：<b>{typeOf(cur).zh}</b>{cur.stress && <b className="stresstag" title="逆境：連在植株上的黃褐色部分也算植株。要改：① 照片來源 → 整張照片 → a">＋逆境</b>}</span>}
        {cur && <button className="ghost small" onClick={() => setManage(!manage)}>{manage ? '收起' : '改名／刪除'}</button>}
        {eid && <button className={creating ? '' : 'ghost'} onClick={() => setCreating(!creating)}>{creating ? '取消建立' : '＋ 建立新實驗'}</button>}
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
      {showStart && <div className="panel startbox">
        <h3>{eid ? '建立新實驗' : '開始：選上面一個已有的實驗，或在這裡建立新的'}</h3>
        <p className="small muted" style={{ margin: 0 }}>一個「實驗」= 一次要一起比較的照片（例如同一批、同一天拍的 12 種光照）。</p>
        {types.length > 0 && <>
          <p style={{ margin: '10px 0 0' }}><b>1 · 選模式：這個實驗拍的是哪一種植物</b> <span className="small muted">決定電腦怎麼把照片分成一株一株，和每個數值怎麼解讀。之後還可以改。</span></p>
          <div className="modegrid">
            {types.map(t => <button key={t.key} className={`ptcard ${ptype === t.key ? 'on' : ''}`} onClick={() => setPtype(t.key)}>
              <TypeIcon kind={t.key} size={96} />
              <span className="pttext"><b>{ptype === t.key ? '● ' : '○ '}{t.zh}</b><span className="small">{t.short}</span><span className="small muted">適用：{t.works_for}</span></span></button>)}
            <div className="ptcard soon"><span className="pttext"><b>圓葉菸草、瓜類、離體葉片</b><span className="small">還沒有做。等有整株照片、確認分株方法之後再加進來。</span>
              <span className="small muted">現在要拍這些：先選比較像的模式，分株不對的照片可以用手調中心點。</span></span></div>
          </div>
        </>}
        {types.length > 0 && meta?.plant_types?.stress && <>
          <p style={{ margin: '12px 0 0' }}><b>2 · 什麼算植株：一般，還是逆境試驗</b> <span className="small muted">病害、藥害、缺水這類試驗，葉片會變黃變褐：選「逆境」才會把這些部分算進植株。之後還可以改。</span></p>
          <StressCards meta={meta} value={stress} onPick={setStress} size={96} />
        </>}
        <div className="ctrl" style={{ marginBottom: 0 }}>
          <label><b>{types.length ? (meta?.plant_types?.stress ? '3 · ' : '2 · ') : ''}取名字</b> <input className="txt" value={newName} placeholder="例如 lettuce_R1_0626" onChange={e => setNewName(e.target.value)}
            onKeyDown={e => e.key === 'Enter' && ready && create()} style={{ width: 260 }} /></label>
          <button disabled={!ready} onClick={create}>建立新實驗</button>
          {types.length > 0 && !ptype && <span className="small warnc">先選上面的模式</span>}
          {ptype && !newName.trim() && <span className="small muted">再取一個名字</span>}
        </div>
      </div>}
    </section>
  )
}
