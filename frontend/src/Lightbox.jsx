import { useEffect, useState } from 'react'
import { api, imgUrl, num, STATUS } from './lib.js'

const KEY = ['area', 'solidity', 'hull_area', 'perimeter', 'longest_path', 'ellipse_major', 'ellipse_minor', 'eccentricity', 'width', 'height', 'hue', 'saturation', 'lab_l', 'lab_a', 'lab_b', 'parts']

// Large read-only view of one plant, with ←/→ through a list. Editing the outline happens in
// step ② (button "到檢查步驟修改圈選"), so every change stays logged in one place.
export default function Lightbox({ eid, items, start, meta, onClose, onEdit, highlight }) {
  const [k, setK] = useState(start)
  const [rec, setRec] = useState(null)
  const [tab, setTab] = useState('regions')
  const [mapKey, setMapKey] = useState('')            // band tab: '' = all bands side by side, else one band or index in false colours
  const it = items[k]
  useEffect(() => { setRec(null); api(`/api/exps/${eid}/images/${it.id}`).then(r => { setRec(r); if (!r.spectral) setTab(t => (t === 'bands' ? 'regions' : t)) }).catch(() => {}) }, [eid, it.id])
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
              {rec?.spectral && <button className={tab === 'bands' ? 'on' : ''} onClick={() => setTab('bands')}>波段</button>}
            </div>
            {tab === 'bands' && !rec?.spectral ? <p className="muted">這一株沒有波段小圖。</p>
              : <>
                {tab === 'bands' && <div className="ctrl" style={{ margin: '0 0 6px' }}><label className="small">看哪一個 <select value={mapKey in (rec.spectral.values || {}) ? mapKey : ''} onChange={e => setMapKey(e.target.value)}>
                  <option value="">16 個波段並排</option>
                  <optgroup label="指數在葉片上的分布（假色）">{Object.keys(rec.spectral.values).filter(k => !k.startsWith('refl_')).map(k => <option key={k} value={k}>{k}</option>)}</optgroup>
                  <optgroup label="單一波段的反射率（假色）">{Object.keys(rec.spectral.values).filter(k => k.startsWith('refl_')).map(k => <option key={k} value={k}>{k.slice(5)} nm</option>)}</optgroup>
                </select></label></div>}
                <img className="view nocross" src={tab === 'bands' && mapKey && mapKey in (rec.spectral?.values || {}) ? `/api/exps/${eid}/images/${it.id}/map/${mapKey}.jpg?v=${it.rev ?? 0}` : imgUrl(eid, it.id, tab === 'regions' ? 'view.jpg' : tab === 'measure' ? 'measure2.jpg' : 'bands.jpg', it.rev)} alt="" /></>}
            <p className="legendline">{tab === 'regions'
              ? <><span className="sw g" />算進這株 <span className="sw r" />鄰株 <span className="sw o" />自動切掉的疑似鄰株葉</>
              : tab === 'measure' ? <><span className="sw g" />面積 <span className="sw m" />凸包 <span className="sw w" />周長 <span className="sw y" />寬、高 <span className="sw b" />橢圓（a 長軸、b 短軸） <span className="sw l" />最長跨距（L）；線旁的數字是這一株的數值（像素）</>
                : mapKey ? <>顏色 = 每個像素的數值，由深紫（低）到黃（高）；右邊的色階是這一株第 2 到第 98 百分位的範圍，所以不同植株的顏色不能直接互比，要比請看數字。</>
                  : <>每一格 = 這一株在一個波段的切圖，各自調到看得清楚的亮度（不能用亮度互相比）；下面的數字是這一株在該波段的平均反射率。原始數值的檔案在「整張切株 → c 切出與下載」。</>}</p>
          </div>
          <div className="side">
            {!rec ? <p className="muted">載入中…</p> : <>
              <p className="fname">{rec.relpath || rec.filename}</p>
              <p>條件 <b>{rec.condition || '未分組'}</b> · 狀態 <b className={`st-txt-${rec.status}`}>{STATUS[rec.status]}</b>{rec.reviewed && rec.status !== 'excluded' ? '（已確認）' : ''}</p>
              {(rec.flags || []).filter(f => meta?.flag_docs?.[f]).map(f => <div key={f} className="why small"><b>{meta.flag_docs[f].tag} {meta.flag_docs[f].title}</b></div>)}
              {tab !== 'bands' && <table className="mini"><tbody>{rec.traits && KEY.map(t => <tr key={t} className={t === highlight ? 'hit' : ''}>
                <td style={{ textAlign: 'left' }}>{meta?.labels?.[t] ?? t}<span className="tip">ⓘ<span>{meta?.trait_docs?.[t]?.how}</span></span></td>
                <td>{num(rec.traits[t])}</td></tr>)}</tbody></table>}
              {tab === 'bands' && rec.spectral && <>
                <p className="small muted">用了 {rec.spectral.n_px.toLocaleString()} 個像素{rec.spectral.rim_removed ? '（去掉最外圈一個像素）' : ''}。
                  {rec.spectral.dropped_bands?.length > 0 && <span className="warnc"> 過曝、不列入的波段：{rec.spectral.dropped_bands.join('、')} nm。</span>}</p>
                <div className="spectwo">
                  <table className="mini"><tbody>{Object.entries(rec.spectral.values).filter(([k]) => k.startsWith('refl_')).map(([k, v]) => <tr key={k} className={k === highlight ? 'hit' : ''}>
                    <td style={{ textAlign: 'left' }}>{k.slice(5)} nm</td><td>{num(v, 2)}%</td></tr>)}</tbody></table>
                  <table className="mini"><tbody>{Object.entries(rec.spectral.values).filter(([k]) => !k.startsWith('refl_')).map(([k, v]) => <tr key={k} className={k === highlight ? 'hit' : ''}>
                    <td style={{ textAlign: 'left' }}>{k}</td><td title={rec.spectral.spread?.[k] ? `中位數 ${num(rec.spectral.spread[k][0], 3)} · 標準差 ${num(rec.spectral.spread[k][1], 3)}` : ''}>{num(v, 3)}{rec.spectral.spread?.[k] && <span className="muted small"> ±{num(rec.spectral.spread[k][1], 3)}</span>}</td></tr>)}</tbody></table>
                </div>
              </>}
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
