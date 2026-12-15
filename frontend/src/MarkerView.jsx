import { useEffect, useMemo, useState } from 'react'
import { api, num, SERIES } from './lib.js'
import { keyLabel } from './MarkerTool.jsx'
import { MarkerShapesFigure, SameSizeFigure } from './MarkerFigures.jsx'

// ④ 比較 → 看標記: the markers put on the plants (in the large view, tab "指數圖・標記"), compared by marker name:
// for each name and condition the number of markers, mean and SD of one value; every marker listed below.
const AREA = { area_px: '面積（植株像素）', area_cm2: '面積（cm²）' }

export default function MarkerView({ exp, images, meta, setErr, openLb, openGuide }) {
  const [key, setKey] = useState('')
  const [data, setData] = useState(null)
  const [only, setOnly] = useState('')                // one marker name, '' = all
  useEffect(() => {
    api(`/api/exps/${exp.id}/markers${key ? `?key=${encodeURIComponent(key)}` : ''}`).then(r => {
      setData(r)
      if (!key && r.rows.length) setKey(r.keys.includes('ndvi') ? 'ndvi' : r.keys[0] ?? 'area_px')
    }).catch(e => setErr(e.message))
  }, [exp.id, key]) // eslint-disable-line react-hooks/exhaustive-deps
  const label = k => AREA[k] ?? keyLabel(k, meta)
  const val = r => (key in AREA ? r[key] : r.values?.[key])
  const fmt = v => v == null ? '–' : key.startsWith('refl_') ? `${num(v, 2)}%` : key === 'area_px' ? Math.round(v).toLocaleString() : num(v, 3)
  const rows = useMemo(() => (data?.rows ?? []).filter(r => !only || r.name === only), [data, only])
  const conds = useMemo(() => [...new Set((data?.rows ?? []).map(r => r.condition || '未分組'))].sort(), [data])
  const open = r => {
    const ids = [...new Set(rows.map(x => x.image_id))]
    const byId = Object.fromEntries((images || []).map(i => [i.id, i]))
    openLb(ids.map(id => ({ id, rev: byId[id]?.rev ?? 0, group: byId[id]?.condition || '' })), ids.indexOf(r.image_id), 'map')
  }
  if (!data) return <p className="muted">載入中…</p>
  if (!data.rows.length) return (
    <div className="panel">
      <h4 style={{ marginTop: 0 }}>這個實驗還沒有標記</h4>
      <p>標記是你自己在植株上放的<b>點、圓、方框或手畫外框</b>（例如沿著一片葉子畫一圈）。每個標記會算出裡面屬於這一株的像素的<b>面積</b>、<b>16 個波段的反射率</b>和<b>每個光譜指數</b>。</p>
      <ol className="small" style={{ lineHeight: 1.8 }}>
        <li>到 <b>② 檢查圈選</b>（或這一頁的圖表）點一株，打開大圖。</li>
        <li>選上面的 <b>指數圖・標記</b> 分頁，選工具，在圖上點或拖。</li>
        <li>按「下一株 →」，選 <b>沿用大小</b>，點一下就放一個一樣大的。<b>名稱一樣</b>的標記會在這裡排在一起比較。</li>
      </ol>
      <div className="figrow"><MarkerShapesFigure /><SameSizeFigure /></div>
      <p className="small muted">詳細說明：<a href="#" onClick={e => { e.preventDefault(); openGuide?.('markers') }}>說明 15 · 指數圖的顏色與標記</a></p>
    </div>
  )
  const keys = [...data.keys, 'area_px', ...(data.px_per_cm ? ['area_cm2'] : [])]
  const sum = data.summary.filter(s => !only || s.name === only)
  const all = rows.map(val).filter(v => v != null)
  const lo = Math.min(...all), hi = Math.max(...all), span = hi - lo || 1
  return (
    <div className="panel">
      <div className="ctrl">
        <label>看哪一個數值 <select value={key} onChange={e => setKey(e.target.value)}>
          <optgroup label="光譜指數">{keys.filter(k => !k.startsWith('refl_') && !(k in AREA)).map(k => <option key={k} value={k}>{label(k)}</option>)}</optgroup>
          <optgroup label="單一波段的反射率">{keys.filter(k => k.startsWith('refl_')).map(k => <option key={k} value={k}>{k.slice(5)} nm</option>)}</optgroup>
          <optgroup label="大小">{keys.filter(k => k in AREA).map(k => <option key={k} value={k}>{label(k)}</option>)}</optgroup></select></label>
        <label>哪一個標記 <select value={only} onChange={e => setOnly(e.target.value)}><option value="">全部名稱</option>{data.summary.map(s => <option key={s.name} value={s.name}>{s.name}（{s.n}）</option>)}</select></label>
        <span className="small muted">共 {data.rows.length} 個標記，在 {new Set(data.rows.map(r => r.image_id)).size} 株上。已排除的植株不算進平均。</span>
      </div>
      <h4>每個標記名稱 × 條件：{label(key)}</h4>
      <div className="tablewrap"><table className="mini">
        <thead><tr><th style={{ textAlign: 'left' }}>標記名稱</th><th style={{ textAlign: 'left' }}>形狀與大小</th><th style={{ textAlign: 'left' }}>條件</th><th>標記數</th><th>平均</th><th>SD</th><th style={{ textAlign: 'left', minWidth: 220 }}>每個標記（點）與平均（線）</th></tr></thead>
        <tbody>{sum.flatMap(s => (s.groups.length ? s.groups : [{ condition: '—', n: 0 }]).map((g, j) => {
          const pts = rows.filter(r => r.name === s.name && !r.excluded && (r.condition || '未分組') === g.condition).map(val).filter(v => v != null)
          return <tr key={s.name + g.condition}>
            {j === 0 && <td rowSpan={Math.max(1, s.groups.length)} style={{ textAlign: 'left', verticalAlign: 'top' }}><b>{s.name}</b>{s.kinds.includes('leaf') && <span className="typetag" style={{ marginLeft: 4 }}>葉</span>}</td>}
            {j === 0 && <td rowSpan={Math.max(1, s.groups.length)} style={{ textAlign: 'left', verticalAlign: 'top' }}>
              {s.sizes.length ? s.sizes.join('、') : s.shapes.includes('polygon') ? '手畫外框（每個不一樣大）' : '點（3×3 像素）'}
              {!s.same_size && <><br /><span className="warnc small">⚠ 同一個名稱有 {s.sizes.length} 種大小：面積不同的區域，平均值不一定能直接比。</span></>}</td>}
            <td style={{ textAlign: 'left' }}><span className="swatch" style={{ background: SERIES[conds.indexOf(g.condition) % SERIES.length] }} />{g.condition}</td>
            <td>{g.n}</td><td><b>{fmt(g.mean)}</b></td><td>{g.sd == null ? '–' : fmt(g.sd)}</td>
            <td><svg viewBox="0 0 220 18" width="220" height="18" role="img" aria-label="每個標記的數值">
              <line x1="6" x2="214" y1="9" y2="9" stroke="var(--line)" />
              {pts.map((v, i) => <circle key={i} cx={6 + (v - lo) / span * 208} cy="9" r="3.2" fill={SERIES[conds.indexOf(g.condition) % SERIES.length]} opacity=".75" />)}
              {g.mean != null && <line x1={6 + (g.mean - lo) / span * 208} x2={6 + (g.mean - lo) / span * 208} y1="1" y2="17" stroke="var(--fg, #fff)" strokeWidth="2" />}
            </svg></td></tr>
        }))}</tbody>
      </table></div>
      <p className="small muted">點圖的橫軸從 {fmt(lo)} 到 {fmt(hi)}（目前列出的標記的最小到最大）。這裡只列平均和 SD，<b>不做檢定</b>：標記是人放的，放在哪裡會影響數值；一株上的多個標記也不是獨立的重複。要檢定請以「株」為單位，用 Excel 的 <code>markers</code> 分頁。</p>
      <h4>每一個標記</h4>
      <div className="tablewrap" style={{ maxHeight: 420, overflow: 'auto' }}><table className="mini">
        <thead><tr><th style={{ textAlign: 'left' }}>植株</th><th style={{ textAlign: 'left' }}>條件</th><th style={{ textAlign: 'left' }}>標記</th><th style={{ textAlign: 'left' }}>形狀</th><th>面積 px</th>{data.px_per_cm && <th>cm²</th>}<th>在植株上</th><th>{label(key)}</th><th>SD</th></tr></thead>
        <tbody>{rows.map(r => <tr key={r.image_id + r.marker_id} className={r.excluded ? 'dim' : ''} style={{ cursor: 'pointer' }} title="點一下打開這一株的標記" onClick={() => open(r)}>
          <td style={{ textAlign: 'left' }}>{r.filename}{r.excluded ? '（已排除）' : ''}</td><td style={{ textAlign: 'left' }}>{r.condition || '未分組'}</td>
          <td style={{ textAlign: 'left' }}><b>{r.name}</b>{r.kind === 'leaf' ? ' 🍃' : ''}</td>
          <td style={{ textAlign: 'left' }}>{r.shape === 'circle' ? `圓 r=${r.r}` : r.shape === 'rect' ? `方框 ${r.w}×${r.h}` : r.shape === 'point' ? '點' : `外框 ${r.n_points} 角`}</td>
          <td>{r.area_px.toLocaleString()}</td>{data.px_per_cm && <td>{num(r.area_cm2, 2)}</td>}<td>{Math.round(r.cover * 100)}%</td>
          <td><b>{fmt(val(r))}</b></td><td>{key in AREA ? '–' : fmt(r.sd?.[key])}</td></tr>)}</tbody>
      </table></div>
    </div>
  )
}
