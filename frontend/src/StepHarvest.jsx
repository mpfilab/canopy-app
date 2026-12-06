import { useCallback, useEffect, useRef, useState } from 'react'
import { api, num, shortDate } from './lib.js'
import { StepIntro } from './ui.jsx'
import LightGrid from './LightGrid.jsx'

// Step 5: what became of every plant (harvest record + the lab's grade), how old it was on each photo, and the
// package for people who train a model. Backend: harvest.py, dataset.py.
const ROLES = [['light', '處理'], ['plant', '株號'], ['id', '處理＋株號（同一欄，例如 A-1-3）'], ['batch', '批次'], ['grade', '評級（好／不好）'], ['measure', '量測數值'], ['skip', '不匯入']]
const GRADE = { good: '好', not_good: '不好' }
const mb = b => (b >= 1e9 ? `${(b / 1e9).toFixed(1)} GB` : `${Math.max(1, Math.round(b / 1e6))} MB`)

export default function StepHarvest({ exp, images, openGuide, setErr, onChanged }) {
  const [o, setO] = useState(null)                   // overview from the server
  const [ds, setDs] = useState(null)                 // what the package would hold
  const [busy, setBusy] = useState('')
  const eid = exp.id
  const load = useCallback(async () => {
    try { const [a, b] = await Promise.all([api(`/api/exps/${eid}/harvest`), api(`/api/exps/${eid}/dataset`)]); setO(a); setDs(b) } catch (e) { setErr(e.message) }
  }, [eid, setErr])
  useEffect(() => { load() }, [load, images.length])
  const call = async (label, fn) => { setBusy(label); try { const r = await fn(); if (r) { if (r.n_matched !== o?.n_matched) onChanged?.(); setO(r) } setDs(await api(`/api/exps/${eid}/dataset`)); return r } catch (e) { setErr(e.message) } finally { setBusy('') } }

  if (!o) return <section className="card"><p className="muted">讀取中…</p></section>
  return (
    <section className="card">
      <StepIntro title="⑤ 採收與資料包 Harvest & data package"
        purpose="照片只知道植株每一天長什麼樣子；長得好不好，要到採收才知道。這一步把每一株採收時的結果（鮮重、莖長…和你們評的好／不好）接回它每一天的照片，再打包成一份可以直接拿去訓練模型的資料。"
        steps={[
          <>填每一批的 <b>定植日</b>（或播種日）：每張照片就有「第幾天」，不同批次才對得起來。</>,
          <>匯入 <b>採收表</b>：用你們原本的 Excel，或下載已經列好每一株的空白表來填。</>,
          <>決定 <b>好／不好</b> 怎麼來：用表裡自己評的，或訂門檻讓 app 算。</>,
          <>（選填）填每個處理的 <b>光條件</b>：各色光的光量和光週期。</>,
          <>下載 <b>資料包</b>，交給做模型的人。</>,
        ]} />
      {o.n_plants === 0 && <div className="note">這個實驗的植株還沒有「處理＋株號」（{o.n_unnumbered} 株）。採收紀錄是靠 批次＋處理＋株號 對到照片的：從整張照片切出、從儀器資料夾或實驗室資料庫來的植株都有；自己上傳的單株照片要放在 <code>處理/plant-03/</code> 這樣的資料夾裡才認得出來。</div>}
      <Day0 o={o} busy={busy} save={body => call('儲存中…', () => api(`/api/exps/${eid}/day0`, { method: 'PUT', body: JSON.stringify(body) }))} />
      <HarvestTable eid={eid} o={o} busy={busy} call={call} setErr={setErr} />
      {!o.has && <div className="panel"><h3 style={{ marginTop: 0 }}>3 · 好／不好：這個答案怎麼來</h3>
        <p className="small muted" style={{ marginBottom: 0 }}>匯入採收表之後在這裡決定：用表裡自己評的好／不好，或訂門檻（例如 鮮重至少多少、莖長不超過多少）讓 app 算。</p></div>}
      {o.has && <Grading o={o} busy={busy} save={body => call('儲存中…', () => api(`/api/exps/${eid}/harvest/grading`, { method: 'PUT', body: JSON.stringify(body) }))} />}
      <LightGrid eid={eid} setErr={setErr} onSaved={() => api(`/api/exps/${eid}/dataset`).then(setDs).catch(() => {})} />
      <Package eid={eid} o={o} ds={ds} openGuide={openGuide} />
    </section>
  )
}

// ------------------------------------------------------------------ 1. day 0 of each batch
function Day0({ o, busy, save }) {
  const kind = o.day0_kinds[o.day0.kind]
  return (
    <div className="panel">
      <h3 style={{ marginTop: 0 }}>1 · 日齡：每一批從哪一天起算</h3>
      <div className="ctrl" style={{ marginTop: 0 }}>
        <label>起算日是 <select value={o.day0.kind} disabled={!!busy} onChange={e => save({ kind: e.target.value })}>
          {Object.entries(o.day0_kinds).map(([k, v]) => <option key={k} value={k}>{v}日</option>)}</select></label>
        <span className="small muted">日齡 = 拍照日期 − {kind}日。你們平常怎麼算天數就選哪個（採收表寫 D29 的話，就是實驗開始日），匯出檔會寫明。</span>
      </div>
      {!o.batches.length ? <p className="muted small">還沒有照片。</p> : <div className="tbl"><table className="mini">
        <thead><tr><th style={{ textAlign: 'left' }}>批次</th><th>株數</th><th>照片日期</th><th>{kind}日</th><th>日齡</th></tr></thead>
        <tbody>{o.batches.map(b => <tr key={b.batch}>
          <td style={{ textAlign: 'left' }}><b>{b.batch || '（沒有批次）'}</b></td><td>{b.n_plants}</td>
          <td>{b.first_date ? `${shortDate(b.first_date)} – ${shortDate(b.last_date)}（${b.n_dates} 天有照片）` : '照片沒有日期'}</td>
          <td><input className="txt" type="date" key={b.batch + (b.day0 || '')} defaultValue={b.day0 || ''} max={/^\d{4}-/.test(b.first_date || '') ? b.first_date : undefined} disabled={!!busy}
            onBlur={e => { if (e.target.value !== (b.day0 || '')) save({ dates: { [b.batch]: e.target.value } }) }} aria-label={`${b.batch || '沒有批次'} 的${kind}日`} /></td>
          <td className={b.first_day != null && b.first_day < 0 ? 'warnc' : ''}>{b.first_day == null ? <span className="muted">{b.day0 ? '照片沒有日期' : '還沒填'}</span>
            : b.first_day < 0 ? `第一張照片比${kind}日還早（${b.first_day} 天）` : `第 ${b.first_day} – ${b.last_day} 天`}</td></tr>)}</tbody>
      </table></div>}
      <p className="small muted" style={{ marginBottom: 0 }}>填好後，「④ 比較與匯出 → 比時間」的橫軸、Excel 的 per_plant 分頁和資料包都會多一欄日齡（day）。</p>
    </div>
  )
}

// ------------------------------------------------------------------ 2. the lab's harvest table
function HarvestTable({ eid, o, busy, call, setErr }) {
  const [pv, setPv] = useState(null)                 // preview of the uploaded file
  const [map, setMap] = useState({})
  const [fixed, setFixed] = useState('')
  const [replace, setReplace] = useState(false)
  const [res, setRes] = useState(null)               // what the last import did
  const [all, setAll] = useState(false)
  const fileRef = useRef(null)
  const show = p => { setPv(p); setMap(Object.fromEntries(p.columns.map(c => [c.header, c.role]))); setFixed(p.batches.length > 1 ? '' : p.batches[0] || ''); setRes(null) }
  const send = async (file, sheet, headerRow) => {
    const fd = new FormData()
    if (file) fd.append('file', file)
    if (sheet) fd.append('sheet', sheet)
    if (headerRow) fd.append('header_row', headerRow)
    try { show(await api(`/api/exps/${eid}/harvest/preview`, { method: 'POST', body: fd })) } catch (e) { setErr(e.message) }
    if (fileRef.current) fileRef.current.value = ''
  }
  const roleCount = r => Object.values(map).filter(v => v === r).length
  const idOk = roleCount('id') === 1 || (roleCount('light') === 1 && roleCount('plant') === 1)
  const needBatch = pv && pv.batches.length > 1 && !roleCount('batch') && !fixed
  const doImport = async () => {
    const r = await call('匯入中…', () => api(`/api/exps/${eid}/harvest/import`, { method: 'POST', body: JSON.stringify({ mapping: map, sheet: pv.sheet, header_row: pv.header_row, fixed_batch: fixed, replace }) }))
    if (r) { setRes(r); setPv(null); setReplace(false) }
  }
  const rows = all ? o.rows : o.rows.slice(0, 40)
  return (
    <div className="panel">
      <h3 style={{ marginTop: 0 }}>2 · 採收表：每一株採收時量到什麼</h3>
      <p className="small muted">一列一株，靠 <b>批次＋處理＋株號</b> 對到照片（「A1」「a-1」「A-01」都認得是 A-1）。欄位名稱不用改成特定格式：上傳後由你指出哪一欄是什麼。</p>
      <div className="ctrl" style={{ marginTop: 0 }}>
        <button onClick={() => fileRef.current?.click()} disabled={!!busy || !o.n_plants}>⬆ 上傳採收表（.xlsx / .csv）</button>
        <input ref={fileRef} type="file" accept=".xlsx,.xlsm,.csv,.tsv,.txt" hidden onChange={e => e.target.files[0] && send(e.target.files[0])} />
        {o.n_plants > 0 && <a className="btn ghost" href={`/api/exps/${eid}/harvest/template.xlsx`}>⬇ {o.has ? '下載目前的表（可以改完再上傳）' : `下載空白表（已列好 ${o.n_plants} 株）`}</a>}
        {o.has && <button className="ghost danger small" disabled={!!busy} onClick={() => window.confirm('移除這個實驗的採收資料？（檔案會留在實驗資料夾裡，app 不再使用）') && call('移除中…', () => api(`/api/exps/${eid}/harvest`, { method: 'DELETE' })).then(() => setRes(null))}>移除採收資料</button>}
      </div>

      {pv && <div className="panel" style={{ borderColor: 'var(--accent)' }}>
        <p style={{ marginTop: 0 }}><b>{pv.file}</b>：標題在第 {pv.header_row} 列，下面有 {pv.n_rows} 列資料。<b>請確認每一欄是什麼</b>（已經先猜好）：</p>
        <div className="ctrl" style={{ marginTop: 0 }}>
          {pv.sheets.length > 1 && <label>工作表 <select value={pv.sheet} onChange={e => send(null, e.target.value)}>{pv.sheets.map(s => <option key={s}>{s}</option>)}</select></label>}
          <label>標題在第 <input className="txt num" style={{ width: 64 }} type="number" min="1" max="50" key={pv.sheet + pv.header_row} defaultValue={pv.header_row}
            onBlur={e => +e.target.value !== pv.header_row && +e.target.value > 0 && send(null, pv.sheet, e.target.value)} /> 列</label>
          <span className="small muted">表上面有標題或說明列時，改這個數字。</span>
        </div>
        <div className="tbl"><table className="mini">
          <thead><tr><th style={{ textAlign: 'left' }}>表裡的欄位</th><th style={{ textAlign: 'left' }}>前幾格</th><th style={{ textAlign: 'left' }}>這一欄是</th><th style={{ textAlign: 'left' }}>匯出時的欄名</th></tr></thead>
          <tbody>{pv.columns.map(c => <tr key={c.header}>
            <td style={{ textAlign: 'left' }}><b>{c.header}</b></td>
            <td style={{ textAlign: 'left' }} className="muted">{c.examples.join('、') || '（空的）'}</td>
            <td style={{ textAlign: 'left' }}><select className="txt" value={map[c.header]} onChange={e => setMap({ ...map, [c.header]: e.target.value })} aria-label={`${c.header} 是什麼`}>
              {ROLES.map(([k, t]) => <option key={k} value={k}>{t}</option>)}</select></td>
            <td style={{ textAlign: 'left' }} className="small">{map[c.header] === 'measure'
              ? (c.key ? <><code>harvest_{c.key}</code> · {c.kind === 'number' ? `數字${c.unit ? `（${c.unit}）` : ''}` : '文字'}{c.kind === 'number' && c.n_number < c.n ? <span className="warnc"> · {c.n - c.n_number} 格不是數字</span> : ''}</> : <span className="muted">匯入時自動命名</span>)
              : <span className="muted">—</span>}</td></tr>)}</tbody>
        </table></div>
        <div className="ctrl">
          {pv.batches.length > 1 && !roleCount('batch') && <label className={needBatch ? 'warnc' : ''}>表裡沒有批次欄，這張表是哪一批？ <select value={fixed} onChange={e => setFixed(e.target.value)}>
            <option value="">（請選）</option>{pv.batches.map(b => <option key={b} value={b}>{b || '（沒有批次）'}</option>)}</select></label>}
          {o.has && <label className="chk"><input type="checkbox" checked={replace} onChange={e => setReplace(e.target.checked)} /> 取代之前匯入的全部資料（不勾 = 只更新這張表裡有的植株，其他保留）</label>}
        </div>
        {!idOk && <p className="small warnc">要有一欄是「處理」、一欄是「株號」（各一欄），或一欄是「處理＋株號」。</p>}
        <div className="ctrl"><button disabled={!!busy || !idOk || needBatch} onClick={doImport}>{busy || `匯入這 ${pv.n_rows} 列`}</button><button className="ghost" onClick={() => setPv(null)}>取消</button></div>
      </div>}

      {res && <div className="panel ok">
        <p style={{ marginTop: 0 }}>✓ 讀到 <b>{res.n_imported}</b> 列。現在共有 {res.n_rows} 列採收紀錄，其中 <b>{res.n_matched}</b> 列對到這個實驗的植株（實驗共 {res.n_plants} 株）。</p>
        {res.n_bad_cells > 0 && <p className="small warnc">有 {res.n_bad_cells} 格應該是數字卻讀不成數字（留空）：{res.bad_cells.slice(0, 8).map(b => `第 ${b.row} 列「${b.column}」= ${b.value}`).join('；')}{res.n_bad_cells > 8 ? ' …' : ''}</p>}
      </div>}

      {o.has && <>
        <div className="stat" style={{ marginTop: 12 }}>
          <div><b>{o.n_matched}</b><small>株有採收紀錄</small></div>
          <div><b className={o.n_missing ? 'warnc' : ''}>{o.n_missing}</b><small>株沒有採收紀錄</small></div>
          <div><b className={o.n_problems ? 'warnc' : ''}>{o.n_problems}</b><small>列對不到植株</small></div>
          <div><b>{o.columns.length}</b><small>個量測欄位</small></div>
        </div>
        {o.alias.length > 0 && <AliasPanel o={o} busy={busy} save={alias => call('儲存中…', () => api(`/api/exps/${eid}/harvest/alias`, { method: 'PUT', body: JSON.stringify({ alias }) }))} />}
        {o.n_problems > 0 && <details open><summary className="small warnc">對不到植株的 {o.n_problems} 列（資料留著，不會進到匯出；改好表再上傳一次就會更新）</summary>
          <ul className="small">{o.problems.slice(0, 40).map((p, k) => <li key={k}>表的第 {p.row} 列（{[p.batch, p.light, p.plant != null ? `第 ${p.plant} 株` : ''].filter(Boolean).join(' ')}）：{p.why}</li>)}{o.n_problems > 40 && <li>… 還有 {o.n_problems - 40} 列</li>}</ul></details>}
        {o.n_missing > 0 && <details><summary className="small">沒有採收紀錄的 {o.n_missing} 株</summary>
          <p className="small muted">{o.missing.slice(0, 120).map(p => `${p.batch ? p.batch + ' ' : ''}${p.light} #${p.plant}`).join('、')}{o.n_missing > 120 ? ' …' : ''}。沒有採收就不用理它：這些植株在資料包裡的答案欄是空白。</p></details>}
        <details><summary className="small">欄位名稱與說明（{o.columns.length} 欄；欄名和實際量的東西不一樣時在這裡改）</summary>
          <p className="small muted">「匯出欄名」是資料包和 Excel 裡的欄名（前面會加 <code>harvest_</code>）；「說明」會寫進資料包的 columns.csv。原本表裡的欄名會留著，同一張表再上傳一次仍然會進到改名後的欄。</p>
          <div className="tbl"><table className="mini">
            <thead><tr><th style={{ textAlign: 'left' }}>表裡的欄名</th><th style={{ textAlign: 'left' }}>匯出欄名</th><th style={{ textAlign: 'left' }}>說明（量的是什麼、用什麼儀器）</th><th /></tr></thead>
            <tbody>{o.columns.map(c => <ColumnRow key={c.key} c={c} busy={busy}
              save={body => call('儲存中…', () => api(`/api/exps/${eid}/harvest/column`, { method: 'PUT', body: JSON.stringify({ key: c.key, ...body }) }))} />)}</tbody>
          </table></div>
        </details>
        <details><summary className="small">看已匯入的採收紀錄（{o.n_rows} 列）</summary>
          <div className="tbl"><table className="mini">
            <thead><tr><th style={{ textAlign: 'left' }}>批次</th><th style={{ textAlign: 'left' }}>處理</th><th>株號</th>{o.columns.map(c => <th key={c.key} title={`匯出欄名 harvest_${c.key}`}>{c.name}</th>)}<th>評級（原文）</th><th>評級</th><th>有照片的日期數</th></tr></thead>
            <tbody>{rows.map((r, k) => <tr key={k} className={r.matched ? '' : 'muted'}>
              <td style={{ textAlign: 'left' }}>{r.batch}</td><td style={{ textAlign: 'left' }}>{r.light}</td><td>{r.plant ?? '?'}</td>
              {o.columns.map(c => <td key={c.key} style={c.kind === 'text' ? { textAlign: 'left' } : null}>{r.values[c.key] == null ? '' : c.kind === 'number' ? num(r.values[c.key], 2) : r.values[c.key]}</td>)}
              <td>{r.grade_raw}</td><td className={r.grade === 'good' ? 'hitc' : ''}>{GRADE[r.grade] ?? '—'}</td><td className={r.matched ? '' : 'warnc'}>{r.matched ? r.n_dates : '對不到'}</td></tr>)}</tbody>
          </table></div>
          {o.rows.length > 40 && !all && <button className="ghost small" onClick={() => setAll(true)}>顯示全部 {o.rows.length} 列</button>}
        </details>
      </>}
    </div>
  )
}

// One measurement column: its name in the exports and a note on what it really is.
function ColumnRow({ c, busy, save }) {
  const [key, setKey] = useState(c.key)
  const [note, setNote] = useState(c.note || '')
  useEffect(() => { setKey(c.key); setNote(c.note || '') }, [c.key, c.note])
  const changed = key !== c.key || note !== (c.note || '')
  return (
    <tr>
      <td style={{ textAlign: 'left' }}><b>{c.header}</b>{c.unit ? <span className="muted">（{c.unit}）</span> : ''}</td>
      <td style={{ textAlign: 'left', whiteSpace: 'nowrap' }}><code className="muted">{/^harvest_/.test(key) ? '' : 'harvest_'}</code><input className="txt" style={{ width: 210 }} value={key} onChange={e => setKey(e.target.value)} aria-label={`${c.header} 的匯出欄名`} /></td>
      <td style={{ textAlign: 'left' }}><input className="txt" style={{ width: '100%', minWidth: 220 }} value={note} placeholder="（選填）" onChange={e => setNote(e.target.value)} aria-label={`${c.header} 的說明`} /></td>
      <td><button className="small" disabled={!changed || !!busy || !key.trim()} onClick={() => save({ new_key: key, note })}>{changed ? '儲存' : '✓'}</button></td>
    </tr>
  )
}

// The table calls the treatments by other names than the photos (Light01 ... vs A-1 ...): a person says which is which.
// The server only suggests a pairing by order; nothing is matched until it is applied here.
function AliasPanel({ o, busy, save }) {
  const init = () => Object.fromEntries(o.alias.map(a => [a.raw, a.light ?? a.guess ?? '']))
  const [map, setMap] = useState(init)
  useEffect(() => { setMap(init()) }, [JSON.stringify(o.alias)]) // eslint-disable-line react-hooks/exhaustive-deps
  const pending = o.alias.filter(a => !a.light)
  const picked = Object.values(map).filter(Boolean)
  const twice = picked.filter((v, i) => picked.indexOf(v) !== i)
  const changed = o.alias.some(a => (a.light ?? '') !== (map[a.raw] ?? ''))
  const body = <>
    {pending.length > 0 && <p className="small" style={{ marginTop: 0 }}>採收表裡的處理名稱和照片的不一樣，所以還對不到。請指出表裡的每個名稱是哪一個處理{pending.some(a => a.guess) && <>；下面已經<b>依名稱的順序先填好</b>（{pending.filter(a => a.guess).slice(0, 2).map(a => `${a.raw} → ${a.guess}`).join('、')} …），<span className="warnc">這只是猜的，請確認每一列都對再套用</span></>}。對錯了，答案就會接到別的植株上。</p>}
    <div className="tbl short"><table className="mini">
      <thead><tr><th style={{ textAlign: 'left' }}>採收表裡寫的</th><th>列數</th><th style={{ textAlign: 'left' }}>是照片的哪一個處理</th><th style={{ textAlign: 'left' }}>狀態</th></tr></thead>
      <tbody>{o.alias.map(a => <tr key={a.raw}>
        <td style={{ textAlign: 'left' }}><b>{a.raw}</b></td><td>{a.n}</td>
        <td style={{ textAlign: 'left' }}><select className="txt" value={map[a.raw] ?? ''} onChange={e => setMap({ ...map, [a.raw]: e.target.value })} aria-label={`${a.raw} 是哪一個處理`}>
          <option value="">（不對應）</option>{o.lights.map(l => <option key={l}>{l}</option>)}</select></td>
        <td style={{ textAlign: 'left' }} className="small">{a.light && map[a.raw] === a.light ? <span className="hitc">已套用</span> : map[a.raw] ? <span className="warnc">{a.guess === map[a.raw] && !a.light ? '依順序猜的，還沒套用' : '還沒套用'}</span> : <span className="muted">不對應</span>}</td></tr>)}</tbody>
    </table></div>
    {twice.length > 0 && <p className="small warnc">「{[...new Set(twice)].join('、')}」被選了不只一次：一個處理只能對一個名稱。</p>}
    <div className="ctrl"><button disabled={!!busy || !changed || twice.length > 0} onClick={() => save(map)}>{busy || (changed ? '套用對照' : '已套用')}</button></div>
  </>
  return pending.length ? <div className="panel" style={{ borderColor: 'var(--checkc)' }}><h4 style={{ color: 'var(--checkc)' }}>處理名稱要對照</h4>{body}</div>
    : <details><summary className="small">處理名稱對照（{o.alias.length} 個，已套用；點開可以修改）</summary>{body}</details>
}

// ------------------------------------------------------------------ 3. good / not good
function Grading({ o, busy, save }) {
  const g = o.grade
  const numCols = o.columns.filter(c => c.kind === 'number')
  const [mode, setMode] = useState(g.source || (g.raw_values.length ? 'column' : 'rule'))
  const [rule, setRule] = useState(g.rule.length ? g.rule.map(c => ({ ...c, value: String(c.value) })) : [])
  useEffect(() => { setMode(g.source || (g.raw_values.length ? 'column' : 'rule')) }, [g.source, g.raw_values.length])
  const guess = k => (/stem|height|length/.test(k) ? '<=' : '>=')
  useEffect(() => { if (mode === 'rule' && !rule.length && numCols.length) setRule([{ key: numCols[0].key, op: guess(numCols[0].key), value: '' }]) }, [mode]) // eslint-disable-line react-hooks/exhaustive-deps
  const add = () => { const c = numCols.find(c => !rule.some(r => r.key === c.key)) || numCols[0]; if (c) setRule([...rule, { key: c.key, op: guess(c.key), value: '' }]) }
  const ruleOk = rule.length > 0 && rule.every(r => r.value !== '' && !Number.isNaN(+r.value))
  const same = JSON.stringify(rule.map(r => ({ ...r, value: +r.value }))) === JSON.stringify(g.rule) && g.source === 'rule'
  const goodNow = g.raw_values.filter(v => v.good).map(v => v.value)
  const toggleWord = v => save({ grade_from: 'column', rule: g.rule, good_values: goodNow.includes(v) ? goodNow.filter(x => x !== v) : [...goodNow, v] })
  const total = g.counts.good + g.counts.not_good + g.counts.unknown
  return (
    <div className="panel">
      <h3 style={{ marginTop: 0 }}>3 · 好／不好：這個答案怎麼來</h3>
      <p className="small muted">這是實驗室的判斷，不是量出來的數值；怎麼判的會寫進每一份匯出檔。鮮重高不等於長得好（徒長的植株也可以很重），所以門檻可以同時看好幾項。</p>
      <div className="ctrl" style={{ marginTop: 0 }}>
        <label className="chk"><input type="radio" name="gmode" checked={mode === 'column'} disabled={!g.raw_values.length || !!busy}
          onChange={() => { setMode('column'); save({ grade_from: 'column', rule: g.rule, good_values: g.good_values }) }} /> 用採收表裡自己評的{!g.raw_values.length && <span className="muted">（表裡沒有評級欄，或都是空的）</span>}</label>
        <label className="chk"><input type="radio" name="gmode" checked={mode === 'rule'} disabled={!numCols.length || !!busy} onChange={() => { setMode('rule'); if (!rule.length) add() }} /> 用門檻計算</label>
      </div>
      {mode === 'column' && g.raw_values.length > 0 && <>
        <p className="small" style={{ marginBottom: 4 }}>評級欄裡出現的寫法（點一下切換算不算「好」）：</p>
        <div className="chips">{g.raw_values.map(v => <button key={v.value} className={`chip ${v.good ? 'sel' : ''} ${!v.known ? 'warnchip' : ''}`} disabled={!!busy} onClick={() => toggleWord(v.value)}
          title={v.known ? '' : '這個寫法 app 看不懂，目前當作「不知道」：點一下把它算成「好」，其他有填的就都算「不好」'}>{v.value} <small>{v.n} 株 · {v.good ? '好' : v.known ? '不好' : '看不懂'}</small></button>)}</div>
        {g.raw_values.some(v => !v.known) && <p className="small warnc">黃色的寫法 app 看不懂，那些植株目前沒有評級。點一下你們認為是「好」的寫法即可（之後其他有填的都算「不好」）。</p>}
      </>}
      {mode === 'rule' && <>
        {!numCols.length ? <p className="small warnc">採收表裡沒有數字欄，沒辦法訂門檻。</p> : <>
          <p className="small" style={{ marginBottom: 4 }}>下面每一項都成立才算「好」：</p>
          {rule.map((r, k) => <div key={k} className="ctrl" style={{ marginTop: 6 }}>
            <select style={{ minWidth: 150 }} value={r.key} onChange={e => setRule(rule.map((x, j) => j === k ? { ...x, key: e.target.value } : x))} aria-label="欄位">{numCols.map(c => <option key={c.key} value={c.key}>{c.name}</option>)}</select>
            <select value={r.op} onChange={e => setRule(rule.map((x, j) => j === k ? { ...x, op: e.target.value } : x))} aria-label="比較"><option value=">=">≥ 至少</option><option value="<=">≤ 不超過</option></select>
            <input className="txt num" type="number" step="any" value={r.value} placeholder="數值" onChange={e => setRule(rule.map((x, j) => j === k ? { ...x, value: e.target.value } : x))} aria-label="門檻" />
            <button className="ghost small" onClick={() => setRule(rule.filter((_, j) => j !== k))}>✕</button></div>)}
          <div className="ctrl"><button className="ghost small" onClick={add}>＋ 加一項條件</button>
            <button disabled={!ruleOk || same || !!busy} onClick={() => save({ grade_from: 'rule', rule: rule.map(r => ({ ...r, value: +r.value })), good_values: g.good_values })}>{busy || (same ? '已套用' : '套用門檻')}</button></div>
          <p className="small muted">需要的數值沒填的植株算「不知道」，不會被當成不好。門檻訂多少由你們決定；文獻上的數字（例如 Cornell 的奶油萵苣以播種後 35 天鮮重 150 g 為目標）只能參考，品種和栽培方式不同。</p>
        </>}
      </>}
      {total > 0 && g.source && <>
        <div className="stat" style={{ marginTop: 12 }}>
          <div><b>{g.counts.good}</b><small>株 好</small></div><div><b>{g.counts.not_good}</b><small>株 不好</small></div>
          <div><b className={g.counts.unknown ? 'warnc' : ''}>{g.counts.unknown}</b><small>株 不知道</small></div>
        </div>
        <p className="small muted">目前的規則：{g.text}</p>
        <div className="tbl short"><table className="mini">
          <thead><tr><th style={{ textAlign: 'left' }}>處理</th><th>有採收紀錄</th><th>好</th><th>不好</th><th>好的比例</th></tr></thead>
          <tbody>{g.by_light.map(s => <tr key={s.batch + s.light}><td style={{ textAlign: 'left' }}>{s.batch ? `${s.batch} · ` : ''}<b>{s.light}</b></td><td>{s.n}</td><td>{s.good}</td><td>{s.not_good}</td>
            <td>{s.good + s.not_good ? `${Math.round(100 * s.good / (s.good + s.not_good))}%` : '—'}</td></tr>)}</tbody>
        </table></div>
        {(g.counts.good === 0 || g.counts.not_good === 0) && <p className="small warnc">目前全部都是同一種：模型沒有東西可以分。門檻可能太鬆或太嚴，或這批植株真的都一樣。</p>}
        <p className="small muted" style={{ marginBottom: 0 }}>每個處理只有一層架：某個處理全部都好（或都不好）時，分不出是光條件還是那一層架的位置造成的。</p>
      </>}
    </div>
  )
}

// ------------------------------------------------------------------ 4. the package
function Package({ eid, o, ds, openGuide }) {
  const [images, setImages] = useState(true)
  const [bands, setBands] = useState(false)
  const [excl, setExcl] = useState(false)
  if (!ds) return null
  const q = new URLSearchParams({ images, bands: images && bands, include_excluded: excl })
  const noDay = ds.n_with_day < ds.n_rows, noHarvest = !ds.n_with_harvest
  return (
    <div className="panel">
      <h3 style={{ marginTop: 0 }}>5 · 資料包：交給做模型的人</h3>
      {!ds.n_rows ? <p className="muted">這個實驗還沒有量好的植株。</p> : <>
        <p style={{ marginTop: 0 }}>一個 ZIP，不用 app 就能讀：<b>{ds.n_rows}</b> 列（{ds.n_plants} 株、{ds.n_dates} 個日期），每一列是一株在某一天的冠層數值{ds.n_with_spectra ? '與光譜' : ''}，後面接這一株採收時的結果和評級。</p>
        <div className="stat">
          <div><b className={noDay ? 'warnc' : ''}>{ds.n_with_day}</b><small>列有日齡</small></div>
          <div><b className={noHarvest ? 'warnc' : ''}>{ds.n_with_harvest}</b><small>列有採收紀錄</small></div>
          <div><b className={!ds.n_with_grade ? 'warnc' : ''}>{ds.n_with_grade}</b><small>列有好／不好</small></div>
          <div><b>{ds.n_with_light}</b><small>列有光條件</small></div>
          <div><b>{ds.n_with_spectra}</b><small>列有光譜</small></div>
        </div>
        {noHarvest && <p className="small warnc">還沒有採收紀錄：現在匯出只有照片量到的數值，沒有答案，模型學不了好壞。</p>}
        {!noHarvest && !ds.n_with_grade && <p className="small warnc">有採收數值但還沒有好／不好：到上面第 3 項選評級的方式。</p>}
        {noDay && <p className="small warnc">有 {ds.n_rows - ds.n_with_day} 列沒有日齡：到上面第 1 項填{o.day0_kinds[o.day0.kind]}日。</p>}
        {!ds.px_per_cm && <p className="small warnc">這個實驗沒有設定比例尺：面積和長度只有像素。只看一個時間點要判斷大小，需要 cm（到「④ 比較與匯出」設定比例尺）。</p>}
        {ds.n_no_plant > 0 && <p className="small muted">有 {ds.n_no_plant} 列沒有處理或株號：會匯出，但 plant_uid 是空白，接不到採收紀錄。</p>}
        {ds.n_check > 0 && <p className="small muted">有 {ds.n_check} 列是還沒確認的黃框（status = check）：會匯出並標明，使用的人可以自己篩掉。</p>}
        <div className="ctrl">
          <label className="chk"><input type="checkbox" checked={images} onChange={e => setImages(e.target.checked)} /> 附上每一株的影像和遮罩（約 {mb(ds.image_bytes)}）</label>
          {ds.n_with_spectra > 0 && <label className="chk"><input type="checkbox" checked={images && bands} disabled={!images} onChange={e => setBands(e.target.checked)} /> 再附波段切圖（16-bit，檔案大很多）</label>}
          <label className="chk"><input type="checkbox" checked={excl} onChange={e => setExcl(e.target.checked)} /> 連標成「不算」的植株也放進去</label>
        </div>
        <div className="ctrl"><a className="btn primary" href={`/api/exps/${eid}/dataset.zip?${q}`}>⬇ 下載資料包（ZIP）</a>
          <span className="small muted">{images ? '影像多的時候要等一下才會開始下載。' : '只有表格，很快。'}</span></div>
        <details><summary className="small">資料包裡有什麼</summary>
          <table className="mini"><tbody>
            <tr><td style={{ textAlign: 'left' }}><code>plants.csv</code></td><td style={{ textAlign: 'left' }}>每一株、每一個日期一列：批次／處理／株號、日期、日齡、所有冠層數值、各波段反射率與光譜指數、品質旗標，再接這一株的採收數值（<code>harvest_…</code>）和評級（<code>grade</code>）</td></tr>
            <tr><td style={{ textAlign: 'left' }}><code>harvest.csv</code></td><td style={{ textAlign: 'left' }}>每一株一列的採收紀錄與評級</td></tr>
            <tr><td style={{ textAlign: 'left' }}><code>lights.csv</code></td><td style={{ textAlign: 'left' }}>每個批次＋處理一列的光條件（有填才有）；plants.csv 的 <code>light_…</code> 欄是同一份資料</td></tr>
            <tr><td style={{ textAlign: 'left' }}><code>columns.csv</code></td><td style={{ textAlign: 'left' }}>plants.csv 每一欄的意思、單位、怎麼量的</td></tr>
            <tr><td style={{ textAlign: 'left' }}><code>README.txt</code></td><td style={{ textAlign: 'left' }}>評級怎麼來的、日齡怎麼算，以及訓練前要知道的事（要以植株或批次切訓練／測試資料，不能以列切）</td></tr>
            <tr><td style={{ textAlign: 'left' }}><code>images/</code></td><td style={{ textAlign: 'left' }}>每一株的影像（app 量測用的那一張）和遮罩 <code>_mask.png</code>；勾了波段再加 <code>_L&lt;波長&gt;.png</code></td></tr>
          </tbody></table></details>
        <p className="small muted" style={{ marginBottom: 0 }}>評級是採收那一天對整株的判斷，同一株每一天的列都帶同一個答案。<a href="#" onClick={e => { e.preventDefault(); openGuide('harvest') }}>這份資料能回答什麼、不能回答什麼 →</a></p>
      </>}
    </div>
  )
}
