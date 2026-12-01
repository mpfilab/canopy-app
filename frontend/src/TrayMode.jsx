import { useCallback, useEffect, useRef, useState } from 'react'
import { ScatterChart, Scatter, XAxis, YAxis, CartesianGrid, Tooltip, LabelList, ResponsiveContainer, Cell } from 'recharts'
import * as XLSX from 'xlsx'

const COLS = [
  ['id', '株號 ID'], ['area', '面積 Area'], ['hull_area', '凸包 Hull'], ['solidity', 'Solidity'],
  ['spread', '展開度 Spread'], ['perimeter', '周長 Perim.'], ['width', '寬 W'], ['height', '高 H'], ['hue', '色相 Hue'],
  ['edge', '邊緣 Edge'],
]
const fmt = v => (typeof v === 'boolean' ? (v ? '⚠️' : '') : typeof v === 'number' ? (Number.isInteger(v) ? v : v.toFixed(3)) : v ?? '–')

export default function TrayMode() {
  const [file, setFile] = useState(null)
  const [threshold, setThreshold] = useState(115)
  const [minArea, setMinArea] = useState(1500)
  const [merge, setMerge] = useState(15)
  const [leaf, setLeaf] = useState('green')
  const [res, setRes] = useState(null)
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState(null)
  const [over, setOver] = useState(false)
  const inputRef = useRef()

  const run = useCallback(async (f, t, m, mg, lf) => {
    if (!f) return
    setBusy(true); setErr(null)
    const fd = new FormData(); fd.append('file', f); fd.append('threshold', t); fd.append('min_area', m); fd.append('merge_px', mg); fd.append('leaf', lf)
    try {
      const r = await fetch('/api/tray/analyze', { method: 'POST', body: fd })
      if (!r.ok) throw new Error((await r.json()).detail || r.statusText)
      setRes(await r.json())
    } catch (e) { setErr(String(e.message || e)) } finally { setBusy(false) }
  }, [])

  useEffect(() => { run(file, threshold, minArea, merge, leaf) }, [file, leaf]) // eslint-disable-line react-hooks/exhaustive-deps
  const rerun = () => run(file, threshold, minArea, merge, leaf)          // fired on slider release

  const plants = res?.plants ?? []
  const flagged = new Set([...plants].sort((a, b) => a.solidity - b.solidity).slice(0, 3).map(p => p.id))

  const exportXlsx = () => {
    const wb = XLSX.utils.book_new()
    XLSX.utils.book_append_sheet(wb, XLSX.utils.json_to_sheet(plants.map(p => ({ ...p, suspected_elongation: flagged.has(p.id) }))), 'plants')
    const meta = [
      ...Object.entries(res.formulas).map(([k, v]) => ({ item: k, value: v })),
      { item: 'suspected_elongation', value: 'solidity 最低的 3 株 / 3 lowest solidity' },
      ...Object.entries(res.params).map(([k, v]) => ({ item: `param:${k}`, value: String(v) })),
      ...Object.entries(res.diagnostics ?? {}).map(([k, v]) => ({ item: `diag:${k}`, value: String(v) })),
      ...(res.messages ?? []).map(m => ({ item: 'warning', value: m })),
    ]
    XLSX.utils.book_append_sheet(wb, XLSX.utils.json_to_sheet(meta), 'formulas_params')
    XLSX.writeFile(wb, `canopy_${(res.params.filename || 'image').replace(/\.\w+$/, '')}.xlsx`)
  }

  const onDrop = e => { e.preventDefault(); setOver(false); const f = e.dataTransfer.files?.[0]; if (f) setFile(f) }

  return (
    <div>

      <div className="grid">
        <section className="card">
          <h2>1 · 上傳與參數 Upload &amp; parameters</h2>
          <div className={`drop ${over ? 'over' : ''}`} onClick={() => inputRef.current.click()}
               onDragOver={e => { e.preventDefault(); setOver(true) }} onDragLeave={() => setOver(false)} onDrop={onDrop}>
            {file ? `📷 ${file.name}` : '拖放植物上方照到這裡，或點擊選檔 · Drop a top-view photo or click'}
            <input ref={inputRef} type="file" accept="image/*" hidden onChange={e => e.target.files[0] && setFile(e.target.files[0])} />
          </div>
          <div className="ctrl">
            <label>閾值 Threshold <b>{threshold}</b>
              <input type="range" min="95" max="125" value={threshold} onChange={e => setThreshold(+e.target.value)} onPointerUp={rerun} onKeyUp={rerun} /></label>
            <label>最小面積 Min area <b>{minArea}</b> px
              <input type="range" min="0" max="10000" step="100" value={minArea} onChange={e => setMinArea(+e.target.value)} onPointerUp={rerun} onKeyUp={rerun} /></label>
            <label>合併距離 Merge <b>{merge}</b> px
              <input type="range" min="1" max="31" step="2" value={merge} onChange={e => setMerge(+e.target.value)} onPointerUp={rerun} onKeyUp={rerun} /></label>
            <label>葉色 Leaf colour{' '}
              <select value={leaf} onChange={e => setLeaf(e.target.value)}>
                <option value="green">綠葉 Green</option>
                <option value="green_red">綠＋紅銅葉 Green + red/bronze</option>
              </select></label>
            {busy && <span className="busy">分析中 analysing…</span>}
          </div>
          {err && <div className="msg">⚠️ {err}</div>}
          {(res?.messages ?? []).map(m => <div key={m} className="msg">⚠️ {m}</div>)}
          {res?.diagnostics && <p className="diag">遮罩覆蓋 coverage {(res.diagnostics.coverage * 100).toFixed(1)}% · 遮罩中是植株 kept {(res.diagnostics.kept_fraction * 100).toFixed(0)}% · 背景接近閾值 bg near threshold {(res.diagnostics.background_near_threshold * 100).toFixed(0)}%</p>}
          {res && <img className="ov" src={res.overlay} alt="segmentation overlay" />}
        </section>

        <section className="card">
          <h2>2 · 結果 Results</h2>
          <div className="stat">
            <div><small>植株數 Plants</small><b>{res?.n_plants ?? '–'}</b></div>
            <div><small>平均 Solidity</small><b>{plants.length ? (plants.reduce((s, p) => s + p.solidity, 0) / plants.length).toFixed(3) : '–'}</b></div>
            <div><small>疑似徒長 Suspected</small><b style={{ color: 'var(--warn)' }}>{plants.length ? [...flagged].join(', ') : '–'}</b></div>
          </div>

          <h2 style={{ marginTop: 18 }}>面積 × Solidity（紅 = solidity 最低 3 株「疑似徒長」）</h2>
          <ResponsiveContainer width="100%" height={260}>
            <ScatterChart margin={{ top: 10, right: 20, bottom: 30, left: 10 }}>
              <CartesianGrid stroke="#2a3630" />
              <XAxis type="number" dataKey="area" name="面積 Area" stroke="#8fa39a" label={{ value: '面積 Area (px)', position: 'bottom', fill: '#8fa39a' }} />
              <YAxis type="number" dataKey="solidity" name="Solidity" stroke="#8fa39a" domain={[0, 1]} />
              <Tooltip cursor={{ strokeDasharray: '3 3' }} contentStyle={{ background: '#000', border: 0 }} />
              <Scatter data={plants}>
                {plants.map(p => <Cell key={p.id} fill={flagged.has(p.id) ? '#ff6b6b' : '#5fd38d'} />)}
                <LabelList dataKey="id" position="top" fill="#e6efe9" fontSize={11} />
              </Scatter>
            </ScatterChart>
          </ResponsiveContainer>

          <div className="tbl">
            <table>
              <thead><tr>{COLS.map(([k, l]) => (
                <th key={k}>{l}{res?.formulas?.[k] && <span className="tip">ⓘ<span>{res.formulas[k]}</span></span>}</th>))}</tr></thead>
              <tbody>{plants.map(p => (
                <tr key={p.id} className={flagged.has(p.id) ? 'flag' : ''}>{COLS.map(([k]) => <td key={k}>{fmt(p[k])}</td>)}</tr>))}</tbody>
            </table>
          </div>
          <div style={{ marginTop: 12 }}><button disabled={!plants.length} onClick={exportXlsx}>⬇ 下載 Excel Download</button></div>
        </section>
      </div>
    </div>
  )
}
