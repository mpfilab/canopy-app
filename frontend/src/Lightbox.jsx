import { useEffect, useState } from 'react'
import { api, imgUrl, num, STATUS } from './lib.js'
import MarkerTool from './MarkerTool.jsx'
import ZoomPic from './ZoomPic.jsx'

const KEY = ['area', 'solidity', 'hull_area', 'perimeter', 'longest_path', 'ellipse_major', 'ellipse_minor', 'eccentricity', 'width', 'height', 'hue', 'saturation', 'lab_l', 'lab_a', 'lab_b', 'parts']

// Large read-only view of one plant, with ←/→ through a list. Editing the outline happens in
// step ② (button "到檢查步驟修改圈選"), so every change stays logged in one place.
export default function Lightbox({ eid, items, start, meta, onClose, onEdit, highlight, startTab }) {
  const [k, setK] = useState(start)
  const [rec, setRec] = useState(null)
  const [tab, setTab] = useState(startTab || 'regions')
  const [err, setErr] = useState(null)
  const it = items[k]
  useEffect(() => { setRec(null); api(`/api/exps/${eid}/images/${it.id}`).then(r => { setRec(r); if (!r.spectral) setTab(t => (t === 'bands' ? 'regions' : t)) }).catch(() => {}) }, [eid, it.id])
  useEffect(() => {
    const h = e => {
      if (e.key === 'Escape') onClose()
      else if (['INPUT', 'SELECT', 'TEXTAREA'].includes(e.target.tagName)) return
      else if (e.key === 'ArrowRight' && k < items.length - 1) setK(k + 1)
      else if (e.key === 'ArrowLeft' && k > 0) setK(k - 1)
    }
    window.addEventListener('keydown', h); return () => window.removeEventListener('keydown', h)
  }, [k, items.length, onClose])
  const tabsEl = <div className="seg">
    <button className={tab === 'regions' ? 'on' : ''} onClick={() => setTab('regions')}>圈選</button>
    <button className={tab === 'orig' ? 'on' : ''} onClick={() => setTab('orig')}>原圖</button>
    <button className={tab === 'measure' ? 'on' : ''} onClick={() => setTab('measure')}>量測方式</button>
    {rec?.spectral && <button className={tab === 'bands' ? 'on' : ''} onClick={() => setTab('bands')}>波段</button>}
    <button className={tab === 'map' ? 'on' : ''} onClick={() => setTab('map')}>指數圖・標記</button>
  </div>
  return (
    <div className="lbox-back" onClick={onClose}>
      <div className={`lbox ${tab === 'map' ? 'wide' : ''}`} onClick={e => e.stopPropagation()} role="dialog" aria-label="植株大圖">
        <div className="vbar">
          <button className="ghost" onClick={() => setK(k - 1)} disabled={k === 0}>← 上一株</button>
          <span><b>{k + 1}</b> / {items.length}{it.group ? ` · ${it.group}` : ''}</span>
          <button className="ghost" onClick={() => setK(k + 1)} disabled={k === items.length - 1}>下一株 →</button>
          <span className="muted small">←/→ 換株 · Esc 關閉</span>
          <button className="ghost lbox-x" onClick={onClose} aria-label="關閉">✕</button>
        </div>
        {err && <div className="msg errbar" onClick={() => setErr(null)}>⚠️ {err}（點一下關閉）</div>}
        {tab === 'map' ? <MarkerTool eid={eid} it={it} rec={rec} meta={meta} setErr={setErr} tabs={tabsEl} /> : <div className="edgrid">
          <div>
            {tabsEl}
            {tab === 'bands' && !rec?.spectral ? <p className="muted">這一株沒有波段小圖。</p>
              : <>
                {tab === 'bands' && <p className="small muted" style={{ margin: '0 0 6px' }}>要看指數或單一波段在葉片上的分布（上色）、在葉片上做標記 → 上面的「指數圖・標記」。</p>}
                <ZoomPic className="view nocross" resetKey={it.id + tab} src={imgUrl(eid, it.id, tab === 'regions' ? 'view.jpg' : tab === 'orig' ? 'original' : tab === 'measure' ? 'measure2.jpg' : 'bands.jpg', it.rev)} /></>}
            <p className="small muted" style={{ margin: '4px 0 0' }}><b>放大</b>：滑鼠滾輪（以游標為中心）或右上角的 ＋／－；放大後按住拖曳來移動。</p>
            <p className="legendline">{tab === 'orig' ? <>這一株切出來的彩色照片，沒有畫外框和上色；背景（不算這一株的部分）是透明的。</> : tab === 'regions'
              ? <><span className="sw g" />算進這株 <span className="sw r" />鄰株 <span className="sw o" />自動切掉的疑似鄰株葉</>
              : tab === 'measure' ? <><span className="sw g" />面積 <span className="sw m" />凸包 <span className="sw w" />周長 <span className="sw y" />寬、高 <span className="sw b" />橢圓（a 長軸、b 短軸） <span className="sw l" />最長跨距（L）；線旁的數字是這一株的數值（像素）</>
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
        </div>}
      </div>
    </div>
  )
}
