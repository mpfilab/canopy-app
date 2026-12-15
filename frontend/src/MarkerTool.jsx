import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { api, num, SERIES } from './lib.js'

// "指數圖・標記" tab of the large plant view (v0.16): one band or index drawn over the plant on a fixed colour scale,
// and markers (point, circle, rectangle, hand-drawn outline) that report what the plant looks like inside them.
// Markers live in pixels of the plant's own picture; the numbers come from the server (backend/markers.py).
// The picture can be zoomed (wheel, buttons) and panned; a marker is moved by its number or its body, and resized by
// the small squares it shows when selected.

const TOOLS = [
  ['move', '選取／移動', '按住標記拖曳就移動；選起來的標記有小方塊可以改大小。放大後按住空白處拖曳是平移'],
  ['point', '點', '點一下：那個位置（3×3 像素）的數值'],
  ['circle', '圓', '按住從圓心往外拖'],
  ['rect', '方框', '按住從一角拖到對角'],
  ['polygon', '外框', '沿著葉緣按住拖一圈（放開就完成），或一個角一個角點、點回第一個角完成'],
  ['stamp', '沿用大小', '選一個之前用過的大小，點一下就放一個一樣大的'],
]
const AUTO_NAME = { point: '點', circle: '圓', rect: '框', polygon: '區域', leaf: '葉' }
const MAX_ZOOM = 24, MAX_VERTEX_HANDLES = 60
const r1 = v => Math.round(v * 10) / 10
const bare = m => { const { stats, ...rest } = m; return rest }
const sizeText = m => m.shape === 'circle' ? `圓 r=${m.r}` : m.shape === 'rect' ? `方框 ${m.w}×${m.h}` : m.shape === 'point' ? '點（3×3）' : `外框 ${m.points.length} 角`
const centre = m => m.shape === 'polygon' ? [m.points.reduce((s, p) => s + p[0], 0) / m.points.length, m.points.reduce((s, p) => s + p[1], 0) / m.points.length] : [m.x, m.y]
const fmtV = (k, v) => v == null ? '–' : k?.startsWith('refl_') ? `${num(v, 2)}%` : num(v, 3)
export const keyLabel = (k, meta) => !k ? '' : k === 'colour' ? '彩色照片' : k.startsWith('refl_') ? `${k.slice(5)} nm 反射率` : (meta?.spectral?.docs?.[k]?.zh || k.toUpperCase())
const inPolygon = (pts, [x, y]) => {
  let inside = false
  for (let i = 0, j = pts.length - 1; i < pts.length; j = i++) {
    const [xi, yi] = pts[i], [xj, yj] = pts[j]
    if ((yi > y) !== (yj > y) && x < (xj - xi) * (y - yi) / (yj - yi) + xi) inside = !inside
  }
  return inside
}
const shapeArea = m => m.shape === 'circle' ? Math.PI * m.r * m.r : m.shape === 'rect' ? m.w * m.h : m.shape === 'point' ? 0 : Math.abs(m.points.reduce((s, p, i) => { const q = m.points[(i + 1) % m.points.length]; return s + p[0] * q[1] - q[0] * p[1] }, 0)) / 2
const shifted = (o, dx, dy) => o.shape === 'polygon' ? { ...o, points: o.points.map(q => [r1(q[0] + dx), r1(q[1] + dy)]) } : { ...o, x: r1(o.x + dx), y: r1(o.y + dy) }

// The colour bar of a value: gradient from low to high with the numbers at both ends and in the middle.
export function ColourBar({ stops, lo, hi, unit = '', height = 14 }) {
  if (!stops || lo == null || hi == null) return null
  const f = v => Math.abs(v) >= 10 ? v.toFixed(1) : Math.abs(v) >= 1 ? v.toFixed(2) : v.toFixed(3)
  return <div className="cbarbox2">
    <div className="cbar2" style={{ height, background: `linear-gradient(90deg, ${stops.join(', ')})` }} />
    <div className="cbar2ticks"><span>{f(lo)}{unit}　低</span><span>{f((lo + hi) / 2)}{unit}</span><span>高　{f(hi)}{unit}</span></div>
  </div>
}

export default function MarkerTool({ eid, it, rec, meta, tabs, setErr = () => {} }) {
  const [info, setInfo] = useState(null)              // {markers, size, has_bands, px_per_cm, plant}
  const [disp, setDisp] = useState(null)              // {display: {key: {cmap, mode, lo, hi, origin}}, cmaps}
  const [idxRows, setIdxRows] = useState([])          // the index formulas in use (name, formula, source)
  const [key, setKey] = useState(null)
  const [map, setMap] = useState(null)                // {url, lo, hi, mode, cmap, key}
  const [tool, setTool] = useState('move')
  const [name, setName] = useState('')
  const [leaf, setLeaf] = useState(false)
  const [tpl, setTpl] = useState(null)                // index into templates
  const [templates, setTemplates] = useState([])
  const [sel, setSel] = useState(null)
  const [draft, setDraft] = useState(null)            // shape being drawn
  const [hover, setHover] = useState(null)            // [x, y] under the pointer (stamp preview)
  const [view, setView] = useState(null)              // the part of the picture on screen {x, y, w, h}; null = all of it
  const [busy, setBusy] = useState(false)
  const [rangeForm, setRangeForm] = useState({ lo: '', hi: '' })
  const [note, setNote] = useState(null)
  const [valTab, setValTab] = useState('idx')
  const svg = useRef(), svg2 = useRef(), drag = useRef(null)
  const [rgbSide, setRgbSide] = useState(() => { try { return localStorage.getItem('canopy.mk.rgb') !== '0' } catch { return true } })      // the colour photo beside the index picture
  const elOf = e => (e?.currentTarget instanceof SVGSVGElement ? e.currentTarget : svg.current)       // the picture the pointer is on (index or colour)
  const iid = it.id

  const loadTemplates = useCallback(() => api(`/api/exps/${eid}/markers`).then(r => setTemplates(r.templates)).catch(() => {}), [eid])
  const loadDisp = useCallback(() => api(`/api/exps/${eid}/display`).then(setDisp).catch(e => setErr(e.message)), [eid]) // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { loadDisp(); loadTemplates(); api('/api/indices').then(r => setIdxRows(r.rows)).catch(() => {}) }, [loadDisp, loadTemplates])
  useEffect(() => {                                    // another plant: its markers; the tool, name and chosen size stay
    setInfo(null); setSel(null); setDraft(null); setNote(null); setView(null)
    api(`/api/exps/${eid}/markers/${iid}`).then(setInfo).catch(e => setErr(e.message))
  }, [eid, iid]) // eslint-disable-line react-hooks/exhaustive-deps

  const keys = useMemo(() => Object.keys(disp?.display ?? {}), [disp])
  const idxKeys = keys.filter(k => !k.startsWith('refl_')), bandKeys = keys.filter(k => k.startsWith('refl_'))
  const plant = info?.plant
  const has = k => k === 'colour' || plant?.values?.[k] != null
  const firstKey = () => (has('ndvi') ? 'ndvi' : idxKeys.find(has) ?? bandKeys.find(has) ?? 'colour')
  useEffect(() => { if (disp && info && (key == null || !has(key))) setKey(info.has_bands ? firstKey() : 'colour') }, [disp, info]) // eslint-disable-line react-hooks/exhaustive-deps
  const shown = info && !info.has_bands ? 'colour' : key
  const d = shown && shown !== 'colour' ? disp?.display?.[shown] : null
  const stamp = d ? `${d.cmap}:${d.mode}:${d.lo}:${d.hi}` : ''
  useEffect(() => {                                    // the picture of the chosen value, with the range it was drawn on
    if (!shown || !info) return
    if (shown === 'colour') { setMap({ key: 'colour', url: `/api/exps/${eid}/images/${iid}/original?v=${it.rev ?? 0}` }); return }
    let dead = false, made = null
    fetch(`/api/exps/${eid}/images/${iid}/map/${shown}.jpg?native=true&v=${it.rev ?? 0}&s=${encodeURIComponent(stamp)}`).then(async r => {
      if (!r.ok) throw new Error('這一株沒有這個數值的圖（波段不夠，或這個波段過曝）')
      const [lo, hi] = (r.headers.get('X-Range') || '').split(',').map(Number)
      made = URL.createObjectURL(await r.blob())
      if (!dead) setMap({ key: shown, url: made, lo, hi, mode: r.headers.get('X-Mode'), cmap: r.headers.get('X-Cmap') })
    }).catch(e => { if (!dead) { setMap({ key: shown, url: null, error: e.message }) } })
    return () => { dead = true; if (made) URL.revokeObjectURL(made) }
  }, [eid, iid, shown, stamp, info?.has_bands, it.rev]) // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { if (d) setRangeForm({ lo: d.lo ?? '', hi: d.hi ?? '' }) }, [stamp]) // eslint-disable-line react-hooks/exhaustive-deps

  const marks = info?.markers ?? []
  const [W, H] = info?.size ?? [100, 100]
  const V = view ?? { x: 0, y: 0, w: W, h: H }
  const zoom = W / V.w
  const fs = Math.max(W, H) / 42 / zoom               // one "label height" in picture units: the same on screen at every zoom
  const labelPos = m => { const [cx, cy] = centre(m); return m.shape === 'point' ? [cx, cy - fs * 0.95] : [cx, cy] }
  const zoomAt = useCallback((factor, at) => setView(v0 => {
    const v = v0 ?? { x: 0, y: 0, w: W, h: H }
    const w = Math.min(W, Math.max(W / MAX_ZOOM, v.w / factor)), h = w * H / W
    if (w >= W) return null
    const [cx, cy] = at ?? [v.x + v.w / 2, v.y + v.h / 2]
    return { x: Math.min(W - w, Math.max(0, cx - (cx - v.x) * w / v.w)), y: Math.min(H - h, Math.max(0, cy - (cy - v.y) * h / v.h)), w, h }
  }), [W, H])
  const pos = e => {
    const el = elOf(e), p = el.createSVGPoint(); p.x = e.clientX; p.y = e.clientY
    const q = p.matrixTransform(el.getScreenCTM().inverse())
    return [r1(q.x), r1(q.y)]
  }
  useEffect(() => {                                    // wheel = zoom about the pointer (the page behind must not scroll)
    const els = [svg.current, svg2.current].filter(Boolean)
    const h = e => { e.preventDefault(); zoomAt(e.deltaY < 0 ? 1.3 : 1 / 1.3, pos(e)) }
    els.forEach(el => el.addEventListener('wheel', h, { passive: false })); return () => els.forEach(el => el.removeEventListener('wheel', h))
  }, [zoomAt, map?.url, !!info, rgbSide]) // eslint-disable-line react-hooks/exhaustive-deps

  const save = async next => {
    setBusy(true)
    try { const r = await api(`/api/exps/${eid}/markers/${iid}`, { method: 'PUT', body: JSON.stringify({ markers: next.map(bare) }) }); setInfo(r); loadTemplates(); return r }
    catch (e) { setErr(e.message); api(`/api/exps/${eid}/markers/${iid}`).then(setInfo).catch(() => {}); return null }
    finally { setBusy(false) }
  }
  const nextName = shape => {
    if (name.trim()) return name.trim()
    const pre = AUTO_NAME[shape === 'polygon' && leaf ? 'leaf' : shape]
    for (let k = 1; ; k++) if (!marks.some(m => m.name === pre + k)) return pre + k
  }
  const add = async m => {
    const r = await save([...marks, m])
    if (r) { const last = r.markers[r.markers.length - 1]; setSel(last.id); setNote(last.stats.px === 0 ? '這個標記裡沒有這一株的像素（放在背景上了）。拖它的編號可以移到葉片上。' : null) }
  }
  const remove = id => { save(marks.filter(m => m.id !== id)); if (sel === id) setSel(null) }
  const rename = (id, v) => { if (v.trim() && v.trim() !== marks.find(m => m.id === id)?.name) save(marks.map(m => (m.id === id ? { ...m, name: v.trim() } : m))) }

  const T = tpl != null ? templates[tpl] : null
  const fromTemplate = (t, [x, y]) => t.shape === 'polygon'
    ? { name: t.name, kind: t.kind, shape: 'polygon', points: t.points.map(p => [r1(p[0] + x), r1(p[1] + y)]) }
    : { name: t.name, kind: t.kind, shape: t.shape, x, y, ...(t.shape === 'circle' ? { r: t.r } : { w: t.w, h: t.h }) }
  const closePolygon = pts => {
    let p = pts
    if (p.length > 300) { const step = Math.ceil(p.length / 300); p = p.filter((_, i) => i % step === 0) }
    setDraft(null)
    if (p.length >= 3) add({ name: nextName('polygon'), kind: leaf ? 'leaf' : 'region', shape: 'polygon', points: p })
  }
  // what is under the pointer: a resize square of the selected marker, a marker's number, or (asked for) a marker's body
  const handlesOf = m => m.shape === 'circle' ? [['r', m.x + m.r, m.y]] : m.shape === 'rect' ? [['c', m.x + m.w / 2, m.y + m.h / 2]]
    : m.shape === 'polygon' && m.points.length <= MAX_VERTEX_HANDLES ? m.points.map((p, i) => [i, p[0], p[1]]) : []
  const hitHandle = p => {
    const m = marks.find(x => x.id === sel)
    const h = m && handlesOf(m).map(([part, x, y]) => [part, Math.hypot(p[0] - x, p[1] - y)]).sort((a, b) => a[1] - b[1])[0]
    return h && h[1] <= fs * 0.5 ? { m, part: h[0] } : null
  }
  const hitLabel = p => marks.map(m => { const [x, y] = labelPos(m); return [m, Math.hypot(p[0] - x, p[1] - y)] })
    .filter(x => x[1] <= fs * 0.75).sort((a, b) => a[1] - b[1])[0]?.[0] ?? null
  const hitBody = p => marks.filter(m => m.shape === 'circle' ? Math.hypot(p[0] - m.x, p[1] - m.y) <= m.r + fs * 0.2
    : m.shape === 'rect' ? Math.abs(p[0] - m.x) <= m.w / 2 + fs * 0.2 && Math.abs(p[1] - m.y) <= m.h / 2 + fs * 0.2
      : m.shape === 'point' ? Math.hypot(p[0] - m.x, p[1] - m.y) <= fs * 0.7 : inPolygon(m.points, p))
    .sort((a, b) => shapeArea(a) - shapeArea(b))[0] ?? null                                                   // the smallest one: a circle inside a leaf outline wins
  const startPan = e => { drag.current = { kind: 'pan', cx: e.clientX, cy: e.clientY, v: V, k: elOf(e).getScreenCTM().a } }
  const down = e => {
    if (!info) return
    elOf(e).setPointerCapture?.(e.pointerId)
    if (e.button === 1) { e.preventDefault(); return startPan(e) }
    if (e.button !== 0 || busy) return
    const p = pos(e)
    if (!draft) {
      const h = hitHandle(p)
      if (h) { drag.current = { kind: 'resize', id: h.m.id, orig: h.m, part: h.part, next: null }; return }
      const m = hitLabel(p) ?? (tool === 'move' ? hitBody(p) : null)
      if (m) { setSel(m.id); drag.current = { kind: 'move', a: p, id: m.id, orig: m, next: null }; return }
    }
    if (tool === 'move') { setSel(null); if (view) startPan(e); return }
    if (tool === 'point') return add({ name: nextName('point'), shape: 'point', x: p[0], y: p[1] })
    if (tool === 'stamp') { if (T) add(fromTemplate(T, p)); else setNote('先在上面選一個要沿用的大小。'); return }
    if (tool === 'circle') { drag.current = { kind: 'circle', a: p }; setDraft({ shape: 'circle', x: p[0], y: p[1], r: 0 }) }
    else if (tool === 'rect') { drag.current = { kind: 'rect', a: p }; setDraft({ shape: 'rect', x: p[0], y: p[1], w: 0, h: 0 }) }
    else if (tool === 'polygon') {
      const pts = draft?.shape === 'polygon' ? draft.points : []
      if (pts.length >= 3 && Math.hypot(p[0] - pts[0][0], p[1] - pts[0][1]) < fs * 0.9) return closePolygon(pts)
      drag.current = { kind: 'polygon', a: p, free: false }
      setDraft({ shape: 'polygon', points: [...pts, p] })
    }
  }
  const live = m => setInfo(i => ({ ...i, markers: i.markers.map(x => (x.id === m.id ? m : x)) }))
  const move = e => {
    if (!info) return
    const g = drag.current
    if (g?.kind === 'pan') {
      const x = Math.min(W - g.v.w, Math.max(0, g.v.x - (e.clientX - g.cx) / g.k)), y = Math.min(H - g.v.h, Math.max(0, g.v.y - (e.clientY - g.cy) / g.k))
      return setView({ ...g.v, x, y })
    }
    const p = pos(e)
    if (tool === 'stamp') setHover(p)
    if (!g) return
    if (g.kind === 'circle') setDraft({ shape: 'circle', x: g.a[0], y: g.a[1], r: r1(Math.hypot(p[0] - g.a[0], p[1] - g.a[1])) })
    else if (g.kind === 'rect') setDraft({ shape: 'rect', x: (g.a[0] + p[0]) / 2, y: (g.a[1] + p[1]) / 2, w: Math.abs(p[0] - g.a[0]), h: Math.abs(p[1] - g.a[1]) })
    else if (g.kind === 'polygon') {
      setDraft(dr => {
        if (!dr) return dr
        const last = dr.points[dr.points.length - 1]
        if (Math.hypot(p[0] - last[0], p[1] - last[1]) < fs * 0.35) return dr
        g.free = true
        return { shape: 'polygon', points: [...dr.points, p] }
      })
    } else if (g.kind === 'move') {
      const dx = p[0] - g.a[0], dy = p[1] - g.a[1]
      if (!g.next && Math.hypot(dx, dy) < fs * 0.12) return
      g.next = shifted(g.orig, dx, dy); live(g.next)
    } else if (g.kind === 'resize') {
      const o = g.orig
      g.next = o.shape === 'circle' ? { ...o, r: Math.max(1, r1(Math.hypot(p[0] - o.x, p[1] - o.y))) }
        : o.shape === 'rect' ? { ...o, w: Math.max(2, r1(2 * Math.abs(p[0] - o.x))), h: Math.max(2, r1(2 * Math.abs(p[1] - o.y))) }
          : { ...o, points: o.points.map((q, i) => (i === g.part ? p : q)) }
      live(g.next)
    }
  }
  const up = e => {
    if (e) elOf(e)?.releasePointerCapture?.(e.pointerId)
    const g = drag.current
    drag.current = null
    if (!g) return
    if (g.kind === 'circle') { const dr = draft; setDraft(null); if (dr && dr.r >= 2) add({ name: nextName('circle'), shape: 'circle', x: dr.x, y: dr.y, r: dr.r }) }
    else if (g.kind === 'rect') { const dr = draft; setDraft(null); if (dr && dr.w >= 2 && dr.h >= 2) add({ name: nextName('rect'), shape: 'rect', x: r1(dr.x), y: r1(dr.y), w: r1(dr.w), h: r1(dr.h) }) }
    else if (g.kind === 'polygon' && g.free && draft?.points.length >= 8) closePolygon(draft.points)          // traced in one stroke
    else if ((g.kind === 'move' || g.kind === 'resize') && g.next) save(marks.map(x => (x.id === g.id ? g.next : x)))
  }
  useEffect(() => {                                    // keys while drawing; arrows typed in a field must not change the plant
    const h = e => {
      const typing = ['INPUT', 'SELECT', 'TEXTAREA'].includes(e.target.tagName)
      if (typing && ['ArrowLeft', 'ArrowRight'].includes(e.key)) { e.stopPropagation(); return }
      if (draft) {
        if (e.key === 'Escape') { e.stopPropagation(); setDraft(null); drag.current = null }
        else if (e.key === 'Enter' && draft.shape === 'polygon') { e.stopPropagation(); closePolygon(draft.points) }
        else if (e.key === 'Backspace' && draft.shape === 'polygon' && !typing) { e.preventDefault(); setDraft(dr => (dr.points.length > 1 ? { ...dr, points: dr.points.slice(0, -1) } : null)) }
      } else if (typing) return
      else if ((e.key === 'Delete' || e.key === 'Backspace') && sel) { e.preventDefault(); remove(sel) }
      else if (e.key === '+' || e.key === '=') zoomAt(1.5)
      else if (e.key === '-') zoomAt(1 / 1.5)
      else if (e.key === '0') setView(null)
    }
    window.addEventListener('keydown', h, true); return () => window.removeEventListener('keydown', h, true)
  })

  const setDisplay = async body => {
    setBusy(true)
    try { const r = await api(`/api/exps/${eid}/display`, { method: 'POST', body: JSON.stringify({ key: shown, ...body }) }); await loadDisp(); if (r.fitted_plants) setNote(`範圍已照這個實驗的 ${r.fitted_plants} 株訂成 ${r.lo} – ${r.hi}。`) }
    catch (e) { setErr(e.message) }
    setBusy(false)
  }
  const shape = (m, k, cls = '') => {
    const common = { className: `mk ${cls}`, vectorEffect: 'non-scaling-stroke' }
    if (m.shape === 'circle') return <circle key={k} cx={m.x} cy={m.y} r={Math.max(m.r, 0.1)} {...common} />
    if (m.shape === 'rect') return <rect key={k} x={m.x - m.w / 2} y={m.y - m.h / 2} width={m.w} height={m.h} {...common} />
    if (m.shape === 'point') return <g key={k}><circle cx={m.x} cy={m.y} r={fs * 0.45} {...common} /><circle cx={m.x} cy={m.y} r={fs * 0.09} className="mkdot" /></g>
    return <polygon key={k} points={m.points.map(p => p.join(',')).join(' ')} {...common} />
  }
  const names = [...new Set([...templates.map(t => t.name), ...marks.map(m => m.name)])]
  const plantV = shown && shown !== 'colour' ? plant?.values?.[shown] : null
  const cm = disp?.cmaps
  const unit = shown?.startsWith('refl_') ? '%' : ''
  const leaves = marks.filter(m => m.kind === 'leaf')
  const ppc = info?.px_per_cm
  const selM = marks.find(m => m.id === sel)
  const pxOnScreen = svg.current ? (svg.current.getScreenCTM()?.a ?? 1) : 1                                  // screen pixels per picture pixel

  const colourUrl = `/api/exps/${eid}/images/${iid}/original?v=${it.rev ?? 0}`
  const both = rgbSide && shown && shown !== 'colour' && !!info?.has_bands
  // one picture with the markers on it; the index picture and the colour photo share the view, so they zoom and move together
  const pane = (ref, href, label) => <div className="mkpane">
    {label && <div className="mkpanelabel">{label}</div>}
    <svg ref={ref} viewBox={`${V.x} ${V.y} ${V.w} ${V.h}`} style={{ aspectRatio: `${W} / ${H}` }} className={`mksvg tool-${tool} ${view ? 'zoomed' : ''}`}
              onPointerDown={down} onPointerMove={move} onPointerUp={up} onPointerCancel={up} onPointerLeave={() => setHover(null)} onDragStart={e => e.preventDefault()} onContextMenu={e => e.preventDefault()}>
              <image href={href} x="0" y="0" width={W} height={H} style={{ imageRendering: pxOnScreen > 2.5 ? 'pixelated' : 'auto', pointerEvents: 'none' }} />
              {marks.map((m, i) => { const [lx, ly] = labelPos(m); return <g key={m.id} className={sel === m.id ? 'sel' : ''}>
                {shape(m, 'a', 'halo')}{shape(m, 'b')}
                <circle cx={lx} cy={ly} r={fs * 0.62} className="mkgrip" style={{ fill: SERIES[i % SERIES.length] }} vectorEffect="non-scaling-stroke"><title>{m.name}：按住拖曳可以移動</title></circle>
                <text x={lx} y={ly} fontSize={fs * 0.85} className="mklabel" textAnchor="middle" dominantBaseline="central">{i + 1}</text></g> })}
              {selM && !draft && handlesOf(selM).map(([part, x, y]) => <rect key={part} x={x - fs * 0.22} y={y - fs * 0.22} width={fs * 0.44} height={fs * 0.44} className="mkhandle" vectorEffect="non-scaling-stroke" />)}
              {draft && <g className="draft">{draft.shape === 'polygon'
                ? <><polyline points={draft.points.map(p => p.join(',')).join(' ')} className="mk" vectorEffect="non-scaling-stroke" /><circle cx={draft.points[0][0]} cy={draft.points[0][1]} r={fs * 0.35} className="mkstart" /></>
                : shape({ ...draft, id: 'draft' }, 'd')}</g>}
              {tool === 'stamp' && T && hover && !drag.current && <g className="draft ghost">{shape({ ...fromTemplate(T, hover), id: 'ghost' }, 'g')}</g>}
            </svg>
  </div>

  return (
    <div className={`edgrid mkgrid ${both ? 'wide' : ''}`}>
      <div>
        {tabs}
        <div className="ctrl" style={{ margin: '0 0 6px' }}>
          <label className="small">看哪一個數值 <select value={shown ?? ''} onChange={e => setKey(e.target.value)} disabled={!info?.has_bands}>
            {idxKeys.some(has) && <optgroup label="光譜指數（用波段反射率算的）">{idxKeys.filter(has).map(k => <option key={k} value={k}>{keyLabel(k, meta)}</option>)}</optgroup>}
            {bandKeys.some(has) && <optgroup label="單一波段的反射率">{bandKeys.filter(has).map(k => <option key={k} value={k}>{k.slice(5)} nm</option>)}</optgroup>}
            <option value="colour">彩色照片（不上色）</option></select></label>
          {info?.has_bands && <label className="chk small" title="指數圖旁邊放同一株的 RGB 彩色照片：一起放大、一起移動，標記兩邊都看得到、都可以畫"><input type="checkbox" checked={rgbSide}
            onChange={e => { setRgbSide(e.target.checked); try { localStorage.setItem('canopy.mk.rgb', e.target.checked ? '1' : '0') } catch { /* private window */ } }} /> 旁邊並排 <b>RGB 彩色照片</b></label>}
          {info && !info.has_bands && <span className="small warnc">這一株沒有波段切圖，所以沒有指數圖；標記只會有面積。</span>}
        </div>
        <div className="seg mktools">{TOOLS.map(([k, t, tip]) => <button key={k} title={tip} className={tool === k ? 'on' : ''} onClick={() => { setTool(k); setDraft(null); setHover(null) }}>{t}</button>)}</div>
        <div className="ctrl" style={{ margin: '0 0 6px' }}>
          {tool === 'stamp' ? <label className="small">沿用哪一個大小 <select value={tpl ?? ''} onChange={e => setTpl(e.target.value === '' ? null : +e.target.value)}>
            <option value="">— 選一個 —</option>{templates.map((t, i) => <option key={i} value={i}>{t.name} · {t.size}（已放在 {t.plants} 株）</option>)}</select></label>
            : tool !== 'move' && <label className="small">名稱 <input className="txt" list="mknames" style={{ width: 130 }} placeholder={`留白 = 自動（${AUTO_NAME[tool === 'polygon' && leaf ? 'leaf' : tool]}1、2…）`} value={name} onChange={e => setName(e.target.value)} />
              <datalist id="mknames">{names.map(n => <option key={n} value={n} />)}</datalist></label>}
          {tool === 'polygon' && <label className="chk small"><input type="checkbox" checked={leaf} onChange={e => setLeaf(e.target.checked)} /> 這個外框是一片葉子</label>}
          <span className="small muted">{TOOLS.find(t => t[0] === tool)[2]}{tool === 'stamp' && !templates.length ? '。這個實驗還沒有圓、方框或外框可以沿用：先畫一個。' : ''}{draft?.shape === 'polygon' ? ` · 已 ${draft.points.length} 個角：Enter 完成、Backspace 退一個、Esc 取消` : ''}</span>
        </div>
        <div className="mkstage">
          {info && map && !map.error && <div className="mkzoom">
            <button className="ghost small" title="縮小（−）" disabled={!view} onClick={() => zoomAt(1 / 1.5)}>－</button>
            <span className="small" title="相對於「整株都在畫面裡」的倍率">{zoom < 1.05 ? '全圖' : `${zoom.toFixed(1)}×`}</span>
            <button className="ghost small" title="放大（+）" disabled={zoom >= MAX_ZOOM - 0.01} onClick={() => zoomAt(1.5)}>＋</button>
            <button className="ghost small" title="回到整株都在畫面裡（0）" disabled={!view} onClick={() => setView(null)}>全圖</button>
          </div>}
          {!info || !map ? <p className="muted">載入中…</p> : map.error ? <p className="warnc">{map.error}</p>
            : <div className={both ? 'mkpair' : ''}>
              {pane(svg, map.url, both ? (shown.startsWith('refl_') ? `${shown.slice(5)} nm 反射率` : keyLabel(shown, meta)) : null)}
              {both && pane(svg2, colourUrl, 'RGB 彩色照片')}
            </div>}
        </div>
        <p className="small muted" style={{ margin: '4px 0 0' }}>{both && <><b>左邊是指數圖，右邊是同一株的 RGB 彩色照片</b>：兩張一起放大、一起移動，標記在哪一張畫都可以。</>}<b>放大</b>：滑鼠滾輪（以游標為中心），或右上角的 ＋／－；放大後用「選取／移動」按住空白處拖曳、或按住滑鼠中鍵拖曳來平移。
          <b>移動標記</b>：按住它的<b>編號</b>拖曳（任何工具都可以）；選起來後拖白色小方塊改大小{selM?.shape === 'polygon' && selM.points.length > MAX_VERTEX_HANDLES ? '（這個外框的角太多，只能整個移動）' : ''}。</p>
        {d && map && !map.error && map.key === shown && <div className="mkscale">
          <ColourBar stops={cm?.[map.cmap]?.stops} lo={map.lo} hi={map.hi} unit={unit} />
          <p className="small" style={{ margin: '4px 0' }}>{map.mode === 'fixed'
            ? <><b>固定範圍</b>：這個實驗的每一株都用同一把尺，所以<b>越紅就是越高</b>，不同植株的顏色可以直接比。超出範圍的像素用最兩端的顏色。</>
            : <><b>這一株自己的範圍</b>（第 2–98 百分位）：看得清楚這一株裡面哪裡高、哪裡低，但<b>不能和別株比顏色</b>。</>}</p>
          <div className="ctrl small" style={{ margin: 0 }}>
            <label>配色 <select value={d.cmap} disabled={busy} onChange={e => setDisplay({ cmap: e.target.value })}>{Object.entries(cm ?? {}).map(([k, v]) => <option key={k} value={k}>{v.zh}</option>)}</select></label>
            <span className="seg" style={{ margin: 0 }}>
              <button className={d.mode === 'fixed' ? 'on' : ''} disabled={busy || d.lo == null} title={d.lo == null ? '這個數值還沒有預設範圍：填最小、最大值，或按「照這個實驗的植株訂」' : ''} onClick={() => setDisplay({ mode: 'fixed' })}>固定範圍</button>
              <button className={d.mode === 'auto' ? 'on' : ''} disabled={busy} onClick={() => setDisplay({ mode: 'auto' })}>這一株自動</button></span>
            <label>最小 <input className="txt num" style={{ width: 70 }} value={rangeForm.lo} onChange={e => setRangeForm({ ...rangeForm, lo: e.target.value })} /></label>
            <label>最大 <input className="txt num" style={{ width: 70 }} value={rangeForm.hi} onChange={e => setRangeForm({ ...rangeForm, hi: e.target.value })} /></label>
            <button className="ghost small" disabled={busy || rangeForm.lo === '' || rangeForm.hi === '' || isNaN(+rangeForm.lo) || isNaN(+rangeForm.hi)} onClick={() => setDisplay({ mode: 'fixed', lo: +rangeForm.lo, hi: +rangeForm.hi })}>套用</button>
            <button className="ghost small" disabled={busy} title="用這個實驗的植株（最多 60 株）：最小的第 2 百分位到最大的第 98 百分位，取整數" onClick={() => setDisplay({ fit: true })}>照這個實驗的植株訂</button>
            {d.origin === 'experiment' && <button className="ghost small" disabled={busy} onClick={() => setDisplay({ reset: true })}>回預設</button>}
          </div>
          <p className="small muted" style={{ margin: '4px 0 0' }}>配色和範圍存在這個實驗裡，換株、下次打開都一樣{d.origin === 'experiment' ? '（目前是這個實驗自己的設定）' : '（目前是預設值）'}。</p>
        </div>}
      </div>
      <div className="side">
        <p className="fname">{rec?.relpath || rec?.filename || it.id}</p>
        {rec && <p>條件 <b>{rec.condition || '未分組'}</b>{plantV != null && <> · 整株 {keyLabel(shown, meta)} <b>{fmtV(shown, plantV)}</b></>}</p>}
        {note && <p className="small warnc">{note}</p>}
        {!marks.length ? <div className="why small"><b>還沒有標記</b><p>選左邊的工具，在圖上點或拖。每個標記會算出裡面<b>屬於這一株的像素</b>的面積、每個波段的反射率和每個指數（平均 ± 標準差）；圈到的黑布不算。</p>
          <p>要在另一株放<b>一樣大</b>的：按「下一株 →」，選「沿用大小」，點一下。同一個名稱的標記會在 ④ 比較的「看標記」排在一起。</p></div>
          : <div className="tablewrap"><table className="mini mktable">
            <thead><tr><th>#</th><th style={{ textAlign: 'left' }}>名稱</th><th style={{ textAlign: 'left' }}>大小（px）</th><th title="形狀裡屬於這一株的像素">面積</th><th>{shown === 'colour' || !shown ? '—' : keyLabel(shown, meta)}<br /><span className="muted">平均 ± SD</span></th><th /></tr></thead>
            <tbody>{marks.map((m, i) => { const s = m.stats || {}; return <tr key={m.id} className={sel === m.id ? 'hit' : ''} onClick={() => setSel(m.id)}>
              <td><span className="mknum" style={{ background: SERIES[i % SERIES.length] }}>{i + 1}</span></td>
              <td style={{ textAlign: 'left' }}><input className="txt mkname" defaultValue={m.name} key={m.id + m.name} onBlur={e => rename(m.id, e.target.value)} onKeyDown={e => { if (e.key === 'Enter') e.target.blur() }} />{m.kind === 'leaf' && <span className="typetag" style={{ marginLeft: 4 }}>葉</span>}</td>
              <td style={{ textAlign: 'left' }}>{sizeText(m)}</td>
              <td>{s.px?.toLocaleString() ?? '–'}{ppc && s.px != null ? <><br /><span className="muted">{num(s.px / ppc / ppc, 2)} cm²</span></> : null}{s.cover != null && s.cover < 0.98 && m.shape !== 'point' ? <><br /><span className="warnc" title="形狀有一部分不在這一株上（背景或別株）">{Math.round(s.cover * 100)}% 在植株上</span></> : null}</td>
              <td>{shown === 'colour' || !shown ? '—' : s.values?.[shown] == null ? <span className="muted">–</span> : <><b>{fmtV(shown, s.values[shown])}</b> <span className="muted">± {num(s.sd?.[shown], shown.startsWith('refl_') ? 2 : 3)}</span></>}</td>
              <td><button className="ghost small" title="刪除這個標記" disabled={busy} onClick={e => { e.stopPropagation(); remove(m.id) }}>✕</button></td></tr> })}</tbody>
          </table></div>}
        {leaves.length > 0 && <p className="small">葉片外框 <b>{leaves.length}</b> 片，合計 {leaves.reduce((a, m) => a + (m.stats?.px || 0), 0).toLocaleString()} px{info?.plant_px ? `（整株 ${info.plant_px.toLocaleString()} px 的 ${Math.round(leaves.reduce((a, m) => a + (m.stats?.px || 0), 0) / info.plant_px * 100)}%）` : ''}。葉片數是你畫了幾片，不是電腦數的。</p>}
        {info?.has_bands && plant && <ValueTable plant={plant} marks={marks} sel={sel} shown={shown} setKey={setKey} idxRows={idxRows} meta={meta} tab={valTab} setTab={setValTab} />}
        {info?.has_bands && plant && <MarkerSpectra marks={marks} sel={sel} plant={plant.values} />}
        <p className="small muted">整株的數值在 Excel 的 <code>per_plant</code> 分頁，標記的數值在 <code>markers</code> 分頁（資料包是 <code>plants.csv</code>、<code>markers.csv</code>）。{ppc ? '' : '這個實驗還沒有比例尺，面積只有像素。'}</p>
      </div>
    </div>
  )
}

// Every number of the whole plant and of each marker: the spectral indices (computed from the band reflectances with
// PlantCV's formulas) or the reflectance of each band. A click on a row draws that value on the plant.
function ValueTable({ plant, marks, sel, shown, setKey, idxRows, meta, tab, setTab }) {
  const bandKeys = Object.keys(plant.values).filter(k => k.startsWith('refl_')).sort((a, b) => a.slice(5) - b.slice(5))
  const byKey = Object.fromEntries(idxRows.map(r => [r.key, r]))
  const idxKeys = [...idxRows.map(r => r.key).filter(k => plant.values[k] != null), ...Object.keys(plant.values).filter(k => !k.startsWith('refl_') && !byKey[k])]
  const missing = Object.entries(plant.not_computed || {})
  const keys = tab === 'idx' ? idxKeys : bandKeys
  const cols = marks.filter(m => m.stats?.n_px)
  const f = (k, v) => v == null ? '–' : k.startsWith('refl_') ? num(v, 2) : num(v, 3)
  return <div className="valbox">
    <div className="ctrl" style={{ margin: '10px 0 4px' }}>
      <b>整株{cols.length ? '與每個標記' : ''}的數值</b>
      <span className="seg" style={{ margin: 0 }}>
        <button className={tab === 'idx' ? 'on' : ''} onClick={() => setTab('idx')}>光譜指數（{idxKeys.length}）</button>
        <button className={tab === 'band' ? 'on' : ''} onClick={() => setTab('band')}>各波段反射率（{bandKeys.length}）</button></span>
    </div>
    {tab === 'idx' && !idxKeys.length ? <div className="why small"><b>這一株算不出任何光譜指數</b>
      <p>這一株只有 <b>{bandKeys.length}</b> 個波段的照片（{bandKeys.map(k => k.slice(5)).join('、')} nm）。光譜指數是用好幾個波段的反射率算的（例如 NDVI 要 680 和 800 nm），這些波段不在裡面。</p>
      <p><b>怎麼補</b>：回到 ① 照片來源 → 整張照片，把同一批拍攝的波段照片也放進來（上傳時勾「一起上傳波段照片（反射光譜）」，或從儀器再匯入一次同一個資料夾）。已經切好的植株不用重切，波段和指數會自動補上。</p></div>
      : <div className="tablewrap valwrap"><table className="mini valtable">
        <thead><tr><th style={{ textAlign: 'left' }}>{tab === 'idx' ? '指數' : '波段'}</th><th title={`整株 ${plant.n_px?.toLocaleString() ?? ''} 個像素的平均`}>整株</th><th className="muted" title="整株像素之間的標準差">SD</th>
          {cols.map(m => <th key={m.id} title={m.name} className={sel === m.id ? 'selcol' : ''}><span className="mknum" style={{ background: SERIES[marks.indexOf(m) % SERIES.length] }}>{marks.indexOf(m) + 1}</span></th>)}</tr></thead>
        <tbody>{keys.map(k => <tr key={k} className={k === shown ? 'hit' : ''} onClick={() => setKey(k)} title={byKey[k] ? `${byKey[k].formula}\n來源：${byKey[k].source}\n點一下：在左邊畫這個數值` : '點一下：在左邊畫這個數值'}>
          <td style={{ textAlign: 'left' }}>{k === shown ? '▶ ' : ''}{tab === 'idx' ? keyLabel(k, meta) : `${k.slice(5)} nm`}{tab === 'band' ? <span className="muted"> %</span> : null}</td>
          <td><b>{f(k, plant.values[k])}</b></td><td className="muted">{f(k, plant.spread?.[k]?.[1])}</td>
          {cols.map(m => <td key={m.id} className={sel === m.id ? 'selcol' : ''} title={m.stats.sd?.[k] != null ? `${m.name}：± ${f(k, m.stats.sd[k])}` : m.name}>{f(k, m.stats.values?.[k])}</td>)}</tr>)}</tbody>
      </table></div>}
    {(tab === 'band' || idxKeys.length > 0) && <p className="small muted" style={{ margin: '4px 0 0' }}>{tab === 'idx'
      ? <>指數是用這一株各波段的反射率、照 <b>PlantCV</b> 的公式算的（每個像素先算，再平均）；公式和來源：滑鼠停在那一列，或看說明第 12 節。<b>點一列</b>，左邊就畫那個指數的彩虹圖，標記表也換成那個指數。</>
      : <>每個波段的平均反射率（%）。<b>點一列</b>，左邊就畫那個波段。</>}
      {plant.dropped_bands?.length > 0 && <> 這一株 {plant.dropped_bands.join('、')} nm 過曝，沒有用。</>}</p>}
    {tab === 'idx' && idxKeys.length > 0 && missing.length > 0 && <details className="small"><summary>算不出來的指數（{missing.length}）</summary>
      <ul className="dots">{missing.map(([k, why]) => <li key={k}><b>{keyLabel(k, meta)}</b>：{String(why)}</li>)}</ul></details>}
  </div>
}

// Reflectance curve of the whole plant (dashed) and of every marker over the instrument's bands.
function MarkerSpectra({ marks, sel, plant }) {
  const bands = Object.keys(plant || {}).filter(k => k.startsWith('refl_')).map(k => +k.slice(5)).sort((a, b) => a - b)
  if (bands.length < 2) return null
  const W = 420, H = 190, L = 38, R = 8, T = 10, B = 28
  const all = marks.flatMap(m => bands.map(b => m.stats?.values?.[`refl_${b}`]).filter(v => v != null)).concat(bands.map(b => plant[`refl_${b}`]).filter(v => v != null))
  const top = Math.max(10, Math.ceil(Math.max(...all) / 10) * 10)
  const X = b => L + (b - bands[0]) / (bands[bands.length - 1] - bands[0]) * (W - L - R), Y = v => T + (1 - v / top) * (H - T - B)
  const line = vals => bands.filter(b => vals?.[`refl_${b}`] != null).map(b => `${X(b).toFixed(1)},${Y(vals[`refl_${b}`]).toFixed(1)}`).join(' ')
  const any = marks.some(m => m.stats?.n_px)
  return <figure className="fig" style={{ margin: '8px 0' }}>
    <svg viewBox={`0 0 ${W} ${H}`} width="100%" role="img" aria-label="整株與每個標記的反射光譜">
      {[0, top / 2, top].map(v => <g key={v}><line x1={L} x2={W - R} y1={Y(v)} y2={Y(v)} stroke="var(--line)" /><text x={L - 5} y={Y(v) + 4} textAnchor="end" fontSize="10" fill="var(--muted)">{v}%</text></g>)}
      {bands.filter((_, i) => bands.length <= 6 || i % 3 === 0 || i === bands.length - 1).map(b => <text key={b} x={X(b)} y={H - 10} textAnchor="middle" fontSize="10" fill="var(--muted)">{b}</text>)}
      <polyline points={line(plant)} fill="none" stroke={any ? 'var(--muted)' : '#7fe0a8'} strokeWidth={any ? 1.5 : 2.2} strokeDasharray={any ? '4 3' : undefined} />
      {!any && bands.map(b => plant[`refl_${b}`] != null && <circle key={b} cx={X(b)} cy={Y(plant[`refl_${b}`])} r="2.6" fill="#7fe0a8" />)}
      {marks.map((m, i) => m.stats?.n_px ? <polyline key={m.id} points={line(m.stats.values)} fill="none" stroke={SERIES[i % SERIES.length]} strokeWidth={sel === m.id ? 3 : 1.6} opacity={sel && sel !== m.id ? 0.45 : 1} /> : null)}
    </svg>
    <figcaption>{any ? '每個標記的反射光譜（顏色 = 表格的編號；灰色虛線 = 整株）。' : '整株的反射光譜（每個波段的平均反射率）。'}橫軸是波長 nm。</figcaption>
  </figure>
}
