import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { api, filesFromDrop, isImage, imgUrl, num } from './lib.js'
import { StepIntro, Matrix } from './ui.jsx'
import FolderPanel from './FolderPanel.jsx'

// Frame source of an experiment (step ① of the analysis): raw photos with several plants ->
// a upload -> b check the split frame by frame -> c cut out / download. The experiment is chosen in the app's top bar.
const frameUrl = (eid, fid, kind, rev) => `/api/exps/${eid}/frames/${fid}/${kind}?v=${rev ?? 0}`
const SIDE = { left: '左', right: '右', top: '上', bottom: '下' }
const pno = n => String(n).padStart(2, '0')
const needsWork = f => !f.error && f.plants.length > 0 && (!f.cut || f.cut.stale)
const ready = f => needsWork(f) && !f.hold                 // what 'cut all the rest' takes: not cut yet and not marked as a problem

export default function FrameMode({ meta, openGuide, eid, onChanged, onDone }) {
  const [exp, setExp] = useState(null)
  const [frames, setFrames] = useState([])
  const [fid, setFid] = useState(null)
  const [step, setStep] = useState(1)
  const [err, setErr] = useState(null)
  const [progress, setProgress] = useState(null)      // {done, total, what}
  const [note, setNote] = useState(null)
  const [over, setOver] = useState(false)
  const [view, setView] = useState('grid')            // step b: 'grid' = overview of all photos | 'one' = one photo with the tools
  const [show, setShow] = useState('all')             // overview filter: all | todo | hold | done
  const [lay, setLay] = useState(0)                   // bumped when the arrangement was applied: the open editor reloads
  const [picked, setPicked] = useState(() => new Set())   // overview: photos ticked for 'set batch / date / light once'
  const lastPick = useRef(null)
  const fileRef = useRef(), dirRef = useRef()

  const refreshExps = useCallback(() => onChanged?.(), [onChanged])       // cut-outs were added / removed: the experiment's image list changed
  const refreshFrames = useCallback(async id => {
    if (!id) { setFrames([]); setExp(null); return [] }
    try {
      const [fs, d] = await Promise.all([api(`/api/exps/${id}/frames`), api(`/api/exps/${id}`)])
      setFrames(fs); setExp(d.exp); return fs
    } catch (e) { setErr(e.message); setFrames([]); setExp(null); return [] }
  }, [])
  useEffect(() => {                                    // opening an experiment: go to the first step that still needs work
    setFid(null); setNote(null); setPicked(new Set()); lastPick.current = null
    refreshFrames(eid).then(fs => {
      setFid((fs.find(needsWork) ?? fs[0])?.id ?? null)
      setStep(!fs.length ? 1 : fs.some(needsWork) ? 2 : 3)
    })
  }, [eid, refreshFrames])

  const upload = async list => {
    let imgs = list.filter(x => isImage(x.path))
    // an instrument folder may hold band images next to the colour photo: keep the colour ones when there are any
    const colour = imgs.filter(x => /colou?r/i.test(x.path.split('/').pop()))
    if (colour.length && colour.length < imgs.length) imgs = colour
    if (!imgs.length) { setErr('沒有找到圖片檔'); return }
    imgs.sort((a, b) => a.path.localeCompare(b.path))
    let added = 0, dup = 0
    const bad = []
    for (let i = 0; i < imgs.length; i++) {
      setProgress({ done: i, total: imgs.length, what: '上傳並自動找植株' })
      const fd = new FormData()
      fd.append('files', imgs[i].file, imgs[i].file.name); fd.append('paths', imgs[i].path)
      try {
        const [r] = await api(`/api/exps/${eid}/frames`, { method: 'POST', body: fd })
        if (r.skipped) bad.push(`${imgs[i].path}：${r.skipped}`)
        else r.duplicate ? dup++ : added++
      } catch (e) { setErr(e.message); break }
      if (i % 5 === 4) refreshFrames(eid)
    }
    setProgress({ done: imgs.length, total: imgs.length, what: '照資料夾名稱分處理' })
    try { await api(`/api/exps/${eid}/frames/folders`, { method: 'POST', body: JSON.stringify({ only_blank: true }) }) } catch (e) { setErr(e.message) }
    setProgress(null)
    const fs = await refreshFrames(eid)
    setNote({ added, dup, bad, auto: fs.filter(f => f.meta.source?.startsWith('database')).length, named: fs.filter(f => f.meta.light).length, total: fs.length })
    setFid(f => f ?? (fs.find(needsWork) ?? fs[0])?.id ?? null)
  }
  const fromInput = e => { upload([...e.target.files].map(f => ({ file: f, path: f.webkitRelativePath || f.name }))); e.target.value = '' }
  const onDrop = async e => { e.preventDefault(); setOver(false); if (eid && !progress) upload(await filesFromDrop(e.dataTransfer)) }

  const todo = frames.filter(needsWork)
  const rest = frames.filter(ready)
  const held = frames.filter(f => f.hold)
  const cutAll = async () => {
    const blank = rest.filter(f => !f.meta.light).length
    if (!window.confirm(`切出其餘 ${rest.length} 張照片並加入實驗？${held.length ? `\n標了 🚩 的 ${held.length} 張不會切，留著之後調整。` : ''}${blank ? `\n其中 ${blank} 張還沒填處理：切出的植株不會自動分組。可以先按取消，在「資料夾與處理」填好。` : ''}\n沒有看過的照片如果分錯，會直接進到實驗裡。`)) return
    for (let i = 0; i < rest.length; i++) {
      setProgress({ done: i, total: rest.length, what: '切出植株' })
      try { await api(`/api/exps/${eid}/frames/${rest[i].id}/cut`, { method: 'POST' }) }
      catch (e) { setErr(`${rest[i].filename}：${e.message}`); break }
    }
    setProgress(null)
    const fs = await refreshFrames(eid); refreshExps()
    const left = fs.filter(needsWork)
    if (left.length) { setShow('hold'); setFid(left[0].id) } else setStep(3)
  }
  const setHold = async (f, hold) => {
    try { await api(`/api/exps/${eid}/frames/${f.id}`, { method: 'PATCH', body: JSON.stringify({ hold }) }); refreshFrames(eid) } catch (e) { setErr(e.message) }
  }
  const shown = frames.filter(f => show === 'all' || (show === 'hold' ? f.hold : show === 'done' ? f.cut && !f.cut.stale : needsWork(f) && !f.hold))
  const togglePick = (f, e) => {                       // Shift + click ticks every photo from the last one clicked to this one
    const ids = shown.map(x => x.id), a = ids.indexOf(lastPick.current), b = ids.indexOf(f.id)
    setPicked(p => {
      const n = new Set(p)
      if (e.shiftKey && a >= 0 && b >= 0) for (const id of ids.slice(Math.min(a, b), Math.max(a, b) + 1)) n.add(id)
      else n.has(f.id) ? n.delete(f.id) : n.add(f.id)
      return n
    })
    lastPick.current = f.id
  }
  const goNext = () => {                               // the next frame that still needs cutting, after the current one
    const k = frames.findIndex(f => f.id === fid)
    const rest = [...frames.slice(k + 1), ...frames.slice(0, k)].filter(f => f.id !== fid)
    const nx = rest.find(f => needsWork(f))
    if (nx) setFid(nx.id); else setStep(3)
  }

  const groups = useMemo(() => {
    const g = {}
    for (const f of frames) { const k = f.relpath.includes('/') ? f.relpath.split('/').slice(0, -1).join('/') : ''; (g[k] = g[k] || []).push(f) }
    return Object.entries(g).sort((a, b) => a[0].localeCompare(b[0]))
  }, [frames])
  const stamp = useMemo(() => frames.map(f => `${f.id}:${f.rev}:${f.cut ? 1 : 0}`).join(','), [frames])   // the folder table reloads when a photo changed
  const nCut = frames.reduce((s, f) => s + (f.cut?.n || 0), 0)
  const nDone = frames.filter(f => f.cut && !f.cut.stale).length
  const noLight = frames.filter(f => !f.meta.light).length
  const cells = useMemo(() => frames.filter(f => f.meta.light).map(f => ({ row: f.meta.light, col: f.meta.date || '沒有日期', n: f.cut && !f.cut.stale ? f.cut.n : 0, todo: !(f.cut && !f.cut.stale) })), [frames])
  const STEPS = [
    { n: 1, t: '上傳整張照片', s: frames.length ? `${frames.length} 張` : '還沒有照片', done: frames.length > 0 },
    { n: 2, t: '逐張檢查分株', s: !frames.length ? '—' : todo.length ? `${todo.length} 張還沒切` : '都切出了', done: frames.length > 0 && !todo.length, warn: todo.length > 0 },
    { n: 3, t: '切出與下載', s: nCut ? `已切出 ${nCut} 株` : '—', done: false },
  ]

  return (
    <div className="single">
      {err && <div className="msg errbar" onClick={() => setErr(null)}>⚠️ {err}（點一下關閉）</div>}
      {eid && <nav className="stepper sub" style={{ gridTemplateColumns: 'repeat(3, minmax(0,1fr))' }}>
        {STEPS.map(s => <button key={s.n} className={`stp ${step === s.n ? 'on' : ''} ${s.done ? 'done' : ''} ${s.warn ? 'warn' : ''}`} onClick={() => setStep(s.n)}>
          <span className="no">{s.done && step !== s.n ? '✓' : 'abc'[s.n - 1]}</span><span className="tt">{s.t}<small>{s.s}</small></span></button>)}
      </nav>}

      <p className="small muted" style={{ margin: '0 0 2px' }}>整張切株分三小步（a → b → c）。電腦怎麼分株、每個數字怎麼算：<a href="#" onClick={e => { e.preventDefault(); openGuide('frames') }}>說明 → 整張切株</a></p>
      {eid && step === 1 && <section className="card">
        <StepIntro title="a · 上傳整張照片"
          purpose="把儀器拍的原始整張照片（一張 2–6 株）放進來。上傳時電腦會同時找出每一株、放好中心點。"
          steps={[
            <>按 <b>選擇資料夾</b>（或把資料夾拖進下面的框），可以一次放好幾個資料夾。</>,
            <><b>一個處理一個資料夾</b>最省事：資料夾名稱就是處理（<code>A-1</code>、<code>紅光</code>、<code>0610_lettuce_5A</code> 都可以），日期從檔名的拍攝時間讀（<code>2026-06-26_12-41-00__Color.png</code>）。</>,
            <>一個資料夾裡有好幾個處理也可以：下一步填「每個處理幾株」，app 照拍攝順序分開。</>,
          ]} />
        <div className={`drop ${over ? 'over' : ''}`} onDragOver={e => { e.preventDefault(); setOver(true) }} onDragLeave={() => setOver(false)} onDrop={onDrop}>
          {progress ? <>{progress.what} {progress.done} / {progress.total} …<progress value={progress.done} max={progress.total} /></>
            : <>把整張照片或資料夾拖到這裡 · Drop raw frames or a folder here</>}
        </div>
        <div className="ctrl">
          <button onClick={() => dirRef.current.click()} disabled={!!progress}>選擇資料夾 Choose folder</button>
          <button className="ghost" onClick={() => fileRef.current.click()} disabled={!!progress}>選擇檔案 Choose files</button>
          <span className="muted small">這個實驗目前有 {frames.length} 張整張照片</span>
          <input ref={dirRef} type="file" webkitdirectory="" multiple hidden onChange={fromInput} />
          <input ref={fileRef} type="file" accept="image/*" multiple hidden onChange={fromInput} />
        </div>
        {note && <div className="panel ok">
          <p>上傳完成：新增 <b>{note.added}</b> 張{note.dup ? `，${note.dup} 張之前已上傳過（略過）` : ''}{note.bad.length ? `，${note.bad.length} 張讀不了` : ''}。</p>
          <p className="small">{note.named === note.total ? `每一張都有處理了（${note.auto ? `${note.auto} 張從資料庫對出來，其餘` : ''}照資料夾名稱）。下一步看一眼對不對。` : `${note.named} / ${note.total} 張有處理；其餘 ${note.total - note.named} 張的資料夾名稱看不出處理，下一步在「資料夾與處理」填。`}</p>
          {note.bad.length > 0 && <p className="small warnc">{note.bad.slice(0, 5).join('；')}</p>}
        </div>}
        {frames.length > 0 && !progress && <div className="ctrl"><button onClick={() => setStep(2)}>接著：b 逐張檢查分株 →</button></div>}
      </section>}

      {eid && step === 2 && <section className="card">
        <StepIntro title="b · 逐張檢查分株"
          purpose="每張照片裡一株一個顏色、一個株號。先在「總覽」快速看過：有問題的按 🚩 先不切，其餘一鍵切出；再回來一張一張調整 🚩 的。"
          steps={[
            <><b>先看「資料夾與處理」</b>：每個資料夾的處理是從名稱猜的，錯了改那一列。一個資料夾裡有好幾個處理 → 填「每個處理幾株」按 Enter，自動分成 A-1、A-2、A-3。黃色框 = 株數對不上，看那幾張。</>,
            <><b>排列不對</b>（株數、編號順序）：在下面「植物排列與編號」選好，按「套用」，還沒切的照片會一起改。</>,
            <><b>快速看過</b>：有問題的按 <b>🚩 先不切</b>，然後按 <b>一鍵切出其餘</b>。</>,
            <><b>調整 🚩 的</b>：點照片打開。葉片歸錯株 → 「中心點」；兩株疊在一起 → 「手動圈選」；株號不對 → 「點選順序編號」。</>,
          ]} />
        {frames.length > 0 && view === 'grid' && <FolderPanel eid={eid} stamp={stamp} setErr={setErr} onApplied={() => { refreshFrames(eid); setLay(k => k + 1) }} openFrame={id => { setFid(id); setView('one') }} />}
        {frames.length > 0 && <LayoutBar eid={eid} meta={meta} nTarget={todo.length} setErr={setErr} onApplied={() => { refreshFrames(eid); setLay(k => k + 1) }} />}
        {frames.length > 0 && view === 'grid' && <details className="rx" open={picked.size > 0 || undefined}>
          <summary>個別照片另外填（處理、日期、批次）</summary>
          <MetaBar eid={eid} frames={frames} shown={shown} picked={picked} setPicked={setPicked} setErr={setErr} onApplied={() => refreshFrames(eid)} />
        </details>}
        {frames.length > 0 && <div className="toolbar" style={{ marginTop: 10 }}>
          <div className="seg">
            <button className={view === 'grid' ? 'on' : ''} onClick={() => setView('grid')}>總覽</button>
            <button className={view === 'one' ? 'on' : ''} onClick={() => setView('one')}>逐張調整</button>
          </div>
          <button disabled={!rest.length || !!progress} onClick={cutAll}>一鍵切出其餘 {rest.length} 張{held.length ? `（跳過 🚩 ${held.length} 張）` : ''}</button>
          {progress && <span className="small">{progress.what} {progress.done} / {progress.total} <progress value={progress.done} max={progress.total} /></span>}
          <span className="small muted">{nDone} / {frames.length} 張已切出</span>
          {!todo.length && <button className="ghost" onClick={() => setStep(3)}>都切好了：c 切出與下載 →</button>}
        </div>}
        {!frames.length ? <p className="muted">還沒有照片。<button className="ghost small" onClick={() => setStep(1)}>← 回 a 上傳</button></p>
          : view === 'grid' ? <>
            <div className="chips">
              {[['all', `全部 ${frames.length}`], ['todo', `還沒切 ${rest.length}`], ['hold', `🚩 先不切 ${held.length}`], ['done', `已切 ${nDone}`]].map(([k, t]) =>
                <button key={k} className={`chip ${show === k ? 'on' : ''}`} onClick={() => setShow(k)}>{t}</button>)}
              <span className="small muted">點照片 = 打開來調整</span>
            </div>
            {!shown.length && <p className="muted">這個分類沒有照片。</p>}
            <div className="fgrid">
              {shown.map(f => <div key={f.id} className={`fcard ${f.hold ? 'hold' : f.cut && !f.cut.stale ? 'done' : ''} ${picked.has(f.id) ? 'picked' : ''}`}>
                <button className="fimg" onClick={() => { setFid(f.id); setView('one') }} title={f.relpath}>
                  {f.error ? <span className="warnc small">讀取或分析錯誤</span> : <img loading="lazy" src={frameUrl(eid, f.id, 'thumb.jpg', f.rev)} alt={f.filename} />}
                </button>
                <div className="fcap">
                  <label className="fpick" title="選起來，在上面的「個別照片另外填」一次填。按住 Shift 再點 = 從上一張選到這一張">
                    <input type="checkbox" checked={picked.has(f.id)} onChange={() => {}} onClick={e => togglePick(f, e)} /> 選取</label>
                  <b>{f.meta.light || <span className="warnc">未填處理</span>}</b> <span className="muted">{(f.meta.date || '').slice(5)} {f.meta.time || f.filename}</span><br />
                  <span className="small">{f.plants.length ? `${f.plants.length} 株（${f.plants[0]}–${f.plants[f.plants.length - 1]}）` : '沒有植株'}
                    {f.meta.n_expected && f.plants.length !== f.meta.n_expected ? <span className="warnc"> ≠ 資料庫 {f.meta.n_expected}</span> : ''}
                    {f.n_contacts > 0 && <span className="warnc" title="有植株相接"> · ⇄ 相接</span>}
                    {' · '}{!f.cut ? '還沒切' : f.cut.stale ? <span className="warnc">改過，要重切</span> : <span className="okmsg">✓ 已切 {f.cut.n}</span>}</span>
                </div>
                {needsWork(f) && <button className={`ghost small ${f.hold ? 'danger' : ''}`} onClick={() => setHold(f, !f.hold)}>{f.hold ? '🚩 有問題，先不切（按一下取消）' : '🚩 先不切'}</button>}
              </div>)}
            </div>
          </> : <div className="scalegrid">
            <div className="callist framelist">
              <div className="small muted">{nDone} / {frames.length} 張已切出{noLight ? <span className="warnc"> · {noLight} 張未填處理</span> : ''}</div>
              {groups.map(([g, fs]) => <div key={g} className="callist">
                {g && <div className="small muted fgroup">{g}</div>}
                {fs.map(f => <button key={f.id} className={`calitem ${f.id === fid ? 'on' : ''}`} onClick={() => setFid(f.id)}>
                  {f.hold ? '🚩 ' : f.cut && !f.cut.stale ? '✓ ' : ''}{f.meta.time ? `${(f.meta.date || '').slice(5)} ${f.meta.time}` : f.filename}
                  <small>{f.error ? <span className="warnc">讀取或分析錯誤</span> : <>
                    {f.meta.light ? <b>{f.meta.light}</b> : <span className="warnc">未填處理</span>} · {f.plants.length ? `株 ${f.plants[0]}–${f.plants[f.plants.length - 1]}` : '沒有植株'}
                    {' · '}{!f.cut ? '還沒切' : f.cut.stale ? <span className="warnc">改過，要重切</span> : <span className="okmsg">已切 {f.cut.n} 株</span>}
                    {f.n_contacts > 0 && <span className="warnc" title="有植株相接"> · ⇄</span>}</>}</small>
                </button>)}
              </div>)}
            </div>
            {fid && <Editor key={fid + ':' + lay} eid={eid} fid={fid} exp={exp} meta={meta} setErr={setErr} onDone={onDone} goNext={goNext} nLeft={todo.filter(f => f.id !== fid).length}
              onChange={() => { refreshFrames(eid); refreshExps() }}
              onDeleted={() => { setFid(null); refreshFrames(eid).then(fs => setFid(fs[0]?.id ?? null)); refreshExps() }} />}
          </div>}
      </section>}

      {eid && step === 3 && <section className="card">
        <StepIntro title="c · 切出與下載"
          purpose="切出的每一株是一張透明背景的單株影像，大小和原始照片一樣（不縮放）。它們已經在這個實驗裡，按「下一步」就接著做 ② 檢查圈選、③ 分組、④ 比較；也可以下載成檔案。" />
        <div className="stat">
          <div><b>{frames.length}</b><small>整張照片</small></div>
          <div><b>{nDone}</b><small>已切出的照片</small></div>
          <div><b className={todo.length ? 'warnc' : ''}>{todo.length}</b><small>還沒切（或改過）</small></div>
          <div><b>{nCut}</b><small>切出的植株</small></div>
        </div>
        {progress && <div className="progressline">{progress.what} {progress.done} / {progress.total} …<progress value={progress.done} max={progress.total} /></div>}
        <div className="ctrl">
          {todo.length > 0 && <button className="ghost" onClick={() => { setFid(todo[0].id); setStep(2) }}>← 回去檢查剩下的 {todo.length} 張</button>}
          {rest.length > 0 && <button className="ghost" onClick={cutAll} disabled={!!progress}>一鍵切出其餘 {rest.length} 張{held.length ? `（跳過 🚩 ${held.length} 張）` : ''}</button>}
          {nCut > 0 && <a className="btn" href={`/api/exps/${eid}/cutouts.zip`} download>⬇ 下載切好的影像（ZIP，{nCut} 株）</a>}
          {nCut > 0 && <button onClick={onDone}>下一步：② 檢查圈選 →</button>}
        </div>
        {nCut > 0 && <p className="small muted">ZIP 裡面：<code>批次/日期/處理/批次_日期_處理_plant-株號.png</code>（RGBA，原尺寸，四周 30 px 透明邊）、<code>manifest.csv</code>（每株的來源照片、在照片裡的位置、面積、旗標）、<code>README.txt</code>。
          在 ② 排除或刪除的植株不會放進 ZIP。</p>}
        {noLight > 0 && <p className="note">有 {noLight} 張照片沒有處理：切出的植株不會自動分組，ZIP 裡也不會分到處理的資料夾。回 b 的「總覽」，在「資料夾與處理」填上，再重新切出。</p>}
        {cells.length > 0 && <>
          <h3 className="mxh">切出的植株：處理 × 日期</h3>
          <Matrix cells={cells} rowName="處理" />
        </>}
      </section>}
    </div>
  )
}

// Plants per photo and numbering order for the whole experiment; "apply" changes every photo that is not cut yet.
function LayoutBar({ eid, meta, nTarget, setErr, onApplied }) {
  const [lay, setLay] = useState(null)
  const [busy, setBusy] = useState(false)
  const [msg, setMsg] = useState(null)
  useEffect(() => { api(`/api/exps/${eid}/frames/layout`).then(r => setLay(r.layout)).catch(e => setErr(e.message)) }, [eid, setErr])
  if (!lay) return null
  const orders = meta?.frame_orders ?? {}
  const apply = async how => {
    setBusy(true); setMsg(null)
    try {
      const r = await api(`/api/exps/${eid}/frames/layout`, { method: 'POST', body: JSON.stringify({ ...lay, n_plants: +lay.n_plants || 0, apply: how }) })
      setLay(r.layout); setMsg(how === 'none' ? '已存成這個實驗的預設，之後上傳的照片會用它。' : `已套用到 ${r.changed.length} 張還沒切的照片（之後上傳的也會用它）。手動改過中心點的照片只重新編號。`); onApplied()
    } catch (e) { setErr(e.message) }
    setBusy(false)
  }
  return (
    <div className="panel" style={{ marginTop: 10 }}>
      <div className="ctrl" style={{ marginTop: 0 }}>
        <b>植物排列與編號</b>
        <label title={meta?.frame_formulas?.n_plants}>每張株數 <input className="txt num" type="number" min="0" max="60" style={{ width: 56 }} value={lay.n_plants} onChange={e => setLay({ ...lay, n_plants: e.target.value })} /></label>
        <label title={meta?.frame_formulas?.order}>編號順序 <select value={lay.order} onChange={e => setLay({ ...lay, order: e.target.value })}>
          {Object.entries(orders).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select></label>
        <button disabled={busy || !nTarget} onClick={() => apply('uncut')}>套用到還沒切的 {nTarget} 張</button>
        <button className="ghost small" disabled={busy} onClick={() => apply('none')}>只存成預設</button>
      </div>
      <p className="small muted" style={{ margin: '6px 0 0' }}>{msg || '每張株數 0 = 自動（資料庫有紀錄就用資料庫的株數；否則電腦自己數，葉片相接的也會試著分開）。每張株數都一樣時，直接填數字最穩。這裡管整個實驗；某一張不一樣時，打開那張在「設定」另外選，或用「點選順序編號」。'}</p>
    </div>
  )
}

// Batch / date / light for many photos at once: tick the photos in the overview, type once, apply.
// An empty field is left as it is on each photo.
function MetaBar({ eid, frames, shown, picked, setPicked, setErr, onApplied }) {
  const [form, setForm] = useState({ light: '', date: '', batch: '', cont: false, start: 1 })
  const [busy, setBusy] = useState(false)
  const [msg, setMsg] = useState(null)
  const uniq = k => [...new Set(frames.map(f => f.meta[k]).filter(Boolean))].sort()
  const lights = uniq('light'), dates = uniq('date'), batches = uniq('batch')
  const folder = f => (f.relpath.includes('/') ? f.relpath.split('/').slice(0, -1).join('/') : '')
  const folders = [...new Set(frames.map(folder))].sort()
  const sel = frames.filter(f => picked.has(f.id))
  const blank = frames.filter(f => !f.meta.light)
  const nCut = sel.filter(f => f.cut && !f.cut.stale).length
  const pick = fs => setPicked(new Set(fs.map(f => f.id)))
  const filled = form.light.trim() || form.date.trim() || form.batch.trim() || form.cont
  const apply = async () => {
    if (nCut && !window.confirm(`選取的照片裡有 ${nCut} 張已經切出。條件改了之後，它們會標成「改過，要重切」（重切會取代之前切出的植株）。繼續？`)) return
    setBusy(true); setMsg(null)
    try {
      const r = await api(`/api/exps/${eid}/frames/meta`, { method: 'POST', body: JSON.stringify({
        ids: sel.map(f => f.id), light: form.light.trim() || null, date: form.date.trim() || null, batch: form.batch.trim() || null,
        numbering: form.cont ? 'continue' : 'keep', start_number: +form.start || 1 }) })
      setMsg(`已套用到 ${r.changed.length} 張${r.unchanged ? `；另外 ${r.unchanged} 張本來就是這些值，沒有動` : ''}。`)
      setPicked(new Set()); onApplied()
    } catch (e) { setErr(e.message) }
    setBusy(false)
  }
  return (
    <div className="panel" style={{ marginTop: 10 }}>
      <div className="ctrl" style={{ marginTop: 0, gap: 8 }}>
        <span className="small muted">① 選照片：</span>
        <button className="chip" onClick={() => pick(shown)}>全選（目前顯示的 {shown.length} 張）</button>
        {blank.length > 0 && blank.length < frames.length && <button className="chip warnchip" onClick={() => pick(blank)}>未填處理的 {blank.length} 張</button>}
        {folders.length > 1 && <select value="" onChange={e => pick(frames.filter(f => folder(f) === e.target.value))}>
          <option value="" disabled>選一個資料夾…</option>
          {folders.map(g => <option key={g} value={g}>{g || '（沒有資料夾）'}（{frames.filter(f => folder(f) === g).length} 張）</option>)}</select>}
        {sel.length > 0 && <button className="chip" onClick={() => setPicked(new Set())}>清除選取</button>}
        <span className={`small ${sel.length ? '' : 'muted'}`}>已選 <b style={{ minWidth: 0 }}>{sel.length}</b> 張</span>
      </div>
      <div className="ctrl" style={{ gap: 12 }}>
        <span className="small muted">② 填一次：</span>
        <label><b style={{ minWidth: 0 }}>處理</b> <input className="txt" style={{ width: 90 }} list="mb-lights" placeholder="A-1" value={form.light} onChange={e => setForm({ ...form, light: e.target.value })} /></label>
        {lights.slice(0, 8).map(l => <button key={l} className={`chip ${form.light === l ? 'on' : ''}`} title="這個實驗已經用過的處理，點一下填入" onClick={() => setForm({ ...form, light: l })}>{l}</button>)}
        <label>日期 <input className="txt" style={{ width: 116 }} list="mb-dates" placeholder="2026-06-26" value={form.date} onChange={e => setForm({ ...form, date: e.target.value })} /></label>
        <label>批次 <input className="txt" style={{ width: 120 }} list="mb-batches" value={form.batch} onChange={e => setForm({ ...form, batch: e.target.value })} /></label>
        <datalist id="mb-lights">{lights.map(v => <option key={v} value={v} />)}</datalist>
        <datalist id="mb-dates">{dates.map(v => <option key={v} value={v} />)}</datalist>
        <datalist id="mb-batches">{batches.map(v => <option key={v} value={v} />)}</datalist>
        <label title="選取的照片裡，批次＋日期＋處理都相同的，照拍攝順序接著編：第一張從起始株號開始，下一張接在它後面（4 株 → 1–4，下一張 5–8）。不勾 = 株號不動。">
          <input type="checkbox" checked={form.cont} onChange={e => setForm({ ...form, cont: e.target.checked })} /> 株號接續編</label>
        {form.cont && <label>從 <input className="txt num" type="number" min="1" max="200" style={{ width: 60 }} value={form.start} onChange={e => setForm({ ...form, start: e.target.value })} /> 號開始</label>}
        <button disabled={busy || !sel.length || !filled} onClick={apply}>套用到選取的 {sel.length} 張</button>
      </div>
      <p className="small muted" style={{ margin: '6px 0 0' }}>{msg || '在照片下方勾「選取」（按住 Shift 再點 = 選一整段），填好按「套用」。留白的欄位不會改；株號接續編不勾就不動株號。個別照片不一樣時，點照片打開，在「設定」另外填。'}</p>
    </div>
  )
}

function Editor({ eid, fid, exp, meta, setErr, onDone, onChange, onDeleted, goNext, nLeft }) {
  const [f, setF] = useState(null)
  const [seeds, setSeeds] = useState([])          // local copy while dragging
  const [busy, setBusy] = useState(false)
  const [tool, setTool] = useState('seed')        // 'seed' = click adds a seed | 'region' = click adds a corner of a hand-drawn region
  const [target, setTarget] = useState('new')     // which plant the next seed / region belongs to: 'new' | plant number | 0 (= not a plant)
  const [sel, setSel] = useState(null)
  const [draft, setDraft] = useState([])          // corners of the region being drawn
  const [seq, setSeq] = useState([])              // tool 'number': the plants in the order they were clicked
  const [plain, setPlain] = useState(false)
  const [form, setForm] = useState(null)
  const [hist, setHist] = useState([])            // earlier {seeds, regions} of this frame, newest last (undo)
  const svg = useRef(), drag = useRef(null)
  const palette = meta?.frame_palette ?? ['#ff8c3c']
  const colour = p => p > 0 ? palette[(p - 1) % palette.length] : '#9a9a9a'

  const take = useCallback((r, keep = null) => {
    setF(r); setSeeds(r.seeds); setSel(keep != null && keep < r.seeds.length ? keep : null)
    setForm({ batch: r.meta.batch || '', date: r.meta.date || '', light: r.meta.light || '', start_number: r.meta.start_number || 1,
      n_plants: r.used_params?.n_plants ?? 0, threshold: r.used_params?.threshold ?? 120 })
  }, [])
  useEffect(() => { api(`/api/exps/${eid}/frames/${fid}`).then(r => take(r)).catch(e => setErr(e.message)) }, [eid, fid, take, setErr])

  const patch = async (body, keep = null, record = true) => {      // keep = index of the seed that stays selected afterwards
    setBusy(true)
    const before = f && { seeds: f.seeds, regions: f.regions ?? [] }
    try {
      take(await api(`/api/exps/${eid}/frames/${fid}`, { method: 'PATCH', body: JSON.stringify(body) }), keep); onChange()
      if (record && before && (body.seeds || body.regions || body.auto || body.renumber)) setHist(h => [...h.slice(-49), before])
    }
    catch (e) { setErr(e.message); if (f) setSeeds(f.seeds) }
    setBusy(false)
  }
  const saveSeeds = (s, keep = null) => { setSeeds(s); patch({ seeds: s }, keep) }
  // one step back: a corner of the region being drawn, else the last change to the seeds / hand-drawn regions
  const canUndo = draft.length > 0 || seq.length > 0 || hist.length > 0
  const undo = () => {
    if (busy) return
    if (draft.length) { setDraft(draft.slice(0, -1)); return }
    if (seq.length) { setSeq(seq.slice(0, -1)); return }
    const last = hist[hist.length - 1]
    if (!last) return
    setHist(h => h.slice(0, -1))
    patch({ seeds: last.seeds, regions: last.regions }, null, false)
  }

  useEffect(() => {                               // Delete removes the selected seed; Esc drops the region being drawn
    const onKey = e => {
      if (/^(INPUT|SELECT|TEXTAREA)$/.test(e.target.tagName)) return
      if (e.key === 'Escape' && draft.length) setDraft([])
      if (e.key === 'Escape' && seq.length) setSeq([])
      if ((e.ctrlKey || e.metaKey) && !e.shiftKey && e.key.toLowerCase() === 'z') { e.preventDefault(); undo() }
      if (sel != null && (e.key === 'Delete' || e.key === 'Backspace')) { e.preventDefault(); saveSeeds(seeds.filter((_, i) => i !== sel)) }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  })

  if (!f || !form) return <p className="muted">讀取中…</p>
  const [W, H] = f.size
  const res = f.result
  const plants = res?.plants ?? []
  const regions = f.regions ?? []
  const numbers = [...new Set([...seeds, ...regions].map(s => s.plant).filter(p => p > 0))].sort((a, b) => a - b)
  const r = Math.max(W, H) / 85
  const at = e => {
    const b = svg.current.getBoundingClientRect()
    return { x: Math.round(Math.min(Math.max((e.clientX - b.left) / b.width * W, 0), W - 1)), y: Math.round(Math.min(Math.max((e.clientY - b.top) / b.height * H, 0), H - 1)) }
  }
  const newNumber = () => Math.max(form.start_number - 1, ...numbers) + 1
  const finishRegion = pts => {
    if (pts.length < 3) return
    const plant = target === 'new' ? newNumber() : target
    setDraft([]); patch({ regions: [...regions, { plant, points: pts.map(p => [p.x, p.y]) }] })
  }
  // tool 'number': the plants get the numbers start, start+1, ... in the order they are clicked; plants not clicked follow in their old order
  const finishNumbers = order => {
    const all = [...order, ...numbers.filter(p => !order.includes(p))]
    const map = Object.fromEntries(all.map((p, k) => [p, (+form.start_number || 1) + k]))
    const re = x => (x.plant > 0 ? { ...x, plant: map[x.plant] } : x)
    setSeq([]); setTool('seed'); patch({ seeds: seeds.map(re), regions: regions.map(re) })
  }
  const onBg = e => {
    if (busy || e.button !== 0) return
    const p = at(e)
    if (tool === 'number') {
      const own = seeds.filter(s => s.plant > 0)
      if (!own.length) return
      const near = own.reduce((a, b) => (Math.hypot(a.x - p.x, a.y - p.y) <= Math.hypot(b.x - p.x, b.y - p.y) ? a : b)).plant
      if (seq.includes(near)) return
      const nx = [...seq, near]
      if (nx.length === numbers.length) finishNumbers(nx); else setSeq(nx)
      return
    }
    if (tool === 'region') {
      if (draft.length >= 3 && Math.hypot(p.x - draft[0].x, p.y - draft[0].y) < 2 * r) finishRegion(draft)     // back on the first corner = close
      else setDraft([...draft, p])
      return
    }
    saveSeeds([...seeds, { ...p, plant: target === 'new' ? newNumber() : target }], seeds.length)       // the new seed stays selected: Delete undoes a misclick
  }
  const downSeed = (e, i) => { if (tool !== 'seed') return; e.stopPropagation(); if (busy) return; e.currentTarget.setPointerCapture(e.pointerId); drag.current = { i, moved: false }; setSel(i) }
  const moveSeed = e => {
    const d = drag.current
    if (!d) return
    const p = at(e)
    d.moved = true
    d.seeds = seeds.map((s, i) => i === d.i ? { ...s, ...p } : s)      // kept on the ref: the state may lag one event behind
    setSeeds(d.seeds)
  }
  const upSeed = e => { e.stopPropagation(); const d = drag.current; drag.current = null; if (d?.moved && d.seeds) patch({ seeds: d.seeds }, d.i) }

  const contactsOf = k => (res?.contacts ?? []).filter(c => c.plants.includes(k)).map(c => c.plants.find(p => p !== k))
  const metaChanged = form.batch !== (f.meta.batch || '') || form.date !== (f.meta.date || '') || form.light !== (f.meta.light || '') || +form.start_number !== (f.meta.start_number || 1)
  const cut = f.cut, stale = cut && cut.rev !== f.rev
  const nPlants = plants.filter(p => p.area).length
  const nOld = cut ? Object.keys(cut.images).length : 0
  const ppc = exp?.px_per_cm
  const fromDb = f.meta.source?.startsWith('database')
  const doCut = async next => {
    if (cut && !window.confirm(`重新切出會取代這張照片之前切出的 ${nOld} 株（它們在 ② ③ 的確認、分組標記會一起消失）。繼續？`)) return
    setBusy(true)
    let ok = false
    try { take(await api(`/api/exps/${eid}/frames/${fid}/cut`, { method: 'POST' })); onChange(); ok = true } catch (e) { setErr(e.message) }
    setBusy(false)
    if (ok && next) goNext()
  }
  const del = async () => {
    if (!window.confirm(`刪除這張整張照片${nOld ? `和它切出的 ${nOld} 株` : ''}？這個動作無法復原。`)) return
    try { await api(`/api/exps/${eid}/frames/${fid}?images=true`, { method: 'DELETE' }); onDeleted() } catch (e) { setErr(e.message) }
  }
  const issues = []
  if (res) {
    if (!nPlants) issues.push('沒有找到植株：打開「設定」調高綠色閾值，或自己點中心點。')
    if (f.meta.n_expected && nPlants !== f.meta.n_expected) issues.push(`資料庫記錄這張有 ${f.meta.n_expected} 株，現在分成 ${nPlants} 株。`)
    if (res.contacts.length) issues.push(`⇄ 相接的植株：${res.contacts.map(c => `第 ${c.plants[0]}、${c.plants[1]} 株`).join('；')}。照片看不出重疊的葉片是誰的，分界是估計的（或你手動畫的），請看一下合不合理。`)
    if (res.seeds_off_plant.length) issues.push(`有 ${res.seeds_off_plant.length} 個中心點不在植株上，沒有作用：拖到葉片上或刪掉。`)
    if (plants.some(p => !p.area)) issues.push(`第 ${plants.filter(p => !p.area).map(p => p.plant).join('、')} 株沒有像素。`)
    if (!f.meta.light) issues.push('還沒填處理：回「總覽」在「資料夾與處理」填；只有這一張不一樣時，打開下面的「設定」填。切出後才會自動分組。')
  }

  return (
    <div>
      <div className="ctrl" style={{ marginTop: 0 }}>
        <b>{f.meta.light ? `${f.meta.light} ` : ''}{f.meta.date || ''} {f.meta.time || ''}</b>
        <span className="muted small">{f.relpath} · {W}×{H} px{busy ? ' · 計算中…' : ''}</span>
      </div>
      {f.error ? <p className="note">這張照片分析失敗：{f.error}</p> : <>
        {res && (issues.length ? <div className="note">{issues.map((t, i) => <div key={i}>{t}</div>)}</div>
          : <p className="okmsg small">✓ 找到 {nPlants} 株，彼此沒有相接{fromDb ? `；處理 ${f.meta.light}、株號 ${plants[0]?.plant}–${plants[plants.length - 1]?.plant} 來自資料庫的拍攝時間` : ''}。看一下顏色對不對就可以切出。</p>)}

        <div className="toolbar">
          <div className="seg">
            <button className={tool === 'seed' ? 'on' : ''} onClick={() => { setTool('seed'); setDraft([]); setSeq([]) }}>中心點</button>
            <button className={tool === 'region' ? 'on' : ''} onClick={() => { setTool('region'); setSel(null); setSeq([]) }}>手動圈選</button>
            <button className={tool === 'number' ? 'on' : ''} onClick={() => { setTool('number'); setSel(null); setDraft([]); setSeq([]) }}>點選順序編號</button>
          </div>
          {tool === 'number' ? <>
            <span className="small muted">照你要的順序，一株一株點（點在那一株上）：第一個點到的是第 {+form.start_number || 1} 株。已點 {seq.length} / {numbers.length}</span>
            <button className="ghost small" disabled={!seq.length || busy} onClick={() => finishNumbers(seq)}>完成（沒點到的排在後面）</button>
            <button className="ghost small" disabled={!seq.length} onClick={() => setSeq([])}>重來</button>
          </> : <>
            <span className="small muted">{tool === 'seed' ? '點照片放一個中心點給：' : '把範圍圈起來，歸給：'}</span>
            <button className={`chip ${target === 'new' ? 'on' : ''}`} onClick={() => setTarget('new')}>＋ 新的一株</button>
            {numbers.map(p => <button key={p} className={`chip ${target === p ? 'on' : ''}`} onClick={() => setTarget(p)}><span className="swatch" style={{ background: colour(p) }} />第 {p} 株</button>)}
            <button className={`chip ${target === 0 ? 'on' : ''}`} onClick={() => setTarget(0)} title="綠色但不是要量的植株（雜物、標籤、不要的植株）：圈到的像素不歸給任何一株">× 不是植株</button>
          </>}
          <button className="ghost small" style={{ marginLeft: 'auto' }} disabled={!canUndo || busy} onClick={undo}
            title="回到前一個動作：畫到一半的圈選退一個角；否則復原上一次對中心點或手動圈選的更動（Ctrl+Z / ⌘Z）。只記得打開這張照片之後的動作。">↶ 復原上一步{hist.length ? `（${hist.length}）` : ''}</button>
          <button className="ghost small" onPointerDown={() => setPlain(true)} onPointerUp={() => setPlain(false)} onPointerLeave={() => setPlain(false)}>按住看原圖</button>
        </div>
        {tool === 'region' && <div className="regionbar small muted">
          <span>沿著要改的範圍一個角一個角點（線可以畫過黑色背景，只有圈到的植株像素會改），點回第一個點或按「完成」。已點 {draft.length} 個角</span>
          <button className="ghost small" disabled={draft.length < 3 || busy} onClick={() => finishRegion(draft)}>完成</button>
          <button className="ghost small" disabled={!draft.length} onClick={() => setDraft(draft.slice(0, -1))}>退一個角</button>
          <button className="ghost small" disabled={!draft.length} onClick={() => setDraft([])}>取消（Esc）</button>
        </div>}

        <div className="frameview" style={{ maxWidth: `calc(84vh * ${(W / H).toFixed(4)})` }}>
          <img src={frameUrl(eid, fid, plain ? 'view.jpg' : 'overlay.jpg', f.rev)} alt={f.filename} draggable={false} />
          <svg ref={svg} viewBox={`0 0 ${W} ${H}`} onPointerDown={onBg} style={{ opacity: plain ? 0 : 1 }}>
            {regions.map((g, i) => <polygon key={i} points={g.points.map(p => p.join(',')).join(' ')} fill="none" stroke={colour(g.plant)} strokeWidth={r / 5} strokeDasharray={`${r / 2} ${r / 2}`} style={{ pointerEvents: 'none' }} />)}
            {draft.length > 0 && <>
              <polyline points={draft.map(p => `${p.x},${p.y}`).join(' ')} fill="none" stroke="#fff" strokeWidth={r / 5} style={{ pointerEvents: 'none' }} />
              {draft.map((p, i) => <circle key={i} cx={p.x} cy={p.y} r={i === 0 ? r * 0.7 : r * 0.35} fill={i === 0 ? '#fff' : '#ddd'} stroke="#000" strokeWidth={r / 10} style={{ pointerEvents: 'none' }} />)}
            </>}
            {seeds.map((s, i) => <g key={i} onPointerDown={e => downSeed(e, i)} onPointerMove={moveSeed} onPointerUp={upSeed} style={{ cursor: tool === 'seed' ? 'grab' : 'crosshair', pointerEvents: tool === 'seed' ? 'auto' : 'none' }}>
              <circle cx={s.x} cy={s.y} r={r} fill={colour(s.plant)} stroke={i === sel ? '#fff' : '#000'} strokeWidth={i === sel ? r / 4 : r / 8} />
              <text x={s.x} y={s.y} textAnchor="middle" dominantBaseline="central" fontSize={r * 1.15} fontWeight="700" fill="#000" style={{ pointerEvents: 'none' }}>{s.plant <= 0 ? '×' : tool !== 'number' ? s.plant : seq.includes(s.plant) ? (+form.start_number || 1) + seq.indexOf(s.plant) : '?'}</text>
            </g>)}
          </svg>
        </div>

        {tool === 'seed' && sel != null && seeds[sel] && <div className="ctrl">
          <span className="small">選到的中心點屬於</span>
          <select value={seeds[sel].plant} onChange={e => saveSeeds(seeds.map((s, i) => i === sel ? { ...s, plant: +e.target.value } : s), sel)}>
            {[...new Set([...numbers, seeds[sel].plant])].filter(p => p > 0).sort((a, b) => a - b).map(p => <option key={p} value={p}>第 {p} 株</option>)}
            <option value={0}>× 不是植株</option>
          </select>
          <button className="ghost" disabled={busy} onClick={() => saveSeeds(seeds.filter((_, i) => i !== sel))}>刪除這個點</button>
          <span className="small muted">可以拖動；按 Delete 也能刪</span>
        </div>}
        {regions.length > 0 && <div className="chips" style={{ marginTop: 8 }}>
          <span className="small muted">手動圈選：</span>
          {regions.map((g, i) => <span key={i} className="chip static"><span className="swatch" style={{ background: colour(g.plant) }} />{g.plant > 0 ? `→ 第 ${g.plant} 株` : '→ 不是植株'}
            <button className="ghost small" style={{ marginLeft: 6, padding: '0 6px' }} disabled={busy} title="刪除這個圈選" onClick={() => patch({ regions: regions.filter((_, k) => k !== i) })}>✕</button></span>)}
        </div>}

        <div className="ctrl">
          <button disabled={busy || !nPlants || metaChanged} onClick={() => doCut(true)}>
            {!cut ? `✓ 分得對，切出這 ${nPlants} 株` : `✓ 重新切出（取代之前的 ${nOld} 株）`}{nLeft > 0 ? '，下一張 →' : ''}</button>
          <button className="ghost" disabled={busy} onClick={goNext}>{cut && !stale ? '下一張 →' : '先跳過 →'}</button>
          {(!cut || stale) && <button className={`ghost ${f.hold ? 'danger' : ''}`} disabled={busy}
            title="標成有問題：「一鍵切出其餘」會跳過這張，留著之後調整。切出這張時標記會自動拿掉。"
            onClick={async () => { try { take(await api(`/api/exps/${eid}/frames/${fid}`, { method: 'PATCH', body: JSON.stringify({ hold: !f.hold }) })); onChange() } catch (e) { setErr(e.message) } }}>
            {f.hold ? '🚩 已標記先不切（按一下取消）' : '🚩 有問題，先不切'}</button>}
          {metaChanged && <span className="small warnc">設定改了還沒按「套用」</span>}
          {cut && !stale && <span className="small okmsg">已在 {cut.at.replace('T', ' ')} 切出</span>}
          {stale && <span className="small warnc">切出之後又改過，實驗裡的還是舊的</span>}
        </div>

        {f.cut_images?.length > 0 && <>
          <div className="strip">{f.cut_images.map(im => <button key={im.id} className={`pthumb ${im.status === 'check' ? 'flag' : ''}`} onClick={onDone}
            title={`${im.relpath}\n${im.status === 'check' ? '待確認：' + im.flags.join(', ') : ''}`}>
            <img loading="lazy" src={imgUrl(eid, im.id, 'crop.jpg', im.rev)} alt={`plant ${im.plant}`} />
            <span className="plab">{im.condition ? `${im.condition} ` : ''}#{im.plant}</span>
            <span className="psub">{im.area != null ? `${im.area.toLocaleString()} px` : ''}</span></button>)}</div>
          <p className="small muted">{stale ? '這些是上一次切出的（舊的）。' : '這張照片切出的植株，已經在實驗裡。'}黃框 = 待確認（超出照片，或和鄰株相接）。
            <a className="small" href={`/api/exps/${eid}/cutouts.zip?frame=${fid}`} download> ⬇ 下載這 {f.cut_images.length} 株（ZIP）</a></p>
        </>}

        {res && <details className="rx">
          <summary>每一株的數字（面積、外接框、註記）</summary>
          <table className="mini">
            <thead><tr><th style={{ textAlign: 'left' }}>株</th><th>面積 px</th>{ppc && <th>面積 cm²</th>}<th>外接框 px</th>{ppc && <th>外接框 cm</th>}<th>片數</th><th style={{ textAlign: 'left' }}>註記</th></tr></thead>
            <tbody>{plants.map(p => <tr key={p.plant}>
              <td style={{ textAlign: 'left' }}><span className="swatch" style={{ background: colour(p.plant) }} />{f.meta.light ? `${f.meta.light} ` : ''}plant-{pno(p.plant)}</td>
              <td>{p.area.toLocaleString()}</td>{ppc && <td>{num(p.area / ppc / ppc, 2)}</td>}
              <td>{p.bbox ? `${p.bbox[2]}×${p.bbox[3]}` : '–'}</td>{ppc && <td>{p.bbox ? `${num(p.bbox[2] / ppc, 1)}×${num(p.bbox[3] / ppc, 1)}` : '–'}</td>}
              <td>{p.pieces || '–'}</td>
              <td style={{ textAlign: 'left' }} className="small">
                {!p.area && <span className="warnc">沒有像素</span>}
                {p.touches?.length > 0 && <span className="orange">✂ 超出照片（{p.touches.map(s => SIDE[s]).join('、')}），面積是低估值 </span>}
                {contactsOf(p.plant).length > 0 && <span className="warnc">⇄ 和第 {contactsOf(p.plant).join('、')} 株相接</span>}
              </td></tr>)}</tbody>
          </table>
          <p className="small muted">植株像素共 {res.plant_px.toLocaleString()}；沒有歸給任何一株 {res.unassigned_px.toLocaleString()} px（灰色）{res.ignored_px > 0 && <>；標成「不是植株」 {res.ignored_px.toLocaleString()} px</>}。
            {ppc ? <> 比例尺 {ppc} px/cm（這個實驗的設定）。</> : <> 這個實驗還沒設定比例尺，所以只有像素；切出的影像是原尺寸，之後設定了就能直接換成 cm。</>}</p>
        </details>}

        <details className="rx" open={!f.meta.light || undefined}>
          <summary>設定（處理、株號、株數、綠色閾值）{fromDb ? ' — 已從資料庫自動填好' : ''}</summary>
          <div className="ctrl">
            <label>批次 <input className="txt" style={{ width: 120 }} value={form.batch} onChange={e => setForm({ ...form, batch: e.target.value })} /></label>
            <label>日期 <input className="txt" style={{ width: 110 }} value={form.date} placeholder="2026-06-26" onChange={e => setForm({ ...form, date: e.target.value })} /></label>
            <label><b>處理</b> <input className="txt" style={{ width: 70 }} value={form.light} placeholder="A-1" onChange={e => setForm({ ...form, light: e.target.value })} /></label>
            <label>起始株號 <input className="txt num" type="number" min="1" max="200" style={{ width: 64 }} value={form.start_number} onChange={e => setForm({ ...form, start_number: e.target.value })} /></label>
            <button className={metaChanged ? '' : 'ghost'} disabled={!metaChanged || busy}
              onClick={() => patch({ meta: { batch: form.batch, date: form.date, light: form.light, start_number: +form.start_number || 1 } })}>套用</button>
          </div>
          <p className="small muted" style={{ margin: '4px 0' }}>{fromDb ? '處理與株號是用檔名的拍攝時間，從實驗室資料庫對出來的。' : f.meta.time ? `拍攝時間 ${f.meta.time}，資料庫裡沒有這個時間：請自己填處理和起始株號。` : '檔名裡沒有拍攝時間：請自己填。'}</p>
          <div className="ctrl">
            <label title={meta?.frame_formulas?.n_plants}>株數 <input className="txt num" type="number" min="0" max="60" style={{ width: 56 }} value={form.n_plants} onChange={e => setForm({ ...form, n_plants: e.target.value })} /></label>
            <label title={meta?.frame_formulas?.threshold}>綠色閾值 <input className="txt num" type="number" min="0" max="255" style={{ width: 64 }} value={form.threshold} onChange={e => setForm({ ...form, threshold: e.target.value })} /></label>
            <button className="ghost" disabled={busy} onClick={() => patch({ params: { n_plants: +form.n_plants || 0, threshold: +form.threshold }, auto: true })}>重新自動找中心點</button>
            <button className="ghost" disabled={busy || !numbers.length} title={meta?.frame_formulas?.order} onClick={() => patch({ renumber: true })}>重新編號（上→下、左→右）</button>
            <button className="ghost" onClick={del}>刪除這張照片</button>
          </div>
          <div className="ctrl">
            <label title={meta?.frame_formulas?.order}>這張的編號順序 <select value={f.meta.order || 'row_lr_tb'} disabled={busy} onChange={e => patch({ meta: { order: e.target.value } })}>
              {Object.entries(meta?.frame_orders ?? {}).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select></label>
            <span className="small muted">選了就立刻重新編號（只改這一張）。都不合用：用上面的「點選順序編號」。</span>
          </div>
          <p className="small muted" style={{ margin: '4px 0' }}>株數 0 = 自動（電腦自己數：先分團，再看每一團的冠層有幾個密集的中心；葉片大面積重疊時仍可能數錯，數錯就填株數）。重新自動找會換掉現在的中心點，手動圈選會保留。</p>
        </details>
      </>}
    </div>
  )
}
