import { useEffect, useMemo, useRef, useState } from 'react'
import BoxPlot from './BoxPlot.jsx'
import { api, num, pfmt, imgUrl } from './lib.js'
import { StepIntro, PlantStrip } from './ui.jsx'
import Lightbox from './Lightbox.jsx'
import MarkerView from './MarkerView.jsx'
import GrowthView from './GrowthView.jsx'
import SpectrumView from './SpectrumView.jsx'
import IndexManager from './IndexManager.jsx'

const SHEETS = [
  ['markers', '有放標記的實驗才有：每個標記一列（哪一株、名稱、形狀與大小、面積、各波段反射率與各指數的平均和 SD）'],
  ['README', '注意事項（統計限制、單位、未納入的照片數）'],
  ['per_plant', '每株一列：條件、批次／日期／光照／株號、所有數值（有波段照片時含各波段反射率與光譜指數）、是否超出畫面、人工修改次數；在「⑤ 採收與資料包」填了定植日、匯入採收表後，再多日齡 day、採收數值 harvest_… 和評級 grade'],
  ['per_condition', '每個條件 × 每個數值：n、平均、SD、SE、Δ%、Dunnett p'],
  ['per_treatment_date', '每個批次 × 處理 × 日期的 n、平均、SD（生長曲線的數字；有處理和日期的植株才有）'],
  ['per_plant_change', '每一株從第一個日期到最後一個日期的數值與變化量'],
  ['omnibus_tests', '每個數值的 ANOVA 表、前提檢查與 Kruskal–Wallis'], ['tukey_pairs', '每兩個條件的 Tukey HSD（兩兩比較）'],
  ['how_measured', '每個數值怎麼量（和 app 說明頁同一份）'],
  ['segmentation', '電腦怎麼找植株、黃框規則、參數'],
  ['parameters / image_parameters', '實驗設定、軟體版本、每張用的參數'],
  ['manual_edits', '每一次人工點擊與修改'],
  ['skipped', '沒有納入分析的照片和原因'],
]

export default function StepCompare({ exp, images, conditions, meta, patchExp, scaleStatus, spectralKeys = [], spectralStale = 0, traitsOld = 0, reload, openImage, openGuide, openScale, setErr }) {
  // which dates / lights / batches each condition holds (from the folder naming), for the quick filter
  const condMeta = useMemo(() => {
    const m = {}
    for (const i of images || []) {
      if (!i.condition || i.excluded) continue
      const c = (m[i.condition] = m[i.condition] || { date: new Set(), light: new Set(), batch: new Set() })
      for (const k of ['date', 'light', 'batch']) if (i.meta?.[k]) c[k].add(i.meta[k])
    }
    return m
  }, [images])
  const dims = useMemo(() => Object.fromEntries(['date', 'light', 'batch'].map(k =>
    [k, [...new Set(Object.values(condMeta).flatMap(c => [...c[k]]))].sort()])), [condMeta])
  // photos that carry treatment + date on several dates: the page asks what to compare (treatments / time / plants)
  const byDate = dims.date.length > 1 && (images || []).some(i => !i.excluded && i.meta?.light && i.meta?.date)
  const [mode, setMode] = useState('treat')            // 'treat' | 'time' | 'plant' | 'spec'
  const hasSpec = spectralKeys.some(k => k.startsWith('refl_'))
  const [idx, setIdx] = useState(null)                // the index formulas in use (names, formulas, bands): labels and explanations
  const [showIdx, setShowIdx] = useState(false)
  const [busy, setBusy] = useState('')
  const [tick, setTick] = useState(0)                 // raised after a plant was left out or put back: the numbers are fetched again
  const loadIdx = () => api('/api/indices').then(r => setIdx(Object.fromEntries(r.rows.map(x => [x.key, x])))).catch(() => {})
  useEffect(() => { if (hasSpec) loadIdx() }, [hasSpec])
  const recompute = async () => {
    setBusy('用新的公式重新計算…')
    try { await api(`/api/exps/${exp.id}/spectral/recompute`, { method: 'POST' }); await reload?.(); setTick(t => t + 1) } catch (e) { setErr(e.message) }
    setBusy('')
  }
  const setOut = async (im, out) => {
    try { await api(`/api/exps/${exp.id}/batch`, { method: 'POST', body: JSON.stringify({ ids: [im.id], action: out ? 'exclude' : 'include' }) }); await reload?.(); setTick(t => t + 1) } catch (e) { setErr(e.message) }
  }
  const [quick, setQuick] = useState(() => ({ date: byDate ? dims.date[dims.date.length - 1] : '', light: '', batch: '' }))
  const matchQuick = (c, q) => ['date', 'light', 'batch'].every(k => !q[k] || condMeta[c]?.[k].has(q[k]))
  const showQuick = conditions.length > 1 && (dims.date.length > 1 || dims.batch.length > 1)
  // many conditions (several dates imported at once): start with the first date only, so the plot stays readable
  const [chosen, setChosen] = useState(() => {
    if (byDate) {
      const lastDay = conditions.filter(c => condMeta[c]?.date.has(dims.date[dims.date.length - 1]))
      if (lastDay.length) return lastDay
    }
    if (conditions.length > 24 && dims.date.length > 1) {
      const first = conditions.filter(c => condMeta[c]?.date.has(dims.date[0]))
      if (first.length) return first
    }
    return conditions
  })
  const pickQuick = (k, v) => { const q = { ...quick, [k]: v }; setQuick(q); setChosen(conditions.filter(c => matchQuick(c, q))) }
  const [trait, setTrait] = useState('solidity')
  const [inclUnrev, setInclUnrev] = useState(true)
  const [ev, setEv] = useState(null)
  const [hover, setHover] = useState(null)
  const [lb, setLb] = useState(null)
  const [showPlants, setShowPlants] = useState(true)
  const known = useRef(conditions)               // keep the user's ticks; only tick conditions that are new
  useEffect(() => {
    const added = conditions.filter(c => !known.current.includes(c)); known.current = conditions
    setChosen(ch => conditions.filter(c => ch.includes(c) || added.includes(c)))
  }, [conditions])
  // the control is a treatment: on another date it is the condition with the same treatment
  const lightOf = c => (condMeta[c]?.light.size === 1 ? [...condMeta[c].light][0] : '')
  const ctlLight = exp.control_light || (exp.control ? lightOf(exp.control) : '')
  const control = exp.control && chosen.includes(exp.control) ? exp.control : (ctlLight && chosen.find(c => lightOf(c) === ctlLight)) || ''
  const traits = [...(meta?.compare_traits ?? ['solidity']), ...(exp.px_per_cm ? ['area_cm2', 'hull_area_cm2', 'perimeter_cm', 'width_cm', 'height_cm', 'longest_path_cm', 'ellipse_major_cm', 'ellipse_minor_cm'] : [])]
  const baseTrait = trait.replace(/_cm2?$/, '')
  const isSpec = spectralKeys.includes(trait)
  const labelOf = t => meta?.labels?.[t.replace(/_cm2?$/, '')] ?? idx?.[t]?.name ?? meta?.spectral?.labels?.[t] ?? t
  const specIdx = spectralKeys.filter(k => !k.startsWith('refl_')), specBands = spectralKeys.filter(k => k.startsWith('refl_'))
  useEffect(() => { if (!exp.px_per_cm && /_cm2?$/.test(trait)) setTrait(trait.replace(/_cm2?$/, '')) }, [exp.px_per_cm, trait])
  const ix = idx?.[trait]
  const typeNote = exp.plant_type && exp.plant_type !== meta?.plant_types?.default ? meta?.plant_types?.notes?.[exp.plant_type]?.[baseTrait] : null
  const typeName = meta?.plant_types?.types?.find(t => t.key === exp.plant_type)?.zh
  const doc0 = meta?.trait_docs?.[baseTrait]
  const doc = (doc0 ? { ...doc0, ...(typeNote || {}) } : null) ?? (ix ? { meaning: ix.meaning || '（沒有填說明）', how: '每個像素先用反射率（0–1）算出指數，再對這一株的像素取平均。',
    formula: `${ix.formula}  （${ix.source || '自訂'}）${Object.entries(ix.uses || {}).some(([w, b]) => +w !== b) ? '  實際用的波段：' + Object.entries(ix.uses).filter(([w, b]) => +w !== b).map(([w, b]) => `R${w}→${b} nm`).join('、') : ''}`,
    caveat: ix.note || '—' } : meta?.spectral?.docs?.[trait])

  useEffect(() => {
    if (!chosen.length) { setEv(null); return }
    const q = new URLSearchParams({ trait, conditions: chosen.join(','), control, include_unreviewed: inclUnrev })
    const t = setTimeout(() => api(`/api/exps/${exp.id}/evaluate?${q}`).then(setEv).catch(e => setErr(e.message)), 150)
    return () => clearTimeout(t)
  }, [trait, chosen, control, inclUnrev, exp.id, setErr, tick])
  const revOf = Object.fromEntries((images || []).map(i => [i.id, i.rev]))
  const outPlants = (images || []).filter(i => i.excluded && i.condition && chosen.includes(i.condition))
    .map(i => ({ id: i.id, rev: i.rev, label: short(i.relpath || i.filename), title: i.relpath || i.filename, sub: i.condition }))
  const fmtV = v => num(v, trait === 'solidity' || trait === 'spread' || trait === 'eccentricity' ? 3 : /^(lab_|saturation)/.test(trait) ? 2 : isSpec ? (trait.startsWith('refl_') ? 2 : 3) : /_cm2?$/.test(trait) ? 2 : 1)
  const sortedItems = c => (ev?.points || []).filter(p => p.condition === c).sort((a, b) => a.value - b.value)
    .map(p => ({ id: p.id, rev: revOf[p.id], label: short(p.path || p.filename), title: p.path || p.filename, group: `${c} · 依${labelOf(trait)}由小到大`,
      sub: fmtV(p.value), flagged: p.flagged, lowerBound: p.lower_bound }))
  const openPoint = p => { const items = sortedItems(p.condition); setLb({ items, start: Math.max(0, items.findIndex(i => i.id === p.id)) }) }
  const xlsx = `/api/exps/${exp.id}/export.xlsx?${new URLSearchParams({ conditions: chosen.join(','), control, include_unreviewed: inclUnrev })}`

  return (
    <section className="card">
      <StepIntro title="④ 比較與匯出 Compare & export"
        purpose="把植株放在一起比：同一天比不同處理、看每個處理隨時間的變化、或看同一個處理裡每一株的差異。最後下載 Excel。"
        steps={[
          <>選 <b>對照組</b>：其他條件都會和它比較（例如一般白光）。不選的話只顯示平均，不做檢定。</>,
          <>選要看的 <b>指標</b>，下方會說明它代表什麼、怎麼量的。</>,
          <>看圖和表，再按 <b>下載 Excel</b>（所有指標都會在裡面，不只目前這一個）。</>,
        ]} />

      <div className="modesw">
        <span className="small muted">要比什麼？</span>
        <div className="seg">
          <button className={mode === 'treat' ? 'on' : ''} onClick={() => setMode('treat')}>比處理<small>同一天，不同處理</small></button>
          {byDate && <button className={mode === 'time' ? 'on' : ''} onClick={() => setMode('time')}>比時間<small>每個處理的生長曲線</small></button>}
          {byDate && <button className={mode === 'plant' ? 'on' : ''} onClick={() => setMode('plant')}>比植株<small>同一個處理，每一株</small></button>}
          {hasSpec && <button className={mode === 'spec' ? 'on' : ''} onClick={() => setMode('spec')}>看光譜<small>每個處理的反射率曲線</small></button>}
          <button className={mode === 'mark' ? 'on' : ''} onClick={() => setMode('mark')}>看標記<small>你在植株上圈的區域、葉片</small></button>
        </div>
      </div>
      {byDate && mode === 'treat' && <div className="chips daypick">
        <span className="small muted">看哪一天：</span>
        {dims.date.map(d => <button key={d} className={`chip ${quick.date === d ? 'on' : ''}`} onClick={() => pickQuick('date', d)}>{d.replace(/-/g, '').slice(-4)}</button>)}
        <button className={`chip ${quick.date === '' ? 'on' : ''}`} onClick={() => pickQuick('date', '')}>全部日期</button>
      </div>}

      {traitsOld > 0 && <div className="panel warn"><p style={{ margin: 0 }}>有 <b>{traitsOld}</b> 株是舊版量的，還沒有新增的數值（最長跨距、橢圓長短軸、離心率、L*a*b*、飽和度）。
        <button style={{ marginLeft: 10 }} disabled={!!busy} onClick={async () => { setBusy('補算中…'); try { await api(`/api/exps/${exp.id}/traits/upgrade`, { method: 'POST' }); await reload?.(); setTick(t => t + 1) } catch (e) { setErr(e.message) } setBusy('') }}>{busy || '補算（用原本的圈選，不重新找植株）'}</button></p></div>}
      {spectralStale > 0 && <div className="panel warn"><p style={{ margin: 0 }}>指數公式改過了：有 <b>{spectralStale}</b> 株的光譜指數還是用舊公式算的。
        <button style={{ marginLeft: 10 }} onClick={recompute} disabled={!!busy}>{busy || '用新公式重新計算'}</button></p></div>}
      {showIdx && <IndexManager onClose={changed => { setShowIdx(false); if (changed) { loadIdx(); recompute() } }} />}
      {mode === 'spec' && <SpectrumView key={tick} exp={exp} inclUnrev={inclUnrev} setInclUnrev={setInclUnrev} setErr={setErr} openGuide={openGuide} />}
      {mode === 'mark' && <MarkerView key={`m${tick}${lb ? 0 : 1}`} exp={exp} images={images} meta={meta} setErr={setErr} openGuide={openGuide}
        openLb={(items, start, tab) => setLb({ items, start, tab })} />}
      {mode !== 'spec' && mode !== 'mark' && <div className={`settings3 ${mode !== 'treat' ? 'two' : ''}`}>
        {mode === 'treat' && <div className="setbox">
          <h4>1 · 對照組</h4>
          <select value={control} onChange={e => patchExp({ control: e.target.value, control_light: lightOf(e.target.value) })}>
            <option value="">（不選：不做檢定）</option>{(byDate ? chosen : conditions).map(c => <option key={c}>{c}</option>)}</select>
          <p className="small muted">每個條件都用 Dunnett 檢定和它比。{byDate ? '換日期時會自動換成同一個處理。' : ''}</p>
        </div>}
        <div className="setbox">
          <h4>{mode === 'treat' ? '2 · ' : ''}指標</h4>
          <select value={trait} onChange={e => setTrait(e.target.value)}>
            {spectralKeys.length ? <optgroup label="形狀與顏色">{traits.map(t => <option key={t} value={t}>{labelOf(t)}{/_cm2?$/.test(t) ? `（${t.endsWith('2') ? 'cm²' : 'cm'}）` : ''}</option>)}</optgroup>
              : traits.map(t => <option key={t} value={t}>{labelOf(t)}{/_cm2?$/.test(t) ? `（${t.endsWith('2') ? 'cm²' : 'cm'}）` : ''}</option>)}
            {specIdx.length > 0 && <optgroup label="光譜指數（PlantCV 定義，可修改）">{specIdx.map(t => <option key={t} value={t}>{labelOf(t)}</option>)}</optgroup>}
            {specBands.length > 0 && <optgroup label="各波段反射率 (%)">{specBands.map(t => <option key={t} value={t}>{labelOf(t)}</option>)}</optgroup>}</select>
          {doc && <div className="tdoc">
            {typeNote && <p className="small"><span className="typetag">{typeName}</span> 這個實驗的植物類型是{typeName}：下面「代表什麼」「注意」是這種植物的解讀，和萵苣不一樣。</p>}
            <p><span className="k">代表什麼</span>{doc.meaning}</p>
            <p><span className="k">怎麼量</span>{doc.how}</p>
            {isSpec && <p><span className="k">公式</span>{doc.formula}</p>}
            <p><span className="k">注意</span>{doc.caveat}</p>
            <a href="#" onClick={e => { e.preventDefault(); openGuide(isSpec ? 'spectral' : typeNote ? 'types' : 'traits') }}>{isSpec ? '光譜怎麼算 →' : '看圖解 →'}</a>
          </div>}
          {hasSpec && <div className="ctrl" style={{ marginBottom: 0 }}><button className="ghost small" onClick={() => setShowIdx(true)}>✎ 指數公式（新增／修改／刪除）</button></div>}
          {!hasSpec && images.some(i => /colou?r/i.test(i.filename || '')) && <p className="small muted" style={{ margin: '8px 0 0' }}>選單裡沒有<b>光譜指數</b>和<b>各波段反射率</b>：這個實驗的植株只有彩色照片，沒有波段照片（<code>…__L630.png</code>）。
            到「① 照片來源」的整張切株，把儀器的整個資料夾（含波段照片）再放一次就會補上，已經切好的植株不用重切。<a href="#" onClick={e => { e.preventDefault(); openGuide('spectral') }}>反射光譜怎麼來 →</a></p>}
        </div>
        <div className="setbox">
          <h4>{mode === 'treat' ? '3 · 要比較的條件' : '納入哪些照片'}</h4>
          {mode === 'treat' && <>
          {showQuick && <div className="quick">
            <span className="small"><b>快速選擇</b>（一次只比某一天、某一種光照或某一批）</span>
            <div className="ctrl">
              {dims.batch.length > 1 && <label className="small">批次 <select value={quick.batch} onChange={e => pickQuick('batch', e.target.value)}>
                <option value="">全部</option>{dims.batch.map(v => <option key={v}>{v}</option>)}</select></label>}
              {dims.date.length > 1 && <label className="small">日期 <select value={quick.date} onChange={e => pickQuick('date', e.target.value)}>
                <option value="">全部</option>{dims.date.map(v => <option key={v} value={v}>{v.replace(/-/g, '').slice(-4)}</option>)}</select></label>}
              {dims.light.length > 1 && <label className="small">光照 <select value={quick.light} onChange={e => pickQuick('light', e.target.value)}>
                <option value="">全部</option>{dims.light.map(v => <option key={v}>{v}</option>)}</select></label>}
              <span className="small muted">目前勾了 {chosen.length} / {conditions.length} 個</span>
            </div>
          </div>}
          <div className="chips">{conditions.map(c => <label key={c} className="chk"><input type="checkbox" checked={chosen.includes(c)}
            onChange={e => setChosen(e.target.checked ? conditions.filter(x => x === c || chosen.includes(x)) : chosen.filter(x => x !== c))} /> {c}</label>)}</div>
          <div className="ctrl"><button className="ghost" onClick={() => setChosen(conditions)}>全選</button><button className="ghost" onClick={() => setChosen([])}>全不選</button></div>
          </>}
          <label className="chk"><input type="checkbox" checked={inclUnrev} onChange={e => setInclUnrev(e.target.checked)} /> 納入還沒確認的黃框照片</label>
          <ScaleBox exp={exp} status={scaleStatus} patchExp={patchExp} openGuide={openGuide} openScale={openScale} />
        </div>
      </div>}

      {(mode === 'time' || mode === 'plant') && <GrowthView exp={exp} mode={mode} trait={trait} label={labelOf(trait)} fmtV={fmtV} inclUnrev={inclUnrev}
        patchExp={patchExp} setErr={setErr} openLb={(items, start) => setLb({ items, start })} />}
      {mode === 'treat' && !chosen.length && <p className="muted">請至少勾一個條件。</p>}
      {mode === 'treat' && ev && chosen.length > 0 && <>
        <div className="plotwrap">
          <BoxPlot points={ev.points} order={ev.rows.map(r => r.condition)} control={control} label={labelOf(trait)}
            onPick={openPoint} onHover={setHover} active={hover?.id} letters={Object.fromEntries(ev.rows.map(r => [r.condition, r.letters]))} />
          {hover && <div className="hovercard"><img src={imgUrl(exp.id, hover.id, 'crop.jpg', revOf[hover.id])} alt="" />
            <div><b>{hover.condition}</b> · {fmtV(hover.value)}</div><div className="muted">{short(hover.path || hover.filename)}</div></div>}
        </div>
        <p className="legendline small">每個點 = 一株（滑過去看圈選的植株，點一下看大圖）· 箱子 = 中間 50% 的植株，粗線 = 中位數 · 空心點 = 還沒確認的黃框 · 橘邊 = 超出畫面，數值偏小 · 虛線 = 對照組平均{ev.rows.some(r => r.letters) ? ' · 黃色字母 = 分群（有共同字母的條件之間沒有顯著差異）' : ''}</p>
        <div className="tbl"><table>
          <thead><tr><th style={{ textAlign: 'left' }}>條件</th><th>n（株）</th><th>平均</th><th>SD</th><th>和對照差多少</th>
            <th>Dunnett p<span className="tip">ⓘ<span>{ev.tests?.dunnett}；p &lt; 0.05 以藍字標示</span></span></th>
            <th>分群<span className="tip">ⓘ<span>{ev.tests?.letters}</span></span></th></tr></thead>
          <tbody>{ev.rows.map(r => <tr key={r.condition} className={r.p_dunnett != null && r.p_dunnett < 0.05 ? 'hit' : ''}>
            <td style={{ textAlign: 'left' }}>{r.condition}{r.is_control ? ' ★ 對照' : ''}</td><td>{r.n}</td><td>{num(r.mean)}</td><td>{num(r.sd)}</td>
            <td>{r.is_control ? '—' : r.diff_pct == null ? '–' : `${r.diff_pct > 0 ? '+' : ''}${r.diff_pct.toFixed(1)}%`}</td><td>{r.is_control ? '—' : pfmt(r.p_dunnett)}</td><td className="warnc"><b>{r.letters ?? '–'}</b></td></tr>)}</tbody>
        </table></div>
        {ev.omnibus?.dunnett_skipped && <p className="small warnc">{ev.omnibus.dunnett_skipped}</p>}
        {ev.composite_note && <p className="small warnc">{ev.composite_note}</p>}
        <p className="small">圖中還沒確認的 {ev.n_unreviewed} 株 · 超出畫面 {ev.n_lower_bound} 株</p>
        <Anova ev={ev} />
        <div className="ch2">
          <h3>各條件的植株（依{labelOf(trait)}由小到大）</h3>
          <label className="chk small"><input type="checkbox" checked={showPlants} onChange={e => setShowPlants(e.target.checked)} /> 顯示圈選的植株</label>
          <span className="muted small">縮圖裁到植株本身、放大成一樣大，用來看形狀；大小請看下方數字。點一下看大圖；滑到縮圖上按「✕ 不算」可以直接把那一株拿掉。</span>
        </div>
        {showPlants && ev.rows.map(r => <div key={r.condition} className="condblock">
          <div className="ch"><b>{r.condition}{r.is_control ? ' ★ 對照' : ''}</b><span>n = {r.n}</span><span>平均 {fmtV(r.mean)}</span>
            {r.diff_pct != null && !r.is_control && <span>{r.diff_pct > 0 ? '+' : ''}{r.diff_pct.toFixed(1)}% vs 對照</span>}
            {r.p_dunnett != null && <span className={r.p_dunnett < 0.05 ? 'hitc' : 'muted'}>p = {pfmt(r.p_dunnett)}</span>}</div>
          <PlantStrip eid={exp.id} imgs={sortedItems(r.condition)} onOpen={k => setLb({ items: sortedItems(r.condition), start: k })} onExclude={im => setOut(im, true)} />
        </div>)}
        {showPlants && outPlants.length > 0 && <div className="condblock outblock">
          <div className="ch"><b>不算的植株</b><span>{outPlants.length} 株</span><span className="muted small">這些植株不在上面的比較和 Excel 的統計裡（Excel 的 skipped 分頁會列出）。按「↩ 放回」重新算進去。</span></div>
          <PlantStrip eid={exp.id} imgs={outPlants} onOpen={k => openImage?.(outPlants[k].id)} onRestore={im => setOut(im, false)} />
        </div>}

        {ev.skipped.length > 0 && <details><summary className="small">沒有納入的照片 {ev.skipped.length} 張（為什麼？）</summary>
          <ul className="small">{ev.skipped.slice(0, 60).map(s => <li key={s.id}>{s.filename}：{REASON[s.reason] ?? s.reason}</li>)}</ul></details>}
        <div className="note">⚠️ {ev.note}</div>
      </>}

      <div className="panel">
        <div className="ctrl"><a className="btn primary" href={xlsx}>⬇ 下載 Excel</a>
          <span className="small muted">{mode === 'treat' ? '依目前勾選的條件與對照組，所有指標都會輸出。' : '依「比處理」目前勾選的條件輸出，所有指標都在裡面；每個處理每天的平均在 per_treatment_date，每一株的變化在 per_plant_change。'}</span></div>
        <details><summary className="small">Excel 裡有哪些分頁</summary>
          <table className="mini"><tbody>{SHEETS.map(([s, d]) => <tr key={s}><td style={{ textAlign: 'left' }}><code>{s}</code></td><td style={{ textAlign: 'left' }}>{d}</td></tr>)}</tbody></table></details>
      </div>
      {lb && <Lightbox eid={exp.id} items={lb.items} start={lb.start} startTab={lb.tab} meta={meta} highlight={baseTrait}
        onClose={() => setLb(null)} onEdit={id => { setLb(null); openImage(id) }} />}
    </section>
  )
}
const short = p => p.split('/').slice(-2).join('/')

// Which scale the experiment uses: a calibration profile (比例尺 page), a number typed by hand, or none.
function ScaleBox({ exp, status, patchExp, openGuide, openScale }) {
  const [calibs, setCalibs] = useState([])
  const [manual, setManual] = useState(false)
  useEffect(() => { api('/api/calibs').then(d => setCalibs(d.calibs.filter(c => c.px_per_cm))).catch(() => {}) }, [exp.id])
  const sc = exp.scale
  const fromCalib = sc?.source === 'calibration'
  const value = fromCalib ? sc.calibration_id : (manual || exp.px_per_cm) ? 'manual' : ''
  const choose = v => {
    if (v === 'manual') { setManual(true); return }
    setManual(false)
    if (v === '') { if (exp.px_per_cm) patchExp({ px_per_cm: null }) } else patchExp({ calibration_id: v })
  }
  return (
    <div className="scalebox">
      <label className="small"><b>比例尺</b>{' '}
        <select value={value} onChange={e => choose(e.target.value)}>
          <option value="">未設定（只有像素）</option>
          {calibs.map(c => <option key={c.id} value={c.id}>{c.name}（{num(c.px_per_cm, 2)} px/cm）</option>)}
          {fromCalib && !calibs.some(c => c.id === sc.calibration_id) && <option value={sc.calibration_id}>{sc.name}（{num(sc.px_per_cm, 2)} px/cm，校正檔已刪除）</option>}
          <option value="manual">手動輸入數值…</option>
        </select></label>
      {value === 'manual' && <label className="small"> <input className="txt num" type="number" step="0.01" min="0" key={exp.id + String(exp.px_per_cm)}
        defaultValue={exp.px_per_cm ?? ''} placeholder="px/cm" autoFocus={manual && !exp.px_per_cm}
        onKeyDown={e => e.key === 'Enter' && e.target.blur()}
        onBlur={e => { const v = e.target.value === '' ? null : +e.target.value; if (v !== exp.px_per_cm) patchExp({ px_per_cm: v }); if (v == null) setManual(false) }} /> px/cm</label>}
      <p className="small muted">{exp.px_per_cm
        ? <>目前 <b>{num(exp.px_per_cm, 2)} px/cm</b>：指標多了 cm、cm² 的選項，Excel 也會有。{fromCalib && sc.spread_pct != null && <> 校正時各段相差 {sc.spread_pct}%。</>}</>
        : '沒有比例尺時，數值都是像素。'}{' '}
        <a href="#" onClick={e => { e.preventDefault(); openScale() }}>用有尺的照片校正 →</a> · <a href="#" onClick={e => { e.preventDefault(); openGuide('scale') }}>說明</a></p>
      {status?.state === 'changed' && <p className="small warnc">這個校正檔後來重新量過（現在 {status.px_per_cm ?? '沒有數值'} px/cm），這個實驗還在用 {exp.px_per_cm}。
        {status.px_per_cm && <> <button className="ghost" style={{ padding: '2px 10px' }} onClick={() => patchExp({ calibration_id: sc.calibration_id })}>改用新的數值</button></>}</p>}
      {status?.state === 'deleted' && <p className="small muted">這個校正檔已經刪除，實驗保留當時的數值。</p>}
    </div>
  )
}
const REASON = { excluded: '被排除', 'no condition': '還沒分組', 'condition not selected': '條件沒有勾選', 'no plant / error': '沒找到植株或錯誤', 'flagged, not reviewed': '黃框還沒確認（你取消了「納入」）' }


// One-way ANOVA across the chosen conditions: table, effect size, assumption checks, all pairs (Tukey HSD).
function Anova({ ev }) {
  const o = ev.omnibus || {}, a = o.anova
  if (!a || a.error || a.F == null) return <p className="small muted">所有條件一起比（ANOVA）：需要至少兩個條件、每個至少 2 株，而且數值不能全部相同。</p>
  const tk = o.tukey, names = ev.rows.filter(r => r.letters != null).map(r => r.condition)
  const pOf = {}
  for (const q of tk?.pairs ?? []) { pOf[q.a + '|' + q.b] = q; pOf[q.b + '|' + q.a] = q }
  const sig = (tk?.pairs ?? []).filter(q => q.significant)
  const bad = [o.levene?.p != null && o.levene.p < 0.05 && '各條件的變異數不齊（Levene p < 0.05）', o.shapiro?.p != null && o.shapiro.p < 0.05 && '殘差偏離常態（Shapiro–Wilk p < 0.05）'].filter(Boolean)
  return (
    <div className="panel anova">
      <h3>所有條件一起比：單因子 ANOVA（組間）<span className="tip">ⓘ<span>{ev.tests?.anova}</span></span></h3>
      <p>{a.p < 0.05
        ? <><b className="hitc">條件之間有顯著差異</b>（F({a.df_between}, {a.df_within}) = {num(a.F, 2)}，p {a.p < 0.001 ? '< 0.001' : '= ' + pfmt(a.p)}）：至少有兩個條件的平均不同。哪些不同，看下面的兩兩比較或表格的「分群」字母。</>
        : <>條件之間<b>沒有顯著差異</b>（F({a.df_between}, {a.df_within}) = {num(a.F, 2)}，p = {pfmt(a.p)}）。這不代表各條件相同，只是這些植株看不出差別。</>}
        {' '}效果量 η² = {num(a.eta2, 3)}<span className="tip">ⓘ<span>{ev.tests?.eta2}</span></span>：條件之間的差異佔全部變異的 {(a.eta2 * 100).toFixed(0)}%。</p>
      <table className="mini">
        <thead><tr><th style={{ textAlign: 'left' }}>變異來源</th><th>平方和 SS</th><th>自由度 df</th><th>均方 MS</th><th>F</th><th>p</th></tr></thead>
        <tbody>
          <tr><td style={{ textAlign: 'left' }}>條件之間（組間）</td><td>{num(a.ss_between)}</td><td>{a.df_between}</td><td>{num(a.ms_between)}</td><td>{num(a.F, 2)}</td><td className={a.p < 0.05 ? 'hitc' : ''}>{pfmt(a.p)}</td></tr>
          <tr><td style={{ textAlign: 'left' }}>條件之內（組內，誤差）</td><td>{num(a.ss_within)}</td><td>{a.df_within}</td><td>{num(a.ms_within)}</td><td /><td /></tr>
          <tr><td style={{ textAlign: 'left' }}>全部</td><td>{num(a.ss_between + a.ss_within)}</td><td>{a.df_between + a.df_within}</td><td /><td /><td /></tr>
        </tbody>
      </table>
      <p className="small">{a.n_groups} 個條件、共 {a.n} 株（不到 2 株的條件不列入）。
        前提檢查：變異數是否相近 Levene p = {pfmt(o.levene?.p)}<span className="tip">ⓘ<span>{ev.tests?.levene}</span></span>；
        殘差是否常態 Shapiro–Wilk p = {pfmt(o.shapiro?.p)}<span className="tip">ⓘ<span>{ev.tests?.shapiro}</span></span>；
        不假設常態的 Kruskal–Wallis p = {pfmt(o.kruskal?.p)}。</p>
      {tk?.pairs && a.p < 0.05 && tk.n_significant === 0 && <p className="small warnc">ANOVA 顯著，但兩兩比較沒有任何一對達到顯著：整體看得出條件之間有差，卻不足以指出是哪兩個條件不同（p 接近 0.05 時常見）。報告時兩個結果都要寫。</p>}
      {tk?.pairs && a.p >= 0.05 && tk.n_significant > 0 && <p className="small warnc">ANOVA 不顯著，但兩兩比較有 {tk.n_significant} 對達到顯著：兩種檢定問的問題不同，結果在邊緣。報告時兩個結果都要寫，不要只挑顯著的那個。</p>}
      {bad.length > 0 && <p className="small warnc">⚠ {bad.join('；')}：ANOVA 和 Tukey 的 p 值較不可靠，請以 Kruskal–Wallis 為準，或把這一點寫進報告。</p>}
      <p className="small muted">{ev.note}</p>
      {o.tukey_skipped && <p className="small warnc">{o.tukey_skipped}</p>}
      {tk?.error && <p className="small warnc">兩兩比較沒有算出來：{tk.error}</p>}
      {tk?.pairs && <details className="rx" open={names.length <= 8 || undefined}>
        <summary>兩兩比較（Tukey HSD）：{tk.n_pairs} 對裡有 {tk.n_significant} 對顯著不同<span className="tip">ⓘ<span>{ev.tests?.tukey}</span></span></summary>
        {names.length <= 14
          ? <div className="tbl"><table className="mini pmat">
            <thead><tr><th />{names.slice(0, -1).map(n => <th key={n}>{n}</th>)}</tr></thead>
            <tbody>{names.slice(1).map((r, i) => <tr key={r}><th style={{ textAlign: 'left' }}>{r}</th>
              {names.slice(0, -1).map((c, j) => { const q = j <= i ? pOf[r + '|' + c] : null
                return <td key={c} className={q?.significant ? 'hitc' : 'muted'} title={q ? `${q.a} − ${q.b} = ${num(q.diff)}，95% CI ${num(q.ci_low)} ～ ${num(q.ci_high)}` : ''}>{q ? pfmt(q.p) : ''}</td> })}</tr>)}</tbody>
          </table></div>
          : <p className="small">條件太多，只列出顯著不同的 {Math.min(sig.length, 80)} 對{sig.length > 80 ? '（前 80 對；全部在 Excel 的 tukey_pairs 分頁）' : ''}：
            {sig.slice(0, 80).map(q => `${q.a} vs ${q.b}（p ${q.p < 0.001 ? '< 0.001' : '= ' + pfmt(q.p)}）`).join('；') || '沒有'}</p>}
        <p className="small muted">表中是校正後的 p 值，藍字 = p &lt; 0.05；滑鼠移到格子上看平均差和 95% 信賴區間。全部的數字在 Excel 的 tukey_pairs 分頁。</p>
      </details>}
    </div>
  )
}
