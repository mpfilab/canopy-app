import { useEffect, useMemo, useRef, useState } from 'react'
import ZoomPic from './ZoomPic.jsx'
import { api, num, imgUrl, STATUS } from './lib.js'
import { StepIntro, Tile } from './ui.jsx'

const KEY_TRAITS = ['area', 'solidity', 'hull_area', 'perimeter', 'parts']

export default function StepReview({ exp, images, meta, patchImage, reload, onNext, openGuide, setErr, startId, clearStart }) {
  const counts = useMemo(() => ({
    ok: images.filter(i => i.status === 'ok').length, check: images.filter(i => i.status === 'check').length,
    excluded: images.filter(i => i.status === 'excluded').length, error: images.filter(i => i.status === 'error').length,
  }), [images])
  const [filter, setFilter] = useState(() => (counts.check ? 'check' : 'all'))
  const [queue, setQueue] = useState(null)       // ids being stepped through, fixed when the viewer opens
  const [pos, setPos] = useState(0)
  const shown = images.filter(i => filter === 'all' || i.status === filter)

  const open = (ids, k) => { setQueue(ids); setPos(k) }
  useEffect(() => {                               // opened from the comparison plot
    if (startId) { open(images.map(i => i.id), Math.max(0, images.findIndex(i => i.id === startId))); clearStart() }
  }, [startId]) // eslint-disable-line react-hooks/exhaustive-deps

  if (queue) return <Viewer exp={exp} meta={meta} queue={queue} pos={pos} setPos={setPos} images={images}
    close={() => { setQueue(null); reload() }} patchImage={patchImage} onNext={onNext} openGuide={openGuide} setErr={setErr} />

  const checkIds = images.filter(i => i.status === 'check').map(i => i.id)
  return (
    <section className="card">
      <StepIntro title="② 檢查圈選 Review"
        purpose="電腦已經自動圈出每張照片裡的主角植株。這一步確認圈得對不對：電腦有把握的（綠）可以不看，只有黃框需要你逐張看。"
        steps={[
          <>按 <b>開始逐張確認黃框</b>。每張會告訴你電腦為什麼不確定、你要做什麼。</>,
          <>圈得對就按 <b>✓ 圈得對，下一張</b>（或按 Enter）；圈錯了就在圖上點區塊，切換「算進／不算進」。</>,
          <>照片不能用（拍壞、不是植株）就按 <b>排除這張</b>，它不會進入分析。</>,
        ]} />

      <div className="legend3">
        <button className={`lg lg-check ${filter === 'check' ? 'on' : ''}`} onClick={() => setFilter('check')}>
          <b>{counts.check}</b> 待確認 <span>電腦不確定，請逐張看</span></button>
        <button className={`lg lg-ok ${filter === 'ok' ? 'on' : ''}`} onClick={() => setFilter('ok')}>
          <b>{counts.ok}</b> 通過 <span>電腦有把握；想抽查就點開</span></button>
        <button className={`lg lg-ex ${filter === 'excluded' ? 'on' : ''}`} onClick={() => setFilter('excluded')}>
          <b>{counts.excluded}</b> 排除 <span>不會納入分析</span></button>
        <button className={`lg ${filter === 'all' ? 'on' : ''}`} onClick={() => setFilter('all')}>
          <b>{images.length}</b> 全部 <span>所有照片</span></button>
      </div>

      <div className="ctrl">
        {counts.check > 0
          ? <button onClick={() => open(checkIds, 0)}>開始逐張確認黃框（{counts.check} 張）</button>
          : <><span className="okmsg">✓ 沒有需要確認的照片</span><button onClick={onNext}>下一步 →</button></>}
        <span className="muted small">點任何一張縮圖也可以打開大圖。</span>
      </div>
      {!shown.length && <p className="muted">這個分類沒有照片。</p>}
      <div className="tiles">
        {shown.map((img, k) => <Tile key={img.id} eid={exp.id} img={img} onClick={() => open(shown.map(i => i.id), k)} />)}
      </div>
    </section>
  )
}

function Viewer({ exp, meta, queue, pos, setPos, images, close, patchImage, onNext, openGuide, setErr }) {
  const id = queue[pos]
  const [rec, setRec] = useState(null)
  const [tab, setTab] = useState('regions')
  const [busy, setBusy] = useState(false)
  const [done, setDone] = useState(false)
  const imgRef = useRef()
  useEffect(() => { setDone(false); api(`/api/exps/${exp.id}/images/${id}`).then(setRec).catch(e => setErr(e.message)) }, [id, exp.id, setErr])

  const left = queue.filter(q => images.find(i => i.id === q)?.status === 'check').length
  const apply = r => { setRec(r); patchImage(r.summary) }
  const next = () => (pos < queue.length - 1 ? setPos(pos + 1) : setDone(true))
  const toggleAt = async (x, y) => {
    setBusy(true)
    try { apply(await api(`/api/exps/${exp.id}/images/${id}/toggle`, { method: 'POST', body: JSON.stringify({ x, y }) })) }
    catch (e) { setErr(e.message) } finally { setBusy(false) }
  }
  const onImgClick = e => {
    if (tab !== 'regions' || !rec?.size) return
    const b = imgRef.current.getBoundingClientRect()
    toggleAt((e.clientX - b.left) / b.width * rec.size[1], (e.clientY - b.top) / b.height * rec.size[0])
  }
  const act = async action => {
    const [s] = await api(`/api/exps/${exp.id}/batch`, { method: 'POST', body: JSON.stringify({ ids: [id], action }) })
    patchImage(s)
    return s
  }
  const confirm = async () => { await act('review'); next() }
  const exclude = async () => { await act(rec.excluded ? 'include' : 'exclude'); if (!rec.excluded) next(); else setRec(await api(`/api/exps/${exp.id}/images/${id}`)) }
  const remove = async () => {
    if (!window.confirm(`把這張照片從實驗刪除？\n${rec.relpath}\n\n「排除」只是不納入分析，照片還在；「刪除」會把它從實驗拿掉（檔案先移到主機的回收區，Excel 的 deleted 分頁會留紀錄）。`)) return
    try { await api(`/api/exps/${exp.id}/batch`, { method: 'POST', body: JSON.stringify({ ids: [id], action: 'delete' }) }); close() } catch (e) { setErr(e.message) }
  }
  const reprocess = async params => {
    setBusy(true)
    try { apply(await api(`/api/exps/${exp.id}/images/${id}/params`, { method: 'POST', body: JSON.stringify(params) })) }
    catch (e) { setErr(e.message) } finally { setBusy(false) }
  }
  useEffect(() => {
    const k = e => {
      if (['INPUT', 'SELECT', 'TEXTAREA'].includes(e.target.tagName) || done) return
      if (e.key === 'Enter') { e.preventDefault(); confirm() }
      else if (e.key === 'ArrowRight') next()
      else if (e.key === 'ArrowLeft' && pos > 0) setPos(pos - 1)
      else if (e.key === 'Escape') close()
    }
    window.addEventListener('keydown', k); return () => window.removeEventListener('keydown', k)
  })

  if (done) return (
    <section className="card">
      <div className="panel ok">
        <h2>這一輪看完了 ✓</h2>
        <p>{left ? `還有 ${left} 張待確認（你按了「下一張」跳過）。` : '這一輪的照片都確認過了。'}</p>
        <div className="ctrl"><button className="ghost" onClick={close}>回到縮圖</button><button onClick={onNext}>下一步 →</button></div>
      </div>
    </section>
  )
  const flags = (rec?.flags || []).filter(f => meta?.flag_docs?.[f])
  return (
    <section className="card editor">
      <div className="vbar">
        <button className="ghost" onClick={close}>← 回到縮圖</button>
        <span>第 <b>{pos + 1}</b> / {queue.length} 張 · 待確認還剩 <b>{left}</b> 張</span>
        <span className="muted small">鍵盤：Enter 圈得對並下一張 · ←/→ 上下張 · Esc 回縮圖</span>
      </div>
      {!rec ? <p className="muted">載入中…</p> : <div className="edgrid">
        <div>
          <div className="seg">
            <button className={tab === 'regions' ? 'on' : ''} onClick={() => setTab('regions')}>圈選（可點）</button>
            <button className={tab === 'orig' ? 'on' : ''} onClick={() => setTab('orig')}>原圖</button>
            <button className={tab === 'measure' ? 'on' : ''} onClick={() => setTab('measure')}>量測方式</button>
          </div>
          <ZoomPic imgRef={imgRef} resetKey={id} className={`view ${busy ? 'busy' : ''} ${tab !== 'regions' ? 'nocross' : ''}`}
            src={imgUrl(exp.id, id, tab === 'regions' ? 'view.jpg' : tab === 'orig' ? 'original' : 'measure2.jpg', rec.rev)} onPick={onImgClick} />
          <p className="small muted" style={{ margin: '4px 0 0' }}><b>放大</b>：滑鼠滾輪（以游標為中心）或右上角的 ＋／－；放大後按住拖曳來移動。切到「原圖」看沒有上色的照片，放大的位置會留著，方便對照。</p>
          {tab === 'orig' ? <p className="legendline">這一株切出來的彩色照片，沒有畫外框和上色。要改圈選請回「圈選（可點）」。</p> : tab === 'regions'
            ? <p className="legendline"><span className="sw g" />算進這株 <span className="sw r" />鄰株，不算 <span className="sw o" />自動切掉的疑似鄰株葉，不算
                <br /><b>點圖上任一區塊</b>：算進 ↔ 不算進（每次點擊都會記錄）</p>
            : <p className="legendline"><span className="sw g" />綠色填色 = 面積 <span className="sw m" />洋紅線 = 凸包 <span className="sw w" />白線 = 周長 <span className="sw y" />黃框 = 寬、高 <span className="sw b" />藍色橢圓 = 橢圓長短軸（a、b） <span className="sw l" />橘線 = 最長跨距（L）
                <br /><a href="#" onClick={e => { e.preventDefault(); openGuide('traits') }}>每個數值怎麼量 →</a></p>}
        </div>
        <div className="side">
          <p className="fname">{rec.relpath || rec.filename}</p>
          <p>狀態 <b className={`st-txt-${rec.status}`}>{STATUS[rec.status]}</b>{rec.reviewed && rec.status !== 'excluded' ? '（已確認）' : ''} · 條件 <b>{rec.condition || '未分組'}</b></p>
          {flags.length === 0 && rec.status !== 'excluded' && <div className="why ok"><b>電腦沒有發現問題。</b>確認綠框圈的就是這株植物即可。</div>}
          {flags.map(f => { const d = meta.flag_docs[f]; return (
            <div key={f} className="why"><b>{d.tag} {d.title}</b>
              <p><span className="k">這是什麼意思</span>{d.meaning}</p>
              <p><span className="k">你要做什麼</span>{d.action}</p></div>) })}
          {rec.traits?.parts > 1 && <div className="why"><b>算進的部分有 {rec.traits.parts} 塊不相連</b>
            <p>周長會偏大；也可能誤加了別的東西。請確認綠色區塊都屬於這株。</p></div>}
          {rec.error && <div className="why"><b>錯誤</b><p>{rec.error}</p></div>}
          <div className="bigbtns">
            <button onClick={confirm} disabled={busy}>✓ 圈得對，下一張</button>
            <button className="ghost" onClick={exclude}>{rec.excluded ? '恢復這張（納入分析）' : '✗ 這張不要用（排除）'}</button>
            <button className="ghost" onClick={() => setPos(pos - 1)} disabled={pos === 0}>← 上一張</button>
            <button className="ghost danger" onClick={remove}>🗑 刪除這張</button>
          </div>
          <table className="mini"><tbody>{rec.traits && KEY_TRAITS.map(k => <tr key={k}>
            <td style={{ textAlign: 'left' }}>{meta?.labels?.[k] ?? k}<span className="tip">ⓘ<span>{meta?.trait_docs?.[k]?.how}</span></span></td>
            <td>{num(rec.traits[k])}</td></tr>)}</tbody></table>
          <details><summary className="small">區塊清單（進階）</summary>
            <table className="mini"><thead><tr><th>#</th><th>電腦的判斷</th><th>面積 px</th><th>算進</th></tr></thead>
              <tbody>{(rec.regions || []).map(r => <tr key={r.id} onClick={() => toggleAt(r.cx, r.cy)} style={{ cursor: 'pointer' }}>
                <td>{r.id}</td><td style={{ textAlign: 'left' }}>{ROLE[r.role]}{Object.keys(r.cut || {}).length ? ' ✂' : ''}</td>
                <td>{r.area.toLocaleString()}</td><td>{r.included ? '✅' : '—'}</td></tr>)}</tbody></table>
            <p className="small muted">點一列也可以切換。✂ = 碰到畫面裁切線。</p>
          </details>
          <details><summary className="small">自動切開的結果不對？重新分析（進階）</summary>
            <p className="small">電腦只在植株被畫面切到時，才會在細窄處把黏在一起的葉子切開（opening 直徑 {rec.used_params?.split_px ?? 41} px）。</p>
            <div className="ctrl">
              <button className="ghost" onClick={() => reprocess({ split_px: 0 })}>不要切開</button>
              <button className="ghost" onClick={() => reprocess({ split_px: 61 })}>切得更積極（61 px）</button>
              <button className="ghost" onClick={() => reprocess({})}>恢復預設</button>
            </div>
            <p className="small muted">重新分析會清掉這張的點擊修改。</p>
          </details>
          {rec.edits?.length > 0 && <details><summary className="small">修改紀錄（{rec.edits.length}）</summary>
            <ul className="small">{rec.edits.map((e, k) => <li key={k}>{e.t.replace('T', ' ')} · {EDIT[e.action] ?? e.action}{e.region ? ` #${e.region}` : ''}{e.value !== undefined && typeof e.value !== 'object' ? ` → ${e.value}` : ''}</li>)}</ul></details>}
        </div>
      </div>}
    </section>
  )
}
const ROLE = { target: '主角（目標株）', piece: '主角的一部分', neighbour: '鄰株', split_neighbour: '疑似鄰株葉（自動切開）' }
const EDIT = { include: '加入區塊', exclude: '移除區塊', set_condition: '指定條件', set_excluded: '排除設定', set_reviewed: '確認', params: '重新分析' }
