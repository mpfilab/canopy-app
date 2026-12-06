import { imgUrl, STATUS } from './lib.js'

// "What this step is for" + numbered "how to do it" — every step starts with this.
export function StepIntro({ title, purpose, steps }) {
  return (
    <div className="intro">
      <h2>{title}</h2>
      <p className="purpose">{purpose}</p>
      {steps?.length > 0 && <ol className="howto">{steps.map((s, i) => <li key={i}>{s}</li>)}</ol>}
    </div>
  )
}

export function Tile({ eid, img, selected, onClick, showCheck }) {
  return (
    <div className={`tile st-${img.status} ${selected ? 'sel' : ''}`} onClick={onClick} title={img.relpath}>
      {showCheck && <span className={`tick ${selected ? 'on' : ''}`}>{selected ? '✓' : ''}</span>}
      <img loading="lazy" src={imgUrl(eid, img.id, 'thumb.jpg', img.rev)} alt={img.filename} />
      <div className="tname">{img.relpath}</div>
      <div className="tmeta">
        <span className="cond">{img.condition || '未分組'}</span>
        <span className={`st-txt-${img.status}`}>{STATUS[img.status]}</span>
        {img.flags.includes('cut_by_frame') && <span className="orange" title="植株超出畫面">✂</span>}
      </div>
    </div>
  )
}

// A row of plant close-ups (crop.jpg = cropped to the counted plant, outline drawn).
// imgs: [{id, rev, label, sub, flagged, lowerBound}] ; onOpen(index)
// onExclude(im): shows a small button on every thumb that leaves the plant out; onRestore(im): the strip lists plants
// that were left out, each with a button that puts it back.
export function PlantStrip({ eid, imgs, onOpen, onExclude, onRestore }) {
  if (!imgs.length) return <p className="muted small">（沒有照片）</p>
  return (
    <div className="strip">
      {imgs.map((im, k) => <div key={im.id} className="pwrap">
        <button className={`pthumb ${im.flagged ? 'flag' : ''} ${im.lowerBound ? 'lowb' : ''} ${onRestore ? 'out' : ''}`} onClick={() => onOpen?.(k)} title={im.title || im.label}>
          <img loading="lazy" src={imgUrl(eid, im.id, 'crop.jpg', im.rev)} alt={im.label} />
          <span className="plab">{im.label}</span>{im.sub != null && <span className="psub">{im.sub}</span>}
        </button>
        {onExclude && <button className="pout" onClick={() => onExclude(im)} title="這一株不算：從比較和 Excel 裡拿掉（可以復原）" aria-label={`不算 ${im.label}`}>✕ 不算</button>}
        {onRestore && <button className="pout back" onClick={() => onRestore(im)} title="放回來，重新算進去">↩ 放回</button>}
      </div>)}
    </div>
  )
}

// Plants per treatment (rows) and date (columns). cells: [{row, col, n, todo}] are summed per row + col.
// Yellow = the number differs from what this treatment has on most dates, or the date is missing: the same plants
// are photographed every time, so every date should show the same number.
export function Matrix({ cells, rowName = '處理' }) {
  const nat = (a, b) => a.localeCompare(b, undefined, { numeric: true })
  const rows = [...new Set(cells.map(c => c.row))].sort(nat), cols = [...new Set(cells.map(c => c.col))].sort(nat)
  const at = {}
  for (const c of cells) { const k = c.row + '\n' + c.col; at[k] = at[k] || { n: 0, todo: false }; at[k].n += c.n; at[k].todo = at[k].todo || !!c.todo }
  const usual = r => {                               // the most frequent count of the row (the larger one on a tie)
    const f = {}
    for (const c of cols) { const v = at[r + '\n' + c]; if (v && v.n) f[v.n] = (f[v.n] || 0) + 1 }
    return +Object.entries(f).sort((a, b) => b[1] - a[1] || b[0] - a[0])[0]?.[0] || 0
  }
  const short = c => (/^\d{4}-\d{2}-\d{2}$/.test(c) ? c.slice(5) : c)
  let odd = 0
  const body = rows.map(r => {
    const u = usual(r)
    return <tr key={r}><td style={{ textAlign: 'left' }}><b>{r}</b></td>{cols.map(c => {
      const v = at[r + '\n' + c]
      const bad = cols.length > 1 && (!v || (v.n !== u && !v.todo))
      if (bad) odd++
      return <td key={c} className={bad ? 'warnc' : v?.todo ? 'muted' : ''} title={v?.todo ? '這格還有照片沒切出' : bad ? `這個處理多數日期是 ${u} 株` : ''}>{!v ? '—' : v.todo && !v.n ? '未切' : v.n}{v?.todo && v.n ? '…' : ''}</td>
    })}</tr>
  })
  return (
    <div className="mx">
      <div className="tbl"><table className="mini"><thead><tr><th style={{ textAlign: 'left' }}>{rowName}＼日期</th>{cols.map(c => <th key={c}>{short(c)}</th>)}</tr></thead><tbody>{body}</tbody></table></div>
      <p className="small muted" style={{ margin: '6px 0 0' }}>格子裡是株數。{cols.length > 1 ? (odd ? <span className="warnc">黃色的 {odd} 格和同一個處理多數日期的株數不同（或那天沒有照片）：同一批植株每次都拍，數字應該一樣。</span> : '每個處理每天的株數都一樣 ✓') : '只有一個日期。'}「…」或「未切」= 那格還有照片沒切出。</p>
    </div>
  )
}
