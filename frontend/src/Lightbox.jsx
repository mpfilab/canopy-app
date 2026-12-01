import { useEffect, useState } from 'react'
import { api, imgUrl, num, STATUS } from './lib.js'

const KEY = ['area', 'solidity', 'hull_area', 'perimeter', 'width', 'height', 'hue', 'parts']

// Large read-only view of one plant, with ←/→ through a list. Editing the outline happens in
// step ② (button "到檢查步驟修改圈選"), so every change stays logged in one place.
export default function Lightbox({ eid, items, start, meta, onClose, onEdit, highlight }) {
  const [k, setK] = useState(start)
  const [rec, setRec] = useState(null)
  const [tab, setTab] = useState('regions')
  const it = items[k]
  useEffect(() => { setRec(null); api(`/api/exps/${eid}/images/${it.id}`).then(setRec).catch(() => {}) }, [eid, it.id])
  useEffect(() => {
    const h = e => {
      if (e.key === 'Escape') onClose()
      else if (e.key === 'ArrowRight' && k < items.length - 1) setK(k + 1)
      else if (e.key === 'ArrowLeft' && k > 0) setK(k - 1)
    }
    window.addEventListener('keydown', h); return () => window.removeEventListener('keydown', h)
  }, [k, items.length, onClose])
  return (
    <div className="lbox-back" onClick={onClose}>
      <div className="lbox" onClick={e => e.stopPropagation()} role="dialog" aria-label="植株大圖">
        <div className="vbar">
          <button className="ghost" onClick={() => setK(k - 1)} disabled={k === 0}>← 上一株</button>
          <span><b>{k + 1}</b> / {items.length}{it.group ? ` · ${it.group}` : ''}</span>
          <button className="ghost" onClick={() => setK(k + 1)} disabled={k === items.length - 1}>下一株 →</button>
          <span className="muted small">←/→ 換株 · Esc 關閉</span>
          <button className="ghost lbox-x" onClick={onClose} aria-label="關閉">✕</button>
        </div>
        <div className="edgrid">
          <div>
            <div className="seg">
              <button className={tab === 'regions' ? 'on' : ''} onClick={() => setTab('regions')}>圈選</button>
              <button className={tab === 'measure' ? 'on' : ''} onClick={() => setTab('measure')}>量測方式</button>
            </div>
            <img className="view nocross" src={imgUrl(eid, it.id, tab === 'regions' ? 'view.jpg' : 'measure.jpg', it.rev)} alt="" />
            <p className="legendline">{tab === 'regions'
              ? <><span className="sw g" />算進這株 <span className="sw r" />鄰株 <span className="sw o" />自動切掉的疑似鄰株葉</>
              : <><span className="sw g" />面積 <span className="sw m" />凸包 <span className="sw w" />周長 <span className="sw y" />寬、高</>}</p>
          </div>
          <div className="side">
            {!rec ? <p className="muted">載入中…</p> : <>
              <p className="fname">{rec.relpath || rec.filename}</p>
              <p>條件 <b>{rec.condition || '未分組'}</b> · 狀態 <b className={`st-txt-${rec.status}`}>{STATUS[rec.status]}</b>{rec.reviewed && rec.status !== 'excluded' ? '（已確認）' : ''}</p>
              {(rec.flags || []).filter(f => meta?.flag_docs?.[f]).map(f => <div key={f} className="why small"><b>{meta.flag_docs[f].tag} {meta.flag_docs[f].title}</b></div>)}
              <table className="mini"><tbody>{rec.traits && KEY.map(t => <tr key={t} className={t === highlight ? 'hit' : ''}>
                <td style={{ textAlign: 'left' }}>{meta?.labels?.[t] ?? t}<span className="tip">ⓘ<span>{meta?.trait_docs?.[t]?.how}</span></span></td>
                <td>{num(rec.traits[t])}</td></tr>)}</tbody></table>
              <div className="bigbtns">
                <button className="ghost" onClick={() => onEdit(it.id)}>到「② 檢查圈選」修改這株的圈選</button>
              </div>
              <p className="small muted">這裡只看不改；在檢查步驟改的每一次點擊都會記錄。</p>
            </>}
          </div>
        </div>
      </div>
    </div>
  )
}
