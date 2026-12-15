import { useCallback, useEffect, useRef, useState } from 'react'

// A picture that can be enlarged where it stands: wheel = zoom about the pointer, drag = move, buttons at the top right.
// onPick(event) is called for a click that was not a drag (the review step uses it to switch a region on or off);
// the picture's own bounding box follows the zoom, so a caller that maps the click through it needs no change.
const MAX = 12

export default function ZoomPic({ src, className = '', onPick, imgRef, resetKey, alt = '' }) {
  const [t, setT] = useState({ s: 1, x: 0, y: 0 })
  const box = useRef(), own = useRef(), drag = useRef(null)
  const img = imgRef ?? own
  useEffect(() => { setT({ s: 1, x: 0, y: 0 }) }, [resetKey])
  const clamp = (s, x, y) => {
    const w = box.current.clientWidth, h = box.current.clientHeight
    return { s, x: Math.min(0, Math.max(w - w * s, x)), y: Math.min(0, Math.max(h - h * s, y)) }
  }
  const zoomAt = useCallback((f, px, py) => setT(t0 => {
    const s = Math.min(MAX, Math.max(1, t0.s * f))
    if (s <= 1.001) return { s: 1, x: 0, y: 0 }
    const cx = px ?? box.current.clientWidth / 2, cy = py ?? box.current.clientHeight / 2, k = s / t0.s
    return clamp(s, cx - (cx - t0.x) * k, cy - (cy - t0.y) * k)
  }), [])
  useEffect(() => {                                    // the page behind must not scroll while the wheel zooms
    const el = box.current
    const h = e => { e.preventDefault(); const b = el.getBoundingClientRect(); zoomAt(e.deltaY < 0 ? 1.3 : 1 / 1.3, e.clientX - b.left, e.clientY - b.top) }
    el.addEventListener('wheel', h, { passive: false }); return () => el.removeEventListener('wheel', h)
  }, [zoomAt])
  const down = e => { if (e.button > 1) return; drag.current = { x: e.clientX, y: e.clientY, t, moved: false }; box.current.setPointerCapture?.(e.pointerId) }
  const move = e => {
    const d = drag.current
    if (!d) return
    const dx = e.clientX - d.x, dy = e.clientY - d.y
    if (Math.abs(dx) + Math.abs(dy) > 4) d.moved = true
    if (d.moved && d.t.s > 1) setT(clamp(d.t.s, d.t.x + dx, d.t.y + dy))
  }
  const up = e => {
    const d = drag.current
    drag.current = null
    box.current?.releasePointerCapture?.(e.pointerId)
    if (d && !d.moved && e.type === 'pointerup' && !e.target.closest?.('.mkzoom')) onPick?.(e)
  }
  return (
    <div ref={box} className={`zoompic ${t.s > 1 ? 'zoomed' : ''}`} onPointerDown={down} onPointerMove={move} onPointerUp={up} onPointerCancel={up} onDragStart={e => e.preventDefault()}>
      <div className="mkzoom" onPointerDown={e => e.stopPropagation()}>
        <button className="ghost small" title="縮小" disabled={t.s <= 1} onClick={() => zoomAt(1 / 1.5)}>－</button>
        <span className="small">{t.s <= 1.001 ? '全圖' : `${t.s.toFixed(1)}×`}</span>
        <button className="ghost small" title="放大" disabled={t.s >= MAX - 0.01} onClick={() => zoomAt(1.5)}>＋</button>
        <button className="ghost small" title="回到整張都在畫面裡" disabled={t.s <= 1} onClick={() => setT({ s: 1, x: 0, y: 0 })}>全圖</button>
      </div>
      <img ref={img} className={className} src={src} alt={alt} draggable={false}
        style={{ transform: `translate(${t.x}px, ${t.y}px) scale(${t.s})`, transformOrigin: '0 0', imageRendering: t.s > 4 ? 'pixelated' : 'auto' }} />
    </div>
  )
}
