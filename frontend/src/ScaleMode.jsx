import { useCallback, useEffect, useLayoutEffect, useRef, useState } from 'react'
import { api, num } from './lib.js'
import { StepIntro } from './ui.jsx'

// Scale calibration: a photo of a ruler -> px per cm. Profiles are kept on the server and reused by experiments.
const COLORS = ['#ffd43b', '#4dabf7', '#ff8787', '#69db7c', '#da77f2', '#ffa94d']
const ZOOMS = [0.125, 0.25, 0.5, 1, 2, 4, 8]
const LOUPE = 170
const store = { get: k => { try { return localStorage.getItem(k) } catch { return null } }, set: (k, v) => { try { localStorage.setItem(k, v) } catch { /* private window */ } } }
// a segment whose real length has not been typed yet (length_cm == null) is a draft: shown, never saved
const plain = s => s.filter(q => q.length_cm != null).map(({ x1, y1, x2, y2, length_cm }) => ({ x1, y1, x2, y2, length_cm }))
const withDrafts = (saved, prev) => [...saved, ...prev.filter(q => q.length_cm == null)]
const pxOf = s => Math.hypot(s.x2 - s.x1, s.y2 - s.y1)
const pct = d => Math.abs(d) < 0.05 ? '0.0%' : `${d > 0 ? '+' : ''}${d.toFixed(1)}%`

export default function ScaleMode({ openGuide }) {
  const [info, setInfo] = useState(null)
  const [cid, setCid] = useState(() => store.get('canopy.calib') || '')
  const [err, setErr] = useState(null)
  const [name, setName] = useState('')
  const [file, setFile] = useState(null)
  const [busy, setBusy] = useState(false)
  const [fkey, setFkey] = useState(0)
  const refresh = useCallback(() => api('/api/calibs').then(setInfo).catch(e => setErr(e.message)), [])
  useEffect(() => { refresh() }, [refresh])
  const pick = id => { setCid(id); store.set('canopy.calib', id) }
  const calibs = info?.calibs ?? []
  const cur = calibs.find(c => c.id === cid)
  const put = useCallback(c => setInfo(I => I && ({ ...I, calibs: I.calibs.map(x => x.id === c.id ? c : x) })), [])
  const create = async () => {
    const fd = new FormData(); fd.append('file', file); fd.append('name', name.trim())
    setBusy(true)
    try { const c = await api('/api/calibs', { method: 'POST', body: fd }); setName(''); setFile(null); setFkey(k => k + 1); await refresh(); pick(c.id) }
    catch (e) { setErr(e.message) } finally { setBusy(false) }
  }
  const remove = async c => {
    const used = c.used_by?.length ? `\n有 ${c.used_by.length} 個實驗用過它：那些實驗會保留當時的數值。` : ''
    if (!window.confirm(`刪除校正檔「${c.name}」和它的照片？這個動作無法復原。${used}`)) return
    try { await api(`/api/calibs/${c.id}`, { method: 'DELETE' }); pick(''); refresh() } catch (e) { setErr(e.message) }
  }

  return (
    <div className="single">
      {err && <div className="msg errbar" onClick={() => setErr(null)}>⚠️ {err}（點一下關閉）</div>}
      <section className="card">
        <StepIntro title="比例尺校正 Scale calibration"
          purpose="用一張有尺的照片量出「1 公分是幾個像素」，存成校正檔。之後每個實驗選用它，面積和長度就會多出 cm²、cm 的數值。"
          steps={[
            <>用<b>同一台相機、同樣的高度和解析度</b>拍一張有尺的照片。尺平放在盆面的高度，不要傾斜。</>,
            <>上傳照片，在尺上<b>點兩個刻度</b>（例如 0 和 20 cm），再填這一段實際是幾公分。</>,
            <>換個位置和方向<b>多量幾段</b>（中央和邊緣、橫的和直的）。各段的結果應該差不多；差很多代表鏡頭邊緣變形或尺沒放平。</>,
            <>到「單株」的 <b>④ 比較與匯出</b>，在「比例尺」選這個校正檔。</>,
          ]} />
        <p className="small muted">比例尺只在尺所在的那個平面準確：葉片長高、離鏡頭更近，就會被量得偏大。填了相機距離，下方會估計偏差多少。{' '}
          <a href="#" onClick={e => { e.preventDefault(); openGuide('scale') }}>詳細說明 →</a></p>
      </section>

      <div className="scalegrid">
        <section className="card">
          <h2>校正檔</h2>
          <div className="callist">
            {info && !calibs.length && <p className="muted small">還沒有校正檔。在下面上傳一張有尺的照片。</p>}
            {calibs.map(c => <button key={c.id} className={`calitem ${c.id === cid ? 'on' : ''}`} onClick={() => pick(c.id)}>
              {c.name}
              <small>{c.px_per_cm ? `${num(c.px_per_cm, 2)} px/cm · 量了 ${c.n_segments} 段` : '還沒有量'} · {c.created.slice(0, 10)}</small>
            </button>)}
          </div>
          <h2 style={{ marginTop: 18 }}>新增</h2>
          <input className="txt" style={{ width: '100%' }} value={name} placeholder="名稱，例如 溫室相機 2026-06" onChange={e => setName(e.target.value)} />
          <input key={fkey} type="file" accept=".png,.jpg,.jpeg,.webp,.tif,.tiff,.bmp" style={{ margin: '10px 0', maxWidth: '100%' }}
            onChange={e => setFile(e.target.files?.[0] ?? null)} />
          <button disabled={!name.trim() || !file || busy} onClick={create}>{busy ? '上傳中…' : '上傳有尺的照片'}</button>
          <p className="small muted">可用 PNG、JPG、TIFF、WebP、BMP。儀器的 16-bit 灰階波段圖也可以，顯示時會自動調亮。</p>
        </section>

        {cur ? <Editor key={cur.id} calib={cur} info={info} onSaved={put} onDelete={() => remove(cur)} setErr={setErr} />
          : <section className="card"><p className="muted">{calibs.length ? '← 選一個校正檔，或新增一個。' : '上傳照片後，在這裡點選尺上的刻度。'}</p></section>}
      </div>
    </div>
  )
}

function Editor({ calib, info, onSaved, onDelete, setErr }) {
  const W = calib.image.width, H = calib.image.height
  const src = `/api/calibs/${calib.id}/image`
  const [segs, setSegs] = useState(calib.segments)        // local copy: follows the pointer while dragging
  const [pending, setPending] = useState(null)            // first point of a segment being drawn
  const [cursor, setCursor] = useState(null)              // {x, y} image px + {sx, sy} position inside the viewer
  const [zoom, setZoom] = useState(null)                  // null = fit the whole photo
  const [fit, setFit] = useState(null)
  const [sel, setSel] = useState(null)                    // {i, end} endpoint that the arrow keys move
  const [lastLen, setLastLen] = useState(() => calib.segments.at(-1)?.length_cm ?? null)   // offered for the next segment; the first one must be typed
  const box = useRef(null), svg = useRef(null), drag = useRef(null), centre = useRef(null), timer = useRef(null)
  const segsRef = useRef(segs); segsRef.current = segs
  const calibRef = useRef(calib); calibRef.current = calib
  useEffect(() => { if (!drag.current) setSegs(prev => withDrafts(calib.segments, prev)) }, [calib])
  const draft = segs.findIndex(q => q.length_cm == null)

  useLayoutEffect(() => {
    const el = box.current
    const measure = () => setFit(Math.min((el.clientWidth - 2) / W, (el.clientHeight - 2) / H))
    measure()
    const ro = new ResizeObserver(measure); ro.observe(el)
    return () => ro.disconnect()
  }, [W, H])
  const z = zoom ?? fit ?? 0.1
  // centre.current = {x, y: photo px ; sx, sy: where in the viewer that point should sit} — applied after a zoom change
  const place = () => {
    const el = box.current, c = centre.current
    if (!c) return
    el.scrollLeft = c.x * (zoom ?? fit) - c.sx; el.scrollTop = c.y * (zoom ?? fit) - c.sy
    centre.current = null
  }
  useLayoutEffect(place, [z]) // eslint-disable-line react-hooks/exhaustive-deps
  const zoomTo = (nz, at) => {
    const el = box.current, b = el.getBoundingClientRect(), r = svg.current.getBoundingClientRect()
    centre.current = at ?? { x: (b.left + el.clientWidth / 2 - r.left) / z, y: (b.top + el.clientHeight / 2 - r.top) / z, sx: el.clientWidth / 2, sy: el.clientHeight / 2 }
    if ((nz ?? fit) === z) place(); else setZoom(nz)
  }
  const stepZoom = (d, at) => { const k = d > 0 ? ZOOMS.find(v => v > z * 1.01) : [...ZOOMS].reverse().find(v => v < z * 0.99); if (k) zoomTo(k, at) }
  // Ctrl / ⌘ + wheel (or a trackpad pinch) zooms around the cursor; a plain wheel scrolls as usual
  const wheel = useRef(null)
  wheel.current = e => {
    if (!(e.ctrlKey || e.metaKey)) return
    e.preventDefault()
    const now = Date.now()
    if (now - (wheel.last ?? 0) < 140) return
    wheel.last = now
    stepZoom(e.deltaY < 0 ? 1 : -1, toImg(e))
  }
  useEffect(() => {
    const el = box.current, h = e => wheel.current(e)
    el.addEventListener('wheel', h, { passive: false })
    return () => el.removeEventListener('wheel', h)
  }, [])
  // jump to one end of a segment at 400 % so it can be dragged or nudged onto the tick
  const focusEnd = (i, end) => {
    const q = segs[i], el = box.current
    setSel({ i, end }); el.focus({ preventScroll: true })
    zoomTo(Math.max(z, 4), { x: end === 1 ? q.x1 : q.x2, y: end === 1 ? q.y1 : q.y2, sx: el.clientWidth / 2, sy: el.clientHeight / 2 })
    el.scrollIntoView({ block: 'nearest' })
  }

  const save = useCallback(async body => {
    try { onSaved(await api(`/api/calibs/${calibRef.current.id}`, { method: 'PATCH', body: JSON.stringify(body) })) }
    catch (e) { setErr(e.message); setSegs(prev => withDrafts(calibRef.current.segments, prev)) }
  }, [onSaved, setErr])
  const saveSegs = s => { setSegs(s); save({ segments: plain(s) }) }
  const toImg = e => {
    const r = svg.current.getBoundingClientRect(), b = box.current.getBoundingClientRect()
    return { x: Math.min(W, Math.max(0, (e.clientX - r.left) / r.width * W)), y: Math.min(H, Math.max(0, (e.clientY - r.top) / r.height * H)),
      sx: e.clientX - b.left, sy: e.clientY - b.top }
  }
  const moveEnd = (list, i, end, x, y) => list.map((s, k) => k !== i ? s : end === 1 ? { ...s, x1: x, y1: y } : { ...s, x2: x, y2: y })

  const onMove = e => {
    const p = toImg(e); setCursor(p)
    const d = drag.current
    if (d) { d.moved = true; setSegs(moveEnd(segsRef.current, d.i, d.end, p.x, p.y)) }
  }
  const onClick = e => {
    const p = toImg(e)
    box.current.focus({ preventScroll: true })
    if (draft >= 0) { setErr(`先在下方表格填第 ${draft + 1} 段的實際長度（幾公分），再量下一段。`); return }
    if (!pending) { setPending({ x: p.x, y: p.y }); setSel(null); return }
    if (Math.hypot(p.x - pending.x, p.y - pending.y) < 2) return
    setSegs([...segs, { x1: pending.x, y1: pending.y, x2: p.x, y2: p.y, length_cm: null }])
    setSel({ i: segs.length, end: 2 }); setPending(null)
  }
  const grab = (e, i, end) => {
    e.stopPropagation(); e.currentTarget.setPointerCapture(e.pointerId)
    drag.current = { i, end, moved: false }; setSel({ i, end }); setPending(null); box.current.focus({ preventScroll: true })
  }
  const drop = () => { const d = drag.current; drag.current = null; if (d?.moved) save({ segments: plain(segsRef.current) }) }
  const onKey = e => {
    if (e.key === 'Escape') { setPending(null); return }
    if (e.key === '+' || e.key === '=' || e.key === '-') { e.preventDefault(); stepZoom(e.key === '-' ? -1 : 1, cursor ?? undefined); return }
    const dir = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] }[e.key]
    if (!dir || !sel || !segs[sel.i]) return
    e.preventDefault()
    const st = e.shiftKey ? 0.2 : 1, s = segs[sel.i]
    const x = Math.min(W, Math.max(0, (sel.end === 1 ? s.x1 : s.x2) + dir[0] * st)), y = Math.min(H, Math.max(0, (sel.end === 1 ? s.y1 : s.y2) + dir[1] * st))
    const next = moveEnd(segs, sel.i, sel.end, x, y)
    setSegs(next); clearTimeout(timer.current); timer.current = setTimeout(() => save({ segments: plain(next) }), 500)
  }
  useEffect(() => () => clearTimeout(timer.current), [])

  const mean = calib.px_per_cm
  const L = Math.max(4, z * 2)
  const u = 1 / z                                     // one screen pixel in photo pixels
  const loupeLeft = cursor && cursor.sx > (box.current?.clientWidth ?? 0) - LOUPE - 40 && cursor.sy < LOUPE + 40

  return (
    <section className="card editor">
      <div className="ctrl" style={{ marginTop: 0 }}>
        <label>名稱 <input className="txt" key={calib.name} defaultValue={calib.name} style={{ width: 240 }}
          onBlur={e => e.target.value.trim() && e.target.value.trim() !== calib.name && save({ name: e.target.value })} /></label>
        <span className="small muted">照片 {calib.image.filename} · {W} × {H} px{calib.image.stretched_for_display ? ' · 16-bit，顯示時已調亮' : ''}</span>
        <button className="ghost" style={{ marginLeft: 'auto' }} onClick={onDelete}>刪除這個校正檔</button>
      </div>

      <div className="stat" style={{ marginTop: 12 }}>
        <div><b>{mean ? num(mean, 2) : '–'}</b><small>px / cm</small></div>
        <div><b>{mean ? num(10 / mean, 3) : '–'}</b><small>mm / px</small></div>
        <div><b>{calib.n_segments}</b><small>量了幾段</small></div>
        <div><b className={calib.spread_pct > (info?.spread_warn ?? 2) ? 'orange' : ''}>{calib.spread_pct == null ? '–' : `${calib.spread_pct.toFixed(1)}%`}</b><small>各段相差</small></div>
        {mean && <div><b>{num(W / mean, 1)} × {num(H / mean, 1)}</b><small>整張照片 cm</small></div>}
      </div>
      {calib.warnings.map((w, k) => <p key={k} className="small warnc">⚠️ {w}</p>)}

      <div className="zoombar">
        <span className="muted">縮放</span>
        <button className="ghost" onClick={() => stepZoom(-1)}>−</button>
        <b style={{ minWidth: 52, textAlign: 'center' }}>{Math.round(z * 100)}%</b>
        <button className="ghost" onClick={() => stepZoom(1)}>＋</button>
        <button className="ghost" onClick={() => zoomTo(null)}>整張</button>
        <button className="ghost" onClick={() => zoomTo(1)}>100%</button>
        <button className="ghost" onClick={() => zoomTo(4)}>400%</button>
        <span className="small muted">
          {draft >= 0 ? `在下方表格填第 ${draft + 1} 段的實際長度` : pending ? '再點第二個刻度（Esc 取消）' : '點尺上的第一個刻度'}
          {cursor && <> · 游標 ({Math.round(cursor.x)}, {Math.round(cursor.y)})</>}
          {pending && cursor && <> · 這一段 {num(Math.hypot(cursor.x - pending.x, cursor.y - pending.y), 1)} px</>}
        </span>
      </div>

      <div className="viewer">
        <div className="viewbox" ref={box} tabIndex={0} onKeyDown={onKey} onPointerLeave={() => !drag.current && setCursor(null)}>
          <div className="viewinner" style={{ width: W * z, height: H * z }}>
            <img src={src} alt={calib.image.filename} draggable={false} />
            <svg ref={svg} viewBox={`0 0 ${W} ${H}`} onPointerMove={onMove} onClick={onClick} onPointerUp={drop} onPointerCancel={drop}>
              {segs.map((s, i) => {
                const col = COLORS[i % COLORS.length], mx = (s.x1 + s.x2) / 2, my = (s.y1 + s.y2) / 2
                return <g key={i}>
                  <line x1={s.x1} y1={s.y1} x2={s.x2} y2={s.y2} stroke="#000" strokeWidth={4} vectorEffect="non-scaling-stroke" opacity=".45" pointerEvents="none" />
                  <line x1={s.x1} y1={s.y1} x2={s.x2} y2={s.y2} stroke={col} strokeWidth={1.5} vectorEffect="non-scaling-stroke" pointerEvents="none" />
                  <text x={mx} y={my - 10 * u} fontSize={14 * u} fill={col} stroke="#000" strokeWidth={3 * u} paintOrder="stroke" textAnchor="middle" pointerEvents="none">
                    #{i + 1} · {s.length_cm ?? '?'} cm</text>
                  {[1, 2].map(end => {
                    const x = end === 1 ? s.x1 : s.x2, y = end === 1 ? s.y1 : s.y2, on = sel?.i === i && sel.end === end
                    return <g key={end} style={{ cursor: 'grab' }} onPointerDown={e => grab(e, i, end)} onClick={e => e.stopPropagation()}>
                      <circle cx={x} cy={y} r={9 * u} fill="transparent" stroke="#000" strokeWidth={4} vectorEffect="non-scaling-stroke" opacity=".45" />
                      <circle cx={x} cy={y} r={9 * u} fill="transparent" stroke={on ? '#fff' : col} strokeWidth={on ? 2.5 : 1.5} vectorEffect="non-scaling-stroke" />
                      <path d={`M${x - 3 * u} ${y}H${x + 3 * u}M${x} ${y - 3 * u}V${y + 3 * u}`} stroke={col} strokeWidth={1} vectorEffect="non-scaling-stroke" />
                    </g>
                  })}
                </g>
              })}
              {pending && <>
                {cursor && <line x1={pending.x} y1={pending.y} x2={cursor.x} y2={cursor.y} stroke="#fff" strokeWidth={1.5} strokeDasharray="6 4" vectorEffect="non-scaling-stroke" pointerEvents="none" />}
                <circle cx={pending.x} cy={pending.y} r={9 * u} fill="none" stroke="#fff" strokeWidth={2} vectorEffect="non-scaling-stroke" pointerEvents="none" />
              </>}
            </svg>
          </div>
        </div>
        {cursor && <div className="loupe" style={{ [loupeLeft ? 'left' : 'right']: 22, backgroundImage: `url(${src})`, backgroundSize: `${W * L}px ${H * L}px`,
          backgroundPosition: `${LOUPE / 2 - cursor.x * L}px ${LOUPE / 2 - cursor.y * L}px` }} />}
      </div>
      <p className="small muted">先大概點在刻度上，再按表格裡的「起點／終點」放大到 400% 微調：拖曳圓圈，或用方向鍵每次移動 1 像素（按住 Shift 是 0.2 像素）。Ctrl＋滾輪（觸控板雙指縮放）也可以縮放。右上角是游標位置的放大鏡。</p>

      <div className="tbl" style={{ maxHeight: 'none' }}><table>
        <thead><tr><th style={{ textAlign: 'left' }}>段</th><th>像素長度</th><th>實際長度 (cm)</th><th>px / cm</th><th>和整體差多少</th><th>放大微調</th><th></th></tr></thead>
        <tbody>
          {!segs.length && <tr><td colSpan={7} style={{ textAlign: 'left' }} className="muted">還沒有量。在照片的尺上點兩個刻度。</td></tr>}
          {segs.map((s, i) => {
            const px = pxOf(s), isDraft = s.length_cm == null, ppc = s.length_cm > 0 ? px / s.length_cm : null
            return <tr key={i} className={isDraft ? 'draftrow' : ''}>
              <td style={{ textAlign: 'left' }}><span className="swatch" style={{ background: COLORS[i % COLORS.length] }} />#{i + 1}</td>
              <td>{num(px, 1)}</td>
              <td><input className="txt num" type="number" step="0.1" min="0" key={`${i}:${s.length_cm}`} defaultValue={s.length_cm ?? lastLen ?? ''}
                placeholder="幾公分？" autoFocus={isDraft} onFocus={e => e.target.select()}
                onKeyDown={e => e.key === 'Enter' && e.target.blur()}
                onBlur={e => { const v = +e.target.value
                  if (!(v > 0)) { if (!isDraft) { e.target.value = s.length_cm; setErr('實際長度要大於 0 cm') } return }
                  if (v !== s.length_cm) { setLastLen(v); saveSegs(segs.map((q, k) => k === i ? { ...q, length_cm: v } : q)) } }} />
                {isDraft && <span className="small warnc"> ← 這一段實際是幾公分？填了才會計算</span>}</td>
              <td>{ppc ? num(ppc, 2) : '–'}</td>
              <td>{ppc && mean && calib.n_segments > 1 ? pct((ppc / mean - 1) * 100) : '–'}</td>
              <td><button className="ghost" style={{ padding: '2px 8px' }} onClick={() => focusEnd(i, 1)}>起點</button>{' '}
                <button className="ghost" style={{ padding: '2px 8px' }} onClick={() => focusEnd(i, 2)}>終點</button></td>
              <td><button className="ghost" style={{ padding: '2px 10px' }} onClick={() => { setSel(null); saveSegs(segs.filter((_, k) => k !== i)) }}>刪除</button></td>
            </tr>
          })}
        </tbody>
      </table></div>

      <div className="settings3" style={{ marginTop: 14 }}>
        <div className="setbox">
          <h4>相機到尺的距離（選填）</h4>
          <label className="small"><input className="txt num" type="number" step="1" min="0" key={String(calib.camera_distance_cm)} defaultValue={calib.camera_distance_cm ?? ''} placeholder="未填"
            onKeyDown={e => e.key === 'Enter' && e.target.blur()}
            onBlur={e => { const v = e.target.value === '' ? null : +e.target.value; if (v !== calib.camera_distance_cm) save({ camera_distance_cm: v }) }} /> cm</label>
          {calib.height_bias.length > 0 ? <table className="mini" style={{ marginTop: 8 }}><tbody>
            <tr><td style={{ textAlign: 'left' }}>葉片高出尺的平面</td><td>長度偏大</td><td>面積偏大</td></tr>
            {calib.height_bias.map(b => <tr key={b.height_cm}><td style={{ textAlign: 'left' }}>{b.height_cm} cm</td><td>+{b.length_pct}%</td><td>+{b.area_pct}%</td></tr>)}
          </tbody></table> : <p className="small muted">填了之後會估計：植株長高、離鏡頭更近時，會被量得偏大多少。</p>}
        </div>
        <div className="setbox">
          <h4>備註</h4>
          <textarea className="txt" rows={4} style={{ width: '100%' }} key={calib.notes} defaultValue={calib.notes} placeholder="例如：哪一台相機、哪個架子、尺放在哪個高度"
            onBlur={e => e.target.value !== calib.notes && save({ notes: e.target.value })} />
        </div>
        <div className="setbox">
          <h4>誰在用這個校正檔</h4>
          {calib.used_by.length ? <ul className="small" style={{ margin: 0, paddingLeft: 18 }}>{calib.used_by.map(e => <li key={e.id}>{e.name}
            {e.px_per_cm !== mean && <span className="orange">（套用時是 {e.px_per_cm} px/cm；到該實驗的 ④ 重新套用）</span>}</li>)}</ul>
            : <p className="small muted">還沒有實驗選用。到「單株」的 ④ 比較與匯出選它。</p>}
          <p className="small muted">實驗套用時會記下當時的數值；之後這裡重新量，已套用的實驗不會自動改變。</p>
        </div>
      </div>
      <details><summary className="small">數值怎麼算</summary>
        <ul className="small">{Object.entries(info?.formulas ?? {}).map(([k, v]) => <li key={k}>{v}</li>)}</ul></details>
    </section>
  )
}
