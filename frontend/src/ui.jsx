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
export function PlantStrip({ eid, imgs, onOpen }) {
  if (!imgs.length) return <p className="muted small">（沒有照片）</p>
  return (
    <div className="strip">
      {imgs.map((im, k) => <button key={im.id} className={`pthumb ${im.flagged ? 'flag' : ''} ${im.lowerBound ? 'lowb' : ''}`} onClick={() => onOpen(k)} title={im.title || im.label}>
        <img loading="lazy" src={imgUrl(eid, im.id, 'crop.jpg', im.rev)} alt={im.label} />
        <span className="plab">{im.label}</span>{im.sub != null && <span className="psub">{im.sub}</span>}
      </button>)}
    </div>
  )
}
