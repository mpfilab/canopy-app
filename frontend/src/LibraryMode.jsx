import { useEffect, useMemo, useState } from 'react'
import { api } from './lib.js'
import { StepIntro } from './ui.jsx'

const md = d => d.slice(5).replace('-', '')                     // 2026-06-08 → 0608
const pno = n => 'plant-' + String(n).padStart(2, '0')
const libImg = (id, size) => `/api/library/img/${id}?size=${size}`
const QUAL = { ok: '正常', tiny_or_sparse_plant: '極小／稀疏', no_visible_plant: '未見植株' }

// Browse the colour-image database on this host, then copy the chosen plants into an experiment.
export default function LibraryMode({ eid: curEid, expName, onImported, onDone }) {
  const [ov, setOv] = useState(null)
  const [batch, setBatch] = useState('')
  const [dates, setDates] = useState([])
  const [lights, setLights] = useState([])
  const [plant, setPlant] = useState('')
  const [res, setRes] = useState(null)
  const [err, setErr] = useState(null)
  const [big, setBig] = useState(null)                           // {rows, k}
  const target = curEid
  const [prog, setProg] = useState(null)
  const [done, setDone] = useState(null)

  useEffect(() => {
    api('/api/library').then(o => { setOv(o); if (o.available && o.batches.length) setBatch(o.batches[0].batch_code) }).catch(e => setErr(e.message))
  }, [])
  const b = ov?.batches?.find(x => x.batch_code === batch)
  // a new batch starts with its first day and all lights
  useEffect(() => { if (b) { setDates([b.dates[0].date]); setLights([]); setDone(null) } }, [batch]) // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    if (!batch || !dates.length) { setRes(null); return }
    const q = new URLSearchParams({ batch, dates: dates.join(','), lights: lights.join(','), plant: plant || 0 })
    const t = setTimeout(() => api('/api/library/plants?' + q).then(setRes).catch(e => setErr(e.message)), 120)
    return () => clearTimeout(t)
  }, [batch, dates, lights, plant])

  const rows = useMemo(() => res?.rows ?? [], [res])
  const withColor = rows.filter(r => r.has_color)
  const groups = useMemo(() => {                                  // date → light → rows
    const g = {}
    rows.forEach(r => { ((g[r.date] = g[r.date] || {})[r.light_code] = g[r.date][r.light_code] || []).push(r) })
    return g
  }, [rows])
  const toggle = (set, v) => set(list => list.includes(v) ? list.filter(x => x !== v) : [...list, v].sort())
  const nImport = res ? (res.total > rows.length ? null : withColor.length) : 0

  const run = async () => {
    setErr(null); setDone(null)
    try {
      const q = new URLSearchParams({ batch, dates: dates.join(','), lights: lights.join(','), plant: plant || 0 })
      const ids = await api('/api/library/ids?' + q)
      let eid = target
      let added = 0, dup = 0, skipped = 0
      for (let i = 0; i < ids.length; i += 24) {
        setProg({ done: i, total: ids.length })
        const r = await api(`/api/exps/${eid}/import_library`, { method: 'POST', body: JSON.stringify({ ids: ids.slice(i, i + 24) }) })
        r.forEach(u => (u.skipped ? skipped++ : u.duplicate ? dup++ : added++))
      }
      const lab = await api(`/api/exps/${eid}/autolabel`, { method: 'POST', body: JSON.stringify({ apply: true }) })
      const conds = [...new Set(lab.rows.map(x => x.new).filter(Boolean))].sort()
      setDone({ eid, added, dup, skipped, conds }); onImported?.()
    } catch (e) { setErr(e.message) }
    setProg(null)
  }

  if (ov && !ov.available) return <section className="card"><h2>影像資料庫</h2><p className="warnc">這台主機上找不到影像資料庫（{ov.path}）。</p></section>
  return (
    <section className="card">
      {err && <div className="msg errbar" onClick={() => setErr(null)}>⚠️ {err}（點一下關閉）</div>}
      <StepIntro title="從實驗室資料庫匯入 Image database"
        purpose="存在 4070 主機上的單株彩色影像（來自學生的 Greenhouse 資料庫，每株每次拍攝一張 Color.png，背景透明）。在這裡看照片，選好範圍後匯入成實驗，app 會自動圈選、依光照代號自動標記，直接比較。"
        steps={[
          <>選 <b>批次</b>，再選 <b>日期</b>（可以複選）。光照不選 = 全部 12 種。</>,
          <>下方依日期、光照列出每一株。<b>點縮圖看原圖</b>和這一筆的資料。</>,
          <>按 <b>匯入並自動標記</b>，照片會加進目前的實驗：只有一天 → 條件是光照（A-1 … D-3）；有好幾天 → 條件是「日期＋光照」（0608 A-1）。</>,
        ]} />
      {!ov ? <p className="muted">讀取資料庫…</p> : <>
        <p className="small muted">{ov.info?.name} · 共 {ov.n.toLocaleString()} 筆，其中 {ov.n_color.toLocaleString()} 筆有彩色影像{ov.n_composite ? <>（{ov.n_composite.toLocaleString()} 筆是<b>合成影像</b>）</> : null} · 位置 <code>{ov.path}</code></p>

        <h4 className="libh">1 · 批次</h4>
        <div className="methods">{ov.batches.map(x => <button key={x.batch_code} className={`mcard ${batch === x.batch_code ? 'on' : ''}`} onClick={() => setBatch(x.batch_code)}>
          <b>{x.display_name} <span>{x.batch_code}</span></b>
          <span>{x.first_date} ～ {x.last_date} · {x.n_lights} 種光照 × 每光 {x.plants_per_light} 株 × {x.n_dates} 天<br />{x.n_records.toLocaleString()} 筆（有彩色影像 {x.n_color.toLocaleString()}{x.n_composite ? `，其中合成 ${x.n_composite.toLocaleString()}` : ''}）</span></button>)}</div>

        {b && <>
          <h4 className="libh">2 · 日期 <span className="muted small">（MMDD；數字 = 那天有彩色影像的株數；<span className="compmark">合</span> = 那天有合成影像）</span></h4>
          <div className="chips">
            {b.dates.map(d => <button key={d.date} className={`chip ${dates.includes(d.date) ? 'on sel' : ''}`} onClick={() => toggle(setDates, d.date)}
              title={d.n_composite ? `${d.date} · ${d.n_composite} 株是合成影像（來源沒有 Color.png）` : d.date}>
              {md(d.date)} <small>{d.n_color}{d.n_color < d.n ? `/${d.n}` : ''}</small>{d.n_composite ? <span className="compmark">合</span> : null}</button>)}
            <button className="ghost small" onClick={() => setDates(b.dates.map(d => d.date))}>全選</button>
            <button className="ghost small" onClick={() => setDates([])}>清除</button>
          </div>
          <h4 className="libh">3 · 光照 <span className="muted small">（不選 = 全部）</span></h4>
          <div className="chips">
            {b.lights.map(l => <button key={l} className={`chip ${lights.includes(l) ? 'on sel' : ''}`} onClick={() => toggle(setLights, l)}>{l}</button>)}
            {lights.length > 0 && <button className="ghost small" onClick={() => setLights([])}>全部光照</button>}
            <label className="small">株號 <input className="txt num" type="number" min="1" max={b.plants_per_light} value={plant} placeholder="全部"
              onChange={e => setPlant(e.target.value)} /></label>
          </div>
        </>}

        {!dates.length && <p className="muted">請至少選一個日期。</p>}
        {res && dates.length > 0 && <>
          <div className="sticky top">
            <span>符合 <b>{res.total.toLocaleString()}</b> 筆{res.total > rows.length ? `（下面只顯示前 ${rows.length} 筆，匯入時會全部匯入）` : ''}
              {rows.length - withColor.length > 0 && <span className="warnc"> · {rows.length - withColor.length} 筆沒有彩色影像，不會匯入</span>}</span>
            <span>→ 匯入到</span>
            <b>目前的實驗「{expName}」</b>
            <button disabled={!!prog || !res.total} onClick={run}>匯入{nImport != null ? ` ${nImport} 張` : ''}並自動標記</button>
            {prog && <span>匯入並圈選中 {prog.done} / {prog.total} <progress value={prog.done} max={prog.total} /></span>}
          </div>
          {done && <div className="panel ok">
            <p>完成：新增 <b>{done.added}</b> 張{done.dup ? `，${done.dup} 張之前已匯入過（略過）` : ''}{done.skipped ? `，${done.skipped} 筆沒有彩色影像` : ''}。
              已自動標記成 <b>{done.conds.length}</b> 個條件：{done.conds.slice(0, 14).join('、')}{done.conds.length > 14 ? ' …' : ''}</p>
            <button onClick={onDone}>下一步：檢查圈選 →</button>
          </div>}

          <div className="ch2">
            <h3>植株</h3>
            <span className="muted small">每張都縮放成一樣大，用來看形狀和有沒有拍到；影像外圍的空白多寡不代表植株大小，大小要匯入後看面積。虛線框 = 學生資料庫標為極小或未見植株。<span className="compmark">合成</span> = 來源沒有 Color.png，用遮罩加 3 個波段合成的影像：形狀可用，顏色只供檢視。</span>
          </div>
          {Object.keys(groups).sort().map(d => <div key={d} className="libdate">
            <h4>{d} <span className="muted small">{md(d)}</span></h4>
            {Object.keys(groups[d]).sort().map(l => <div key={l} className="librow">
              <div className="liblab"><b>{l}</b><span>{groups[d][l].filter(r => r.has_color).length} 株</span></div>
              <div className="strip">{groups[d][l].map(r => r.has_color
                ? <button key={r.id} className={`pthumb lib ${r.quality_status !== 'ok' ? 'flag' : ''}`} title={`${l} ${pno(r.plant_number)} · ${r.width_px}×${r.height_px}px${r.color_source === 'composite' ? ' · 合成影像' : ''}`}
                    onClick={() => setBig({ rows: groups[d][l].filter(x => x.has_color), k: groups[d][l].filter(x => x.has_color).indexOf(r) })}>
                    <span className="libimg"><img loading="lazy" src={libImg(r.id, 120)} alt={`${l} ${pno(r.plant_number)}`} />{r.color_source === 'composite' && <span className="compmark tag">合成</span>}</span>
                    <span className="plab">{pno(r.plant_number)}</span></button>
                : <div key={r.id} className="pthumb lib none" title="學生的資料庫裡這一筆沒有彩色影像"><span className="libimg">無彩色影像</span><span className="plab">{pno(r.plant_number)}</span></div>)}</div>
            </div>)}
          </div>)}
        </>}
      </>}
      {big && <LibBox rows={big.rows} start={big.k} onClose={() => setBig(null)} path={ov?.path} />}
    </section>
  )
}

function LibBox({ rows, start, onClose, path }) {
  const [k, setK] = useState(start)
  const r = rows[k]
  useEffect(() => {
    const h = e => {
      if (e.key === 'Escape') onClose()
      else if (e.key === 'ArrowRight' && k < rows.length - 1) setK(k + 1)
      else if (e.key === 'ArrowLeft' && k > 0) setK(k - 1)
    }
    window.addEventListener('keydown', h); return () => window.removeEventListener('keydown', h)
  }, [k, rows.length, onClose])
  return (
    <div className="lbox-back" onClick={onClose}>
      <div className="lbox" onClick={e => e.stopPropagation()} role="dialog" aria-label="資料庫影像">
        <div className="vbar">
          <button className="ghost" onClick={() => setK(k - 1)} disabled={k === 0}>← 上一株</button>
          <span><b>{k + 1}</b> / {rows.length} · {r.light_code} · {r.date}</span>
          <button className="ghost" onClick={() => setK(k + 1)} disabled={k === rows.length - 1}>下一株 →</button>
          <span className="muted small">←/→ 換株 · Esc 關閉</span>
          <button className="ghost lbox-x" onClick={onClose} aria-label="關閉">✕</button>
        </div>
        <div className="edgrid">
          <div><img className="view nocross libbig" src={libImg(r.id, 1000)} alt="" /></div>
          <div className="side">
            <p className="fname">{r.rel_path}</p>
            <table className="mini"><tbody>
              <tr><td style={{ textAlign: 'left' }}>批次</td><td>{r.batch_name}（{r.batch_code}）</td></tr>
              <tr><td style={{ textAlign: 'left' }}>光照</td><td><b>{r.light_code}</b></td></tr>
              <tr><td style={{ textAlign: 'left' }}>拍攝時間</td><td>{r.captured_at}</td></tr>
              <tr><td style={{ textAlign: 'left' }}>株號</td><td>{pno(r.plant_number)}</td></tr>
              <tr><td style={{ textAlign: 'left' }}>影像大小</td><td>{r.width_px} × {r.height_px} px</td></tr>
              <tr><td style={{ textAlign: 'left' }}>影像來源</td><td>{r.color_source === 'composite' ? <><span className="compmark">合成</span> 遮罩＋L630・L540・L450</> : '儀器的 Color.png'}</td></tr>
              <tr><td style={{ textAlign: 'left' }}>學生標的品質</td><td>{QUAL[r.quality_status] ?? r.quality_status}</td></tr>
              <tr><td style={{ textAlign: 'left' }}>遮罩來源</td><td>{r.mask_source}</td></tr>
              <tr><td style={{ textAlign: 'left' }}>NDVI 平均（學生的值）</td><td>{r.ndvi_mean == null ? '—' : r.ndvi_mean.toFixed(3)}</td></tr>
            </tbody></table>
            {r.color_source === 'composite' && <p className="small note">這一筆在來源沒有 Color.png。這張是用學生的 mask.png（決定形狀）加上 L630、L540、L450 三個波段合成的：<b>形狀指標可以照常使用</b>，顏色是近似值，不是校正過的反射率。這類遮罩只圈目標株，常被一條直線切掉一部分，匯入後請看黃框。</p>}
            <p className="small muted">NDVI 是學生資料庫裡的數值（原始 DN，未做反射率校正），只供對照；徒長指標要匯入實驗後才會計算。</p>
            <p className="small muted">主機上的檔案：<code>{path}/dataset/{r.rel_path}</code></p>
            <div className="bigbtns"><a className="btn" href={libImg(r.id, 0)} target="_blank" rel="noreferrer">開啟原始 PNG ↗</a></div>
          </div>
        </div>
      </div>
    </div>
  )
}
