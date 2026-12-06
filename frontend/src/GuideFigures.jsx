// Explanatory drawings of the guide page. They are schematics (fixed shapes, no data of the experiment);
// the measurement picture of each plant ("量測方式" tab) and "看光譜" show the real thing.

const ELL = '#3cc8ff'                                        // same blue as the ellipse on the measurement picture

// Four ellipses with the same long axis: what an eccentricity value looks like.
export function EccentricityFigure() {
  const rows = [[0, '正圓'], [0.6, '看起來還很圓'], [0.8, '明顯拉長'], [0.95, '細長']]
  const W = 640, a = 54
  return (
    <figure className="fig">
      <div className="figscroll"><svg viewBox={`0 0 ${W} 182`} width="100%" style={{ maxWidth: 700 }} role="img" aria-label="離心率 0、0.6、0.8、0.95 的橢圓">
        {rows.map(([e, word], i) => {
          const cx = 80 + i * 160, cy = 78, b = a * Math.sqrt(1 - e * e)
          return <g key={e}>
            <ellipse cx={cx} cy={cy} rx={a} ry={b} fill="none" stroke={ELL} strokeWidth="2.5" />
            <line x1={cx - a} x2={cx + a} y1={cy} y2={cy} stroke={ELL} strokeWidth="1.2" />
            <line x1={cx} x2={cx} y1={cy - b} y2={cy + b} stroke={ELL} strokeWidth="1.2" />
            <text x={cx + a + 6} y={cy + 4} fontSize="12" fill="var(--muted)">a</text>
            <text x={cx} y={cy - b - 7} textAnchor="middle" fontSize="12" fill="var(--muted)">b</text>
            <text x={cx} y={152} textAnchor="middle" fontSize="14" fontWeight="700" fill="var(--text)">離心率 {e.toFixed(2)}</text>
            <text x={cx} y={171} textAnchor="middle" fontSize="12" fill="var(--muted)">b = a 的 {Math.round(Math.sqrt(1 - e * e) * 100)}%，{word}</text>
          </g>
        })}
      </svg></div>
      <figcaption>離心率 = √(1 − (b/a)²)。它在低的一端很不敏感：短軸只剩長軸的 80% 時才 0.60；範例照片細長那株是 0.82、緊密那株 0.38。</figcaption>
    </figure>
  )
}

// What each colour value runs from and to.
export function ColourFigure() {
  const hue = `linear-gradient(90deg, ${Array.from({ length: 13 }, (_, i) => `hsl(${i * 30} 85% 50%)`).join(', ')})`
  const rows = [
    ['色相 hue', hue, '0 紅', '179', [[30, '30 黃'], [60, '60 綠'], [90, '90 青'], [120, '120 藍'], [150, '150 洋紅']], 180],
    ['飽和度 saturation', 'linear-gradient(90deg, #7d7d7d, #2fbf3a)', '0 灰白', '255 鮮豔', [], 255],
    ['明度 L*', 'linear-gradient(90deg, #000, #fff)', '0 黑', '100 白', [], 100],
    ['綠紅軸 a*', 'linear-gradient(90deg, #00a878, #808080, #e0407a)', '− 偏綠', '+ 偏紅', [[50, '0']], 100],
    ['藍黃軸 b*', 'linear-gradient(90deg, #2f7de1, #808080, #e0c020)', '− 偏藍', '+ 偏黃', [[50, '0']], 100],
  ]
  return (
    <figure className="fig">
      <div className="cbars">{rows.map(([name, bg, lo, hi, ticks, max]) => <div key={name} className="cbarrow">
        <span className="cbarname">{name}</span>
        <div className="cbarbox">
          <div className="cbar" style={{ background: bg }} />
          <div className="cbarticks"><span style={{ left: 0 }}>{lo}</span>{ticks.map(([v, t]) => <span key={t} className="mid" style={{ left: `${v / max * 100}%` }}>{t}</span>)}<span style={{ right: 0 }}>{hi}</span></div>
        </div></div>)}</div>
      <figcaption>五個顏色數值各自從哪裡到哪裡（色條是示意）。每個數值都是這一株所有像素的平均。綠葉的色相大約在 35–60（範例照片兩株是 41 和 45），a* 是負的；變黃時色相下降、b* 上升，變紅紫時 a* 上升。</figcaption>
    </figure>
  )
}

// Regions of the spectrum the instrument covers (nm), used by the spectrum drawing and the strip on each index card.
const REGIONS = [[400, 500, '藍', '#5b93ff'], [500, 600, '綠', '#4fcf6f'], [600, 700, '紅', '#ff6b6b'], [700, 750, '紅邊', '#c58bff'], [750, 1000, '近紅外', '#9aa6a0']]
// A typical healthy green leaf (schematic shape, % reflectance) - not measured data.
const LEAF = [[400, 4], [405, 4], [430, 4.2], [450, 4.5], [475, 5], [500, 6.5], [520, 10.5], [540, 13.5], [555, 14], [570, 12], [600, 9], [630, 7], [660, 5], [680, 4.5], [690, 6],
  [700, 12], [715, 22], [730, 33], [745, 42], [760, 47], [770, 48.5], [800, 50], [850, 50.5], [900, 50], [940, 48.5], [970, 46], [980, 46], [1000, 47]]
const leafAt = nm => { const i = LEAF.findIndex(p => p[0] >= nm); if (i <= 0) return LEAF[0][1]; const [x0, y0] = LEAF[i - 1], [x1, y1] = LEAF[i]; return y0 + (y1 - y0) * (nm - x0) / (x1 - x0) }

export function SpectrumFigure({ bands = [] }) {
  const W = 720, H = 330, L = 50, R = 14, T = 34, B = 62, X0 = 390, X1 = 1000, YM = 60
  const x = nm => L + (W - L - R) * (nm - X0) / (X1 - X0), y = v => T + (H - T - B) * (1 - v / YM)
  // [text, where the text sits (nm, %), anchor, leader line from (nm, %) to (nm, %) or none]
  const notes = [['葉綠素吸收藍光', 450, 12.5, 'middle', [450, 6.3, 450, 11]], ['綠峰（所以葉子是綠的）', 548, 20.5, 'middle', [545, 15.6, 545, 18.6]],
    ['葉綠素吸收紅光', 638, 28.5, 'middle', [677, 6.5, 652, 26.5]], ['紅邊：反射率急升', 752, 27, 'start', [727, 28.5, 748, 28.5]],
    ['近紅外高原：葉片內部結構', 850, 55.5, 'middle', null], ['水吸收', 962, 36, 'middle', [971, 44.3, 965, 39.5]]]
  return (
    <figure className="fig">
      <div className="figscroll"><svg viewBox={`0 0 ${W} ${H}`} width="100%" style={{ maxWidth: 820 }} role="img" aria-label="綠葉的典型反射光譜與儀器的 16 個波段（示意圖）">
        {REGIONS.map(([a, b, name, c]) => <g key={name}>
          <rect x={x(Math.max(a, X0))} width={x(b) - x(Math.max(a, X0)) - 2} y={T} height={H - T - B} fill={c} opacity=".09" />
          <rect x={x(Math.max(a, X0))} width={x(b) - x(Math.max(a, X0)) - 2} y={T - 6} height={4} rx={2} fill={c} />
          <text x={(x(Math.max(a, X0)) + x(b)) / 2} y={T - 12} textAnchor="middle" fontSize="12" fill="var(--text)">{name}</text></g>)}
        {[0, 20, 40, 60].map(v => <g key={v}><line x1={L} x2={W - R} y1={y(v)} y2={y(v)} stroke="var(--line)" />
          <text x={L - 8} y={y(v) + 4} textAnchor="end" fontSize="12" fill="var(--muted)">{v}</text></g>)}
        <text x={14} y={(T + H - B) / 2} fontSize="12" fill="var(--muted)" transform={`rotate(-90 14 ${(T + H - B) / 2})`} textAnchor="middle">反射率 (%)</text>
        <path d={LEAF.map(([nm, v], k) => `${k ? 'L' : 'M'}${x(nm).toFixed(1)},${y(v).toFixed(1)}`).join(' ')} fill="none" stroke="var(--accent)" strokeWidth="2" strokeLinejoin="round" />
        {bands.map(nm => <g key={nm}>
          <line x1={x(nm)} x2={x(nm)} y1={H - B} y2={H - B + 5} stroke="var(--muted)" />
          <circle cx={x(nm)} cy={y(leafAt(nm))} r="4.5" fill="var(--accent)" stroke="var(--card)" strokeWidth="2" />
          <text x={x(nm)} y={H - B + 9} fontSize="11" fill="var(--muted)" textAnchor="end" transform={`rotate(-55 ${x(nm)} ${H - B + 9})`}>{nm}</text></g>)}
        {notes.map(([t, nm, v, anchor, ln]) => <g key={t}>
          {ln && <line x1={x(ln[0])} y1={y(ln[1])} x2={x(ln[2])} y2={y(ln[3])} stroke="var(--muted)" strokeWidth="1" />}
          <text x={x(nm)} y={y(v)} textAnchor={anchor} fontSize="12" fill="var(--text)">{t}</text></g>)}
        <text x={(L + W - R) / 2} y={H - 6} textAnchor="middle" fontSize="12" fill="var(--muted)">波長 (nm)</text>
      </svg></div>
      <figcaption><b>示意圖</b>：健康綠葉的典型反射光譜，圓點是這台儀器的 16 個波段。不是你的資料；你的資料在「④ 比較與匯出 → 看光譜」。指數就是拿其中幾個波段互相比：例如 NDVI 比的是紅光（低）和近紅外（高），葉綠素越多、葉片越健康，兩者差越大。</figcaption>
    </figure>
  )
}

// One line per index card: the instrument's bands along the spectrum, the ones this formula reads filled in.
export function BandStrip({ bands = [], used = [] }) {
  if (!bands.length || !used.length) return null
  const W = 280, L = 6, R = 6, X0 = 395, X1 = 990
  const x = nm => L + (W - L - R) * (nm - X0) / (X1 - X0)
  return (
    <svg className="bandstrip" viewBox={`0 0 ${W} 22`} width="100%" role="img" aria-label={`用到的波段：${used.join('、')} nm`}>
      <title>{`用到的波段：${used.join('、')} nm`}</title>
      {REGIONS.map(([a, b, name, c]) => <rect key={name} x={x(Math.max(a, X0))} width={x(Math.min(b, X1)) - x(Math.max(a, X0)) - 1.5} y={9} height={4} rx={2} fill={c} opacity=".55" />)}
      {bands.filter(nm => !used.includes(nm)).map(nm => <circle key={nm} cx={x(nm)} cy={11} r="2" fill="var(--muted)" />)}
      {used.map(nm => <circle key={nm} cx={x(nm)} cy={11} r="5.5" fill="var(--text)" stroke="var(--card)" strokeWidth="2" />)}
    </svg>
  )
}
