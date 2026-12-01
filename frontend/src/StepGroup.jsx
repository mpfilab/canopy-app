import { useMemo, useState } from 'react'
import { api } from './lib.js'
import { StepIntro, Tile, PlantStrip, Matrix } from './ui.jsx'
import Lightbox from './Lightbox.jsx'

const short = p => p.split('/').slice(-2).join('/')
// items for PlantStrip / Lightbox from image summaries
const asItems = (imgs, group) => imgs.map(i => ({ id: i.id, rev: i.rev, label: short(i.relpath), title: i.relpath, group,
  sub: i.solidity != null ? `緊密度 ${i.solidity.toFixed(2)}` : null, flagged: i.status === 'check', lowerBound: i.flags?.includes('cut_by_frame') }))

const PRESETS = [
  { label: '日期_條件-株號', ex: '0602_L05-3 → L05', rx: '^[^_]+_([^-]+)-' },
  { label: '條件_株號', ex: 'L05_3 → L05', rx: '^([^_]+)_' },
  { label: '條件-株號', ex: 'L05-3 → L05', rx: '^([^-]+)-' },
]

export default function StepGroup({ exp, images, conditions, meta, reload, onNext, setErr, openImage }) {
  const hasFolders = images.some(i => i.folders?.length)
  const [lb, setLb] = useState(null)                // {items, start} for the large view
  const openLb = (items, start) => setLb({ items, start })
  const [showPlants, setShowPlants] = useState(true)
  const nNamed = images.filter(i => i.meta?.light).length
  const [method, setMethod] = useState(nNamed ? 'naming' : hasFolders ? 'folder' : 'manual')
  const unassigned = images.filter(i => !i.condition && !i.excluded)
  const assigned = images.filter(i => i.condition && !i.excluded).length
  const active = images.filter(i => !i.excluded).length

  const table = useMemo(() => conditions.map(c => {
    const all = images.filter(i => i.condition === c)
    return { c, n: all.filter(i => !i.excluded).length, ex: all.filter(i => i.excluded).length, check: all.filter(i => i.status === 'check').length }
  }), [images, conditions])
  // photos that came with batch / date / treatment (cut from whole photos, instrument folders, the database) are
  // grouped already: this step is then only a look at the table below
  const named = images.filter(i => !i.excluded && i.meta?.light)
  const manyBatches = new Set(named.map(i => i.meta.batch).filter(Boolean)).size > 1
  const cells = named.map(i => ({ row: (manyBatches && i.meta.batch ? i.meta.batch + ' ' : '') + i.meta.light, col: i.meta.date || '沒有日期', n: 1 }))
  const allDone = images.length > 0 && !unassigned.length
  const typical = table.length ? [...table].sort((a, b) => a.n - b.n)[Math.floor(table.length / 2)].n : 0

  return (
    <section className="card">
      {allDone && named.length > 0
        ? <StepIntro title="③ 分組：已經自動分好，看一眼就可以"
          purpose="這些照片的批次、日期、處理、株號在前面就有了，app 已經照它們分好組。看下面的表：每個處理每天的株數應該一樣。沒問題就按「下一步」。" />
        : <StepIntro title="③ 分組：每張照片屬於哪個條件 Group"
          purpose="告訴 app 每張照片是哪個處理（例如 L01–L36）。同一個條件的植株會放在一起，下一步和對照組比較。"
          steps={[
            <>照儀器命名上傳、從整張照片切出、或從資料庫匯入的照片<b>已經自動標記好</b>，這一步只要檢查。</>,
            <>其他照片選一種分組方法：照片放在「每個條件一個資料夾」就用 <b>資料夾名稱</b>；檔名裡有條件代號就用 <b>檔名</b>；都沒有就 <b>手動選照片</b>。</>,
            <>先看 <b>預覽</b>，確認每張分到的條件對了，再按 <b>套用</b>。</>,
            <>看下面「各條件的植株」：每個條件的張數應該差不多（例如每層架 12 株）。點縮圖可以看大圖。</>,
          ]} />}

      <div className="progressline">
        已分組 <b>{assigned}</b> / {active} 張 · <b>{conditions.length}</b> 個條件 ·{' '}
        {unassigned.length ? <span className="warnc">未分組 {unassigned.length} 張</span> : <span className="okmsg">全部分好了 ✓</span>}
        <progress value={assigned} max={active || 1} />
      </div>

      {cells.length > 0 && <><h3 className="mxh">株數：處理 × 日期</h3><Matrix cells={cells} /></>}
      {allDone && <div className="ctrl"><button onClick={onNext} disabled={!conditions.length}>下一步：比較與匯出 →</button></div>}
      <details className="rx" open={!allDone || undefined} style={{ marginTop: 12 }}>
        <summary>{allDone ? '要改分組方式，或手動修正某幾張' : '分組方法'}</summary>
      <div className={`methods ${nNamed ? 'four' : ''}`}>
        {nNamed > 0 && <button className={`mcard ${method === 'naming' ? 'on' : ''}`} onClick={() => setMethod('naming')}>
          <b>★ 儀器命名（自動）</b><span>{nNamed} 張的資料夾有光照代號、日期、株號，已自動標記</span></button>}
        <button className={`mcard ${method === 'folder' ? 'on' : ''}`} onClick={() => setMethod('folder')}>
          <b>A · 用資料夾名稱</b><span>{hasFolders ? '上傳時記下了資料夾，推薦' : '這批照片沒有資料夾資訊（是用「選擇檔案」上傳的）'}</span></button>
        <button className={`mcard ${method === 'filename' ? 'on' : ''}`} onClick={() => setMethod('filename')}>
          <b>B · 用檔名</b><span>檔名裡有條件代號，例如 0602_L05-3</span></button>
        <button className={`mcard ${method === 'manual' ? 'on' : ''}`} onClick={() => setMethod('manual')}>
          <b>C · 手動選照片</b><span>點縮圖選取，再指定條件</span></button>
      </div>

      {method === 'naming' && <NamingMethod exp={exp} images={images} meta={meta} reload={reload} setErr={setErr} openLb={openLb} />}
      {method === 'folder' && <FolderMethod exp={exp} images={images} reload={reload} setErr={setErr} openLb={openLb} />}
      {method === 'filename' && <FilenameMethod exp={exp} images={images} reload={reload} setErr={setErr} openLb={openLb} />}
      {method === 'manual' && <ManualMethod exp={exp} images={images} conditions={conditions} reload={reload} setErr={setErr} />}

      </details>

      <div className="ch2">
        <h3>各條件的植株</h3>
        <label className="chk small"><input type="checkbox" checked={showPlants} onChange={e => setShowPlants(e.target.checked)} /> 顯示圈選的植株</label>
        <span className="muted small">縮圖已裁到植株本身，大小不代表真實大小；點一下看大圖。黃色虛線框 = 還沒確認，橘色底線 = 超出畫面。</span>
      </div>
      {table.length === 0 && !unassigned.length && <p className="muted">還沒有任何條件。</p>}
      {table.map(r => <div key={r.c} className="condblock">
        <div className="ch"><b>{r.c}</b><span>{r.n} 張</span>{r.ex > 0 && <span className="muted">排除 {r.ex}</span>}
          {r.check > 0 && <span className="warnc">待確認 {r.check}</span>}
          {r.n < 3 ? <span className="warnc small">少於 3 株，無法做統計檢定</span> : r.n !== typical ? <span className="muted small">和多數條件（{typical} 張）不同，確認有沒有漏分或分錯</span> : null}</div>
        {showPlants && <PlantStrip eid={exp.id} imgs={asItems(images.filter(i => i.condition === r.c && !i.excluded), r.c)}
          onOpen={k => openLb(asItems(images.filter(i => i.condition === r.c && !i.excluded), r.c), k)} />}
      </div>)}
      {unassigned.length > 0 && <div className="condblock">
        <div className="ch"><b className="warnc">未分組</b><span className="warnc">{unassigned.length} 張</span><span className="muted small">用上面的方法指定條件</span></div>
        {showPlants && <PlantStrip eid={exp.id} imgs={asItems(unassigned, '未分組')} onOpen={k => openLb(asItems(unassigned, '未分組'), k)} />}
      </div>}
      <div className="ctrl"><button onClick={onNext} disabled={!conditions.length}>下一步：比較與匯出 →</button></div>
      {lb && <Lightbox eid={exp.id} items={lb.items} start={lb.start} meta={meta} onClose={() => setLb(null)} onEdit={id => { setLb(null); openImage(id) }} />}
    </section>
  )
}

function Preview({ res, onApply, overwrite, setOverwrite, nAssigned, exp, images, openLb }) {
  if (!res) return null
  const byId = Object.fromEntries(images.map(i => [i.id, i]))
  const groups = {}
  res.rows.forEach(r => { const g = r.new ?? '（找不到條件）'; (groups[g] = groups[g] || []).push(byId[r.id]) })
  const counts = {}
  res.rows.forEach(r => { if (r.new) counts[r.new] = (counts[r.new] || 0) + 1 })
  const miss = res.rows.filter(r => !r.new)
  return (
    <div className="panel">
      <p>預覽：<b>{res.n_matched}</b> / {res.n_total} 張找得到條件，會分成 <b>{Object.keys(counts).length}</b> 個條件：</p>
      <div className="chips">{Object.entries(counts).sort().map(([c, n]) => <span key={c} className="chip static">{c} ×{n}</span>)}</div>
      {Object.entries(groups).sort().map(([g, imgs]) => <div key={g} className="condblock">
        <div className="ch"><b className={g.startsWith('（') ? 'warnc' : ''}>{g}</b><span>{imgs.length} 張</span></div>
        <PlantStrip eid={exp.id} imgs={asItems(imgs.filter(Boolean), g)} onOpen={k => openLb(asItems(imgs.filter(Boolean), g), k)} />
      </div>)}
      <details><summary className="small">看路徑對照表</summary>
      <div className="tbl short"><table><thead><tr><th style={{ textAlign: 'left' }}>照片</th><th style={{ textAlign: 'left' }}>→ 條件</th><th style={{ textAlign: 'left' }}>目前</th></tr></thead>
        <tbody>{res.rows.slice(0, 8).map(r => <tr key={r.id}><td style={{ textAlign: 'left' }}>{r.relpath}</td>
          <td style={{ textAlign: 'left' }}><b>{r.new ?? <span className="warnc">找不到</span>}</b></td><td style={{ textAlign: 'left' }} className="muted">{r.old ?? '—'}</td></tr>)}</tbody></table></div>
      </details>
      {res.rows.length > 8 && <p className="small muted">對照表只列前 8 張；上面的縮圖是全部。</p>}
      {miss.length > 0 && <p className="small warnc">{miss.length} 張找不到條件（例：{miss.slice(0, 3).map(r => r.relpath).join('、')}），套用後仍是未分組。</p>}
      {res.applied ? <p className="okmsg">已套用 ✓</p> : <div className="ctrl">
        {nAssigned > 0 && <label className="chk"><input type="checkbox" checked={overwrite} onChange={e => setOverwrite(e.target.checked)} /> 也覆蓋已經分好的 {nAssigned} 張（不勾 = 只填還沒分組的）</label>}
        <button disabled={!res.n_matched} onClick={onApply}>套用</button></div>}
    </div>
  )
}

function usePattern(exp, reload, setErr, endpoint = 'pattern') {
  const [res, setRes] = useState(null)
  const [overwrite, setOverwrite] = useState(false)
  const run = async (body, apply) => {
    try {
      const r = await api(`/api/exps/${exp.id}/${endpoint}`, { method: 'POST', body: JSON.stringify({ ...body, apply, only_unassigned: !overwrite }) })
      setRes(r); if (apply) reload()
    } catch (e) { setErr(e.message) }
  }
  return { res, setRes, run, overwrite, setOverwrite }
}

const mmdd = d => d.replace(/-/g, '').slice(-4)

function NamingMethod({ exp, images, meta, reload, setErr, openLb }) {
  const p = usePattern(exp, reload, setErr, 'autolabel')
  const [scheme, setScheme] = useState(exp.label_scheme || 'auto')
  const named = images.filter(i => i.meta?.light)
  const uniq = k => [...new Set(named.map(i => i.meta[k]).filter(Boolean))].sort()
  const batches = uniq('batch'), dates = uniq('date'), lights = uniq('light')
  const ex = named[0]
  const nHand = images.filter(i => i.condition && i.condition_source !== 'auto').length
  return (
    <div className="panel">
      <p>這些照片的資料夾照儀器的命名，app 已經讀出每張的 <b>光照、日期、株號</b>{batches.length ? '、批次' : ''}，並自動標記成條件。</p>
      {ex && <p className="pathex">{ex.relpath} <span className="sep">→</span> 光照 <span className="hl">{ex.meta.light}</span>
        {ex.meta.date && <> · 日期 <span className="hl">{mmdd(ex.meta.date)}</span></>}{ex.meta.plant != null && <> · 株號 <span className="hl">{ex.meta.plant}</span></>}</p>}
      <p className="small">找到：<b>{lights.length}</b> 種光照（{lights.slice(0, 12).join('、')}{lights.length > 12 ? ' …' : ''}）·{' '}
        <b>{dates.length}</b> 個日期{dates.length ? `（${dates.slice(0, 8).map(mmdd).join('、')}${dates.length > 8 ? ' …' : ''}）` : ''}
        {batches.length > 0 && <> · <b>{batches.length}</b> 個批次（{batches.join('、')}）</>}
        {images.length - named.length > 0 && <span className="warnc"> · {images.length - named.length} 張沒有光照代號，請用其他方法</span>}</p>
      <p><b>條件名稱要用什麼組成？</b>（決定哪些植株放在同一組比較）</p>
      <div className="levels">{Object.entries(meta?.label_schemes ?? { auto: '自動' }).map(([k, t]) => <label key={k} className={`lvl ${scheme === k ? 'on' : ''}`}>
        <input type="radio" checked={scheme === k} onChange={() => { setScheme(k); p.setRes(null) }} /> {t}</label>)}</div>
      <p className="small muted">例：同一天比較 12 種光照 → 光照；每種光照每天都要分開比 → 日期＋光照；第 1 批和第 2 批比 → 批次＋光照。</p>
      <button className="ghost" onClick={() => p.run({ scheme }, false)}>預覽</button>
      <Preview res={p.res} onApply={() => p.run({ scheme }, true)} overwrite={p.overwrite} setOverwrite={p.setOverwrite} nAssigned={nHand}
        exp={exp} images={images} openLb={openLb} />
    </div>
  )
}

function FolderMethod({ exp, images, reload, setErr, openLb }) {
  const p = usePattern(exp, reload, setErr)
  const depth = Math.max(0, ...images.map(i => i.folders?.length || 0))
  const levels = Array.from({ length: depth }, (_, k) => {
    const vals = [...new Set(images.map(i => i.folders?.[k]).filter(Boolean))]
    return { k, vals }
  })
  // guess: the shallowest folder level with ≥ 2 different names (run/condition/plant → the condition level)
  const [level, setLevel] = useState(() => (levels.find(l => l.vals.length >= 2) ?? levels[0])?.k ?? 0)
  const example = images.find(i => i.folders?.length)
  if (!depth) return <div className="panel"><p>這批照片上傳時沒有記到資料夾（用「選擇檔案」上傳的）。請改用 B 或 C；下次用「選擇資料夾」上傳就能用這個方法。</p></div>
  const nAssigned = images.filter(i => i.condition).length
  return (
    <div className="panel">
      <p>上傳時記下了每張照片所在的資料夾。選 <b>哪一層資料夾代表條件</b>：</p>
      {example && <p className="pathex">{example.folders.map((f, k) => <span key={k}><span className={k === level ? 'hl' : ''}>{f}</span><span className="sep"> / </span></span>)}<span className="muted">{example.filename}</span></p>}
      <div className="levels">{levels.map(l => <label key={l.k} className={`lvl ${level === l.k ? 'on' : ''}`}>
        <input type="radio" checked={level === l.k} onChange={() => { setLevel(l.k); p.setRes(null) }} />
        第 {l.k + 1} 層：<b>{l.vals.slice(0, 5).join('、')}{l.vals.length > 5 ? ' …' : ''}</b> <span className="muted">（{l.vals.length} 種名稱）</span></label>)}</div>
      <p className="small muted">提示：條件那一層通常有 12–36 種名稱；每株一個資料夾的那一層名稱會和照片一樣多。</p>
      <button className="ghost" onClick={() => p.run({ field: 'folder', level }, false)}>預覽</button>
      <Preview res={p.res} onApply={() => p.run({ field: 'folder', level }, true)} overwrite={p.overwrite} setOverwrite={p.setOverwrite} nAssigned={nAssigned}
        exp={exp} images={images} openLb={openLb} />
    </div>
  )
}

function FilenameMethod({ exp, images, reload, setErr, openLb }) {
  const p = usePattern(exp, reload, setErr)
  const [pi, setPi] = useState(0)
  const [custom, setCustom] = useState('^([A-Za-z]+\\d+)')
  const rx = pi < PRESETS.length ? PRESETS[pi].rx : custom
  const nAssigned = images.filter(i => i.condition).length
  return (
    <div className="panel">
      <p>你的檔名長什麼樣子？（例：{images.slice(0, 3).map(i => i.filename).join('、')}）</p>
      <div className="levels">
        {PRESETS.map((s, k) => <label key={k} className={`lvl ${pi === k ? 'on' : ''}`}><input type="radio" checked={pi === k} onChange={() => { setPi(k); p.setRes(null) }} />
          {s.label} <span className="muted">（{s.ex}）</span></label>)}
        <label className={`lvl ${pi === PRESETS.length ? 'on' : ''}`}><input type="radio" checked={pi === PRESETS.length} onChange={() => { setPi(PRESETS.length); p.setRes(null) }} />
          自訂規則（進階）：<input className="txt mono" value={custom} onChange={e => { setCustom(e.target.value); p.setRes(null) }} style={{ width: 200 }} />
          <span className="muted small"> 正規表示式，第一個括號裡的就是條件</span></label>
      </div>
      <button className="ghost" onClick={() => p.run({ field: 'filename', regex: rx, group: 1 }, false)}>預覽</button>
      <Preview res={p.res} onApply={() => p.run({ field: 'filename', regex: rx, group: 1 }, true)} overwrite={p.overwrite} setOverwrite={p.setOverwrite} nAssigned={nAssigned}
        exp={exp} images={images} openLb={openLb} />
    </div>
  )
}

function ManualMethod({ exp, images, conditions, reload, setErr }) {
  const [show, setShow] = useState('unassigned')
  const [sel, setSel] = useState(new Set())
  const [last, setLast] = useState(null)
  const [cond, setCond] = useState('')
  const [msg, setMsg] = useState(null)
  const shown = images.filter(i => !i.excluded && (show === 'all' || (show === 'unassigned' ? !i.condition : i.condition === show)))
  const click = (e, id, k) => {
    const s = new Set(sel)
    if (e.shiftKey && last !== null) shown.slice(Math.min(last, k), Math.max(last, k) + 1).forEach(i => s.add(i.id))
    else if (s.has(id)) s.delete(id); else s.add(id)
    setSel(s); setLast(k); setMsg(null)
  }
  const assign = async c => {
    try {
      await api(`/api/exps/${exp.id}/batch`, { method: 'POST', body: JSON.stringify({ ids: [...sel], action: 'assign', condition: c }) })
      setMsg(c ? `已把 ${sel.size} 張指定為 ${c}` : `已把 ${sel.size} 張改回未分組`); setSel(new Set()); setLast(null); reload()
    } catch (e) { setErr(e.message) }
  }
  return (
    <div className="panel">
      <ol className="howto">
        <li>點縮圖選取（出現 ✓；再點一次取消）。按住 <b>Shift</b> 再點另一張，可以一次選一整段。</li>
        <li>在下方輸入條件名稱（例如 L05；已有的條件可以從清單選）。</li>
        <li>按 <b>指定給這 N 張</b>。指定錯了：選回那些照片，指定成正確的條件即可。</li>
      </ol>
      <div className="ctrl">
        <label>顯示 <select value={show} onChange={e => { setShow(e.target.value); setSel(new Set()); setLast(null) }}>
          <option value="unassigned">未分組的照片</option><option value="all">全部照片</option>
          {conditions.map(c => <option key={c} value={c}>條件 {c}</option>)}</select></label>
        <button className="ghost" onClick={() => setSel(new Set(shown.map(i => i.id)))}>全選顯示的 {shown.length} 張</button>
        <button className="ghost" disabled={!sel.size} onClick={() => setSel(new Set())}>取消選取</button>
      </div>
      <div className="tiles">{shown.map((img, k) => <Tile key={img.id} eid={exp.id} img={img} selected={sel.has(img.id)} showCheck onClick={e => click(e, img.id, k)} />)}</div>
      {!shown.length && <p className="muted">沒有照片。</p>}
      <div className="sticky">
        <span>已選 <b>{sel.size}</b> 張 → 條件</span>
        <input className="txt" list="condlist" value={cond} placeholder="L05" onChange={e => setCond(e.target.value)} style={{ width: 120 }} />
        <datalist id="condlist">{conditions.map(c => <option key={c} value={c} />)}</datalist>
        <button disabled={!sel.size || !cond.trim()} onClick={() => assign(cond.trim())}>指定給這 {sel.size} 張</button>
        <button className="ghost" disabled={!sel.size} onClick={() => assign('')}>改回未分組</button>
        {msg && <span className="okmsg">{msg}</span>}
      </div>
    </div>
  )
}
