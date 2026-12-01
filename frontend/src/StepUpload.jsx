import { useMemo, useRef, useState } from 'react'
import { api, filesFromDrop, isImage } from './lib.js'
import { StepIntro } from './ui.jsx'

const base = p => p.split('/').pop()

export default function StepUpload({ exp, images, reload, onNext, setErr }) {
  const [picked, setPicked] = useState(null)     // [{file, path}]
  const [skipNames, setSkipNames] = useState(new Set())
  const [progress, setProgress] = useState(null)
  const [result, setResult] = useState(null)
  const [over, setOver] = useState(false)
  const fileRef = useRef(), dirRef = useRef()

  const choose = list => {
    const imgs = list.filter(x => isImage(x.path))
    setPicked(imgs); setResult(null)
    // the instrument may export several images per plant (e.g. Color.png + Depth.png): pre-untick non-colour names
    const names = new Set(imgs.map(x => base(x.path)))
    // instrument folders hold Color.png next to 16 band images (L405.png …), index maps and mask.png: keep only Color
    const isColor = n => /^colou?r(_composite)?\./i.test(n)      // Color_composite.png = the lab database's stand-in where Color.png is missing
    const hasColor = [...names].some(isColor)
    const guess = [...names].filter(n => names.size > 1 && (hasColor ? !isColor(n) : /(depth|ndvi|ndre|mask|height|nir|infrared|thermal|^L\d{3}\.)/i.test(n)))
    setSkipNames(new Set(guess))
  }
  const fromInput = e => choose([...e.target.files].map(f => ({ file: f, path: f.webkitRelativePath || f.name })))
  const onDrop = async e => { e.preventDefault(); setOver(false); choose(await filesFromDrop(e.dataTransfer)) }

  const nameCounts = useMemo(() => {
    const c = {}
    for (const x of picked || []) c[base(x.path)] = (c[base(x.path)] || 0) + 1
    return Object.entries(c).sort((a, b) => b[1] - a[1])
  }, [picked])
  const repeated = nameCounts.filter(([, n]) => n > 1)
  const todo = (picked || []).filter(x => !skipNames.has(base(x.path)))
  const nFolders = new Set((picked || []).map(x => x.path.split('/').slice(0, -1).join('/'))).size

  const start = async () => {
    let added = 0, dup = 0
    for (let i = 0; i < todo.length; i += 6) {
      setProgress({ done: i, total: todo.length })
      const fd = new FormData()
      todo.slice(i, i + 6).forEach(x => { fd.append('files', x.file, x.file.name); fd.append('paths', x.path) })
      try {
        const r = await api(`/api/exps/${exp.id}/images`, { method: 'POST', body: fd })
        r.forEach(u => (u.duplicate ? dup++ : u.id && added++))
      } catch (e) { setErr(e.message); break }
      if (i % 36 === 0) reload()
    }
    // folder naming like A-1/2026-06-08_13-48-07/plant-03/Color.png → conditions are filled in automatically
    let auto = null
    try {
      const r = await api(`/api/exps/${exp.id}/autolabel`, { method: 'POST', body: JSON.stringify({ apply: true }) })
      if (r.n_matched) auto = { n: r.n_matched, conds: [...new Set(r.rows.map(x => x.new).filter(Boolean))].sort(), dims: r.dims, parts: r.parts }
    } catch (e) { setErr(e.message) }
    setProgress(null); setPicked(null); setResult({ added, dup, auto }); reload()
  }

  return (
    <section className="card">
      <StepIntro title="① 上傳照片 Upload"
        purpose="把這次實驗的單株照片放進來：一張照片一株植物，最好是儀器輸出、背景透明的 PNG。上傳時電腦會同時自動圈出每張的植株。"
        steps={[
          <>按 <b>選擇資料夾</b>，選整個實驗的資料夾（或直接把資料夾拖進下面的框）。可以一次丟一個光照、一個時間點，也可以一次丟很多個。</>,
          <>資料夾照儀器的命名（<code>A-1/2026-06-08_13-48-07/plant-03/Color.png</code>，或資料夾名稱寫 <code>0608 A1</code>）→ 上傳完會<b>自動標記</b>光照、日期、株號，不用再手動分組。</>,
          <>看一下找到的照片數量對不對；每株有好幾種影像（Color.png、L405.png …、mask.png）時，只會勾 Color。</>,
          <>按 <b>開始上傳</b>。同一張照片重複上傳會自動略過，不會算兩次。</>,
        ]} />

      <div className={`drop ${over ? 'over' : ''}`}
        onDragOver={e => { e.preventDefault(); setOver(true) }} onDragLeave={() => setOver(false)} onDrop={onDrop}>
        {progress ? <>上傳並分析中 {progress.done} / {progress.total} …<progress value={progress.done} max={progress.total} /></>
          : <>把資料夾或照片拖到這裡 · Drop a folder or images here</>}
      </div>
      <div className="ctrl">
        <button onClick={() => dirRef.current.click()} disabled={!!progress}>選擇資料夾 Choose folder</button>
        <button className="ghost" onClick={() => fileRef.current.click()} disabled={!!progress}>選擇檔案 Choose files</button>
        <span className="muted small">這個實驗目前有 {images.length} 張</span>
        <input ref={dirRef} type="file" webkitdirectory="" multiple hidden onChange={fromInput} />
        <input ref={fileRef} type="file" accept="image/*" multiple hidden onChange={fromInput} />
      </div>

      {picked && !progress && <div className="panel">
        <p>找到 <b>{picked.length}</b> 張圖片，分布在 <b>{nFolders}</b> 個資料夾。</p>
        {repeated.length > 0 && <>
          <p className="small">這些檔名在很多資料夾裡重複出現（通常是儀器每株輸出的固定檔名）。只勾要分析的彩色照片：</p>
          <div className="chips">{nameCounts.map(([n, c]) => <label key={n} className="chk">
            <input type="checkbox" checked={!skipNames.has(n)} onChange={e => {
              const s = new Set(skipNames); e.target.checked ? s.delete(n) : s.add(n); setSkipNames(s)
            }} /> {n} ×{c}</label>)}</div>
        </>}
        <p className="small muted">例：{todo.slice(0, 4).map(x => x.path).join('、')}{todo.length > 4 ? ' …' : ''}</p>
        <div className="ctrl">
          <button disabled={!todo.length} onClick={start}>開始上傳 {todo.length} 張</button>
          <button className="ghost" onClick={() => setPicked(null)}>取消</button>
        </div>
      </div>}

      {result && <div className="panel ok">
        <p>完成：新增 <b>{result.added}</b> 張{result.dup ? `，${result.dup} 張之前已上傳過（略過）` : ''}。</p>
        {result.auto
          ? <p>已依資料夾命名<b>自動標記 {result.auto.n} 張</b>，共 {result.auto.conds.length} 個條件：{result.auto.conds.slice(0, 14).join('、')}{result.auto.conds.length > 14 ? ' …' : ''}
            {result.auto.dims?.date?.length > 0 && <span className="muted">（日期 {result.auto.dims.date.join('、')}）</span>}。想改標記方式，到「③ 分組」。</p>
          : <p className="small muted">資料夾名稱裡沒有找到光照代號（例如 A-1），條件要到「③ 分組」指定。</p>}
        <button onClick={onNext}>下一步：檢查圈選 →</button>
      </div>}
    </section>
  )
}
