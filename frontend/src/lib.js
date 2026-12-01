// Shared non-component helpers for the single-plant mode.
export const api = async (url, opt = {}) => {
  const r = await fetch(url, { headers: opt.body && !(opt.body instanceof FormData) ? { 'Content-Type': 'application/json' } : {}, ...opt })
  if (!r.ok) { let d; try { d = (await r.json()).detail } catch { d = r.statusText } throw new Error(typeof d === 'string' ? d : JSON.stringify(d)) }
  return r.json()
}
export const num = (v, d = 3) => v == null ? '–' : Math.abs(v) >= 1000 ? Math.round(v).toLocaleString() : Number.isInteger(v) ? String(v) : (+v).toFixed(d)
export const pfmt = p => p == null ? '–' : p < 0.001 ? '<0.001' : p.toFixed(3)
export const imgUrl = (eid, id, kind, rev) => `/api/exps/${eid}/images/${id}/${kind}?v=${rev ?? 0}`
export const STATUS = { ok: '通過', check: '待確認', excluded: '排除', error: '錯誤' }

// Recursively read a dropped folder (DataTransferItem.webkitGetAsEntry), keeping relative paths.
export async function filesFromDrop(dt) {
  const items = [...(dt.items || [])].map(i => i.webkitGetAsEntry?.()).filter(Boolean)
  if (!items.length) return [...dt.files].map(f => ({ file: f, path: f.name }))
  const out = []
  const walk = async (entry, prefix) => {
    if (entry.isFile) {
      const f = await new Promise((res, rej) => entry.file(res, rej))
      out.push({ file: f, path: prefix + f.name })
    } else if (entry.isDirectory) {
      const reader = entry.createReader()
      let batch
      do {
        batch = await new Promise((res, rej) => reader.readEntries(res, rej))
        for (const e of batch) await walk(e, prefix + entry.name + '/')
      } while (batch.length)
    }
  }
  for (const e of items) await walk(e, '')
  return out
}
export const isImage = name => /\.(png|jpe?g|webp|tiff?|bmp)$/i.test(name)

// The eight line colours of the charts over time: the dark steps of the chart palette, checked against this app's card
// colour (lightness band, colour-blind separation of neighbours, contrast >= 3:1). Fixed order, never cycled.
export const SERIES = ['#3987e5', '#d95926', '#199e70', '#c98500', '#d55181', '#0ca30c', '#9085e9', '#e66767']
export const shortDate = d => (/^\d{4}-\d{2}-\d{2}$/.test(d) ? d.slice(5) : d)
