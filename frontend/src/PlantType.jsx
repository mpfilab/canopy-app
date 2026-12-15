import { useState } from 'react'
import { api } from './lib.js'

// Plant type of an experiment (v0.16): how the plants of a whole photo are told apart, and how the numbers read.
// The drawings are schematics (fixed shapes, no photo of an experiment).

const LEAF = '#3fae5a', LEAF2 = '#2f8f4a', HUB = '#ff5a4d', PATH = '#ffd23f'

// One plant drawn from above. leaves = [[angle in degrees, petiole length, half length, half width]].
function Plant({ cx, cy, leaves, fill = LEAF, stroke = LEAF2, petiole = true }) {
  return <g>
    {leaves.map(([deg, r, a, b], i) => <g key={i} transform={`rotate(${deg} ${cx} ${cy})`}>
      {petiole && r > 0 && <line x1={cx} y1={cy} x2={cx + r} y2={cy} stroke={stroke} strokeWidth="4" strokeLinecap="round" />}
      <ellipse cx={cx + r + a} cy={cy} rx={a} ry={b} fill={fill} stroke={stroke} strokeWidth="1.2" />
    </g>)}
  </g>
}
const tip = (cx, cy, [deg, r, a]) => [cx + (r + 2 * a) * Math.cos(deg * Math.PI / 180), cy + (r + 2 * a) * Math.sin(deg * Math.PI / 180)]
const ROSETTE = Array.from({ length: 9 }, (_, i) => [i * 40 + 8, 0, 21 + (i % 3) * 3, 15])
const BANANA = [[-150, 16, 40, 19], [-62, 14, 30, 15], [-8, 18, 46, 21], [68, 12, 24, 12], [140, 15, 36, 17]]

export function TypeIcon({ kind, size = 150 }) {
  if (kind === 'banana') return <svg viewBox="0 0 220 200" width={size} role="img" aria-label="香蕉：幾片大葉在假莖匯合">
    <rect width="220" height="200" rx="10" fill="#15171c" />
    <Plant cx={110} cy={100} leaves={BANANA} />
    {BANANA.map((l, i) => { const [x, y] = tip(110, 100, l); return <g key={i}>
      <line x1={110} y1={100} x2={x} y2={y} stroke={PATH} strokeWidth="1.4" strokeDasharray="4 3" />
      <circle cx={x} cy={y} r="4" fill="#fff" stroke="#222" /></g> })}
    <circle cx={110} cy={100} r="7" fill={HUB} stroke="#fff" strokeWidth="2" />
  </svg>
  return <svg viewBox="0 0 220 200" width={size} role="img" aria-label="蓮座型：一團密實的葉片">
    <rect width="220" height="200" rx="10" fill="#15171c" />
    <Plant cx={110} cy={100} leaves={ROSETTE} petiole={false} />
    <circle cx={110} cy={100} r="7" fill={HUB} stroke="#fff" strokeWidth="2" />
  </svg>
}

// Choose the experiment's plant type. Changing it finds the plants again in the photos nobody has worked on yet.
export function PlantTypePanel({ exp, meta, setErr, onChanged, openGuide }) {
  const [busy, setBusy] = useState(false)
  const [msg, setMsg] = useState(null)
  const pt = meta?.plant_types
  if (!exp || !pt) return null
  const cur = exp.plant_type || pt.default
  const pick = async key => {
    if (key === cur || busy) return
    setBusy(true); setMsg(null)
    try {
      const r = await api(`/api/exps/${exp.id}`, { method: 'PATCH', body: JSON.stringify({ plant_type: key }) })
      setMsg(r.frames_redone ? `已改成「${pt.types.find(t => t.key === key)?.zh}」，並用新的分株方式重新找了 ${r.frames_redone} 張照片的植株（已經切出、或你手動調過中心點的照片沒有動）。` : `已改成「${pt.types.find(t => t.key === key)?.zh}」。之後上傳的照片會用這個分株方式。`)
      await onChanged?.()
    } catch (e) { setErr(e.message) }
    setBusy(false)
  }
  return (
    <div className="panel ptpanel">
      <div className="ctrl" style={{ marginTop: 0 }}>
        <b>這個實驗拍的是哪一種植物</b>
        <span className="small muted">決定「哪些葉片算同一株」的方法，和每個數值該怎麼解讀。找植株像素（去背）的方法每一種都一樣。{openGuide && <> <a href="#" onClick={e => { e.preventDefault(); openGuide('types') }}>圖解說明 →</a></>}</span>
      </div>
      <div className="ptgrid">
        {pt.types.map(t => <button key={t.key} className={`ptcard ${t.key === cur ? 'on' : ''}`} disabled={busy} onClick={() => pick(t.key)}>
          <TypeIcon kind={t.key} size={118} />
          <span className="pttext">
            <b>{t.key === cur ? '● ' : '○ '}{t.zh}</b> <span className="muted small">{t.en}</span>
            <span className="small">{t.short}</span>
            <span className="small muted">適用：{t.works_for}</span>
            <span className="small muted">測過：{t.tested}</span>
          </span>
        </button>)}
      </div>
      {msg && <p className="small okmsg" style={{ margin: '8px 0 0' }}>{msg}</p>}
      <p className="small muted" style={{ margin: '8px 0 0' }}>紅點 = 電腦放的中心點。香蕉的中心點放在葉片匯合的地方（黃色虛線 = 沿著葉片走到每個葉尖的路，白點 = 葉尖）。圓葉菸草、瓜類還沒有做：等有整株的照片再加，先用最接近的一種並自己檢查中心點。</p>
    </div>
  )
}

// ---------------- stress option (v0.16): yellow / brown tissue counts as plant ----------------
const DEAD = '#b08a5c', DEAD2 = '#7d5f3c', SOIL = '#3a2c20'
// rosette with one dead leaf (lower right) and a spot; on = they are part of the plant (white outline), off = left out (red dashes)
function StressPlant({ cx, cy, on, scale = 1 }) {
  const L = ROSETTE.map(([d, r, a, b]) => [d, r, a * scale, b * scale])
  const dead = [[32, 6 * scale, 27 * scale, 13 * scale]]
  return <g>
    <Plant cx={cx} cy={cy} leaves={L.filter((_, i) => i !== 1)} petiole={false} />
    <Plant cx={cx} cy={cy} leaves={dead} petiole={false} fill={DEAD} stroke={on ? '#fff' : DEAD2} />
    <circle cx={cx - 30 * scale} cy={cy - 22 * scale} r={4.5 * scale} fill={DEAD} stroke={on ? '#fff' : DEAD2} strokeWidth="1" />
    {!on && <g transform={`rotate(32 ${cx} ${cy})`}><ellipse cx={cx + 33 * scale} cy={cy} rx={30 * scale} ry={16 * scale} fill="none" stroke="#ff5a4d" strokeWidth="1.6" strokeDasharray="5 4" /></g>}
  </g>
}

export function StressIcon({ on, size = 150 }) {
  return <svg viewBox="0 0 220 200" width={size} role="img" aria-label={on ? '逆境：黃褐色的部分也算植株' : '一般：只有綠色算植株'}>
    <rect width="220" height="200" rx="10" fill="#15171c" />
    <StressPlant cx={100} cy={84} on={on} scale={1.5} />
    <text x="110" y="188" textAnchor="middle" fontSize="19" fontWeight="700" fill={on ? '#fff' : '#ff8a80'}>{on ? '枯葉、斑點也算' : '枯葉、斑點不算'}</text>
  </svg>
}

// The two cards (used when an experiment is created and in its settings).
export function StressCards({ meta, value, onPick, disabled, size = 96, detail }) {
  const st = meta?.plant_types?.stress
  if (!st) return null
  return <div className="modegrid">
    {[[false, st.off], [true, st.on]].map(([on, d]) => <button key={String(on)} className={`ptcard ${value === on ? 'on' : ''}`} disabled={disabled} onClick={() => onPick(on)}>
      <StressIcon on={on} size={size} />
      <span className="pttext"><b>{value === on ? '● ' : '○ '}{d.zh}</b><span className="small">{d.short}</span>
        {detail && on && <span className="small muted">測過：{st.tested}</span>}</span></button>)}
  </div>
}

// Switch the option on an experiment that exists. Every whole photo is looked at again (seeds and numbers stay).
export function StressPanel({ exp, meta, setErr, onChanged, openGuide, nFrames = 0 }) {
  const [busy, setBusy] = useState(false)
  const [msg, setMsg] = useState(null)
  const st = meta?.plant_types?.stress
  if (!exp || !st) return null
  const cur = !!exp.stress
  const pick = async on => {
    if (on === cur || busy) return
    if (nFrames > 0 && !window.confirm(`把這個實驗改成「${(on ? st.on : st.off).zh}」？\n\n電腦會把 ${nFrames} 張整張照片的植株範圍重新找一次（大約 ${Math.max(1, Math.round(nFrames * 1.5 / 60))} 分鐘，請等它跑完）。\n中心點、株號、手動圈選都不會動。\n植株範圍有變的照片會標成「改過，要重切」：按「一鍵切出其餘」就換成新的；重切會換掉那些植株原本的單株影像（它們上面的確認、標記要重做）。`)) return
    setBusy(true); setMsg(null)
    try {
      const r = await api(`/api/exps/${exp.id}`, { method: 'PATCH', body: JSON.stringify({ stress: on }) })
      const d = r.stress_redone || {}
      setMsg(`已改成「${(on ? st.on : st.off).zh}」。` + (d.frames ? `重新看了 ${d.frames} 張照片，其中 ${d.changed} 張的植株範圍有變` + (d.recut ? `；有 ${d.recut} 張之前切過，現在標成「改過，要重切」，到 c 切出按「一鍵切出其餘」就會換成新的。` : '。') : '之後上傳的照片會照這個算。'))
      await onChanged?.()
    } catch (e) { setErr(e.message) }
    setBusy(false)
  }
  return (
    <div className="panel ptpanel">
      <div className="ctrl" style={{ marginTop: 0 }}>
        <b>什麼算植株：一般，還是逆境試驗</b>
        <span className="small muted">做病害、藥害、缺水這類試驗時，葉片會變黃變褐。「一般」只算綠色，這些部分會被漏掉；「逆境」把它們算回來。萵苣、香蕉都可以用。{openGuide && <> <a href="#" onClick={e => { e.preventDefault(); openGuide('stress') }}>圖解說明 →</a></>}</span>
      </div>
      <StressCards meta={meta} value={cur} onPick={pick} disabled={busy} size={118} detail />
      {busy && <p className="small warnc" style={{ margin: '8px 0 0' }}>正在重新找 {nFrames} 張照片的植株範圍，請等一下，不要關掉這一頁…</p>}
      {msg && <p className="small okmsg" style={{ margin: '8px 0 0' }}>{msg}</p>}
      <p className="small muted" style={{ margin: '8px 0 0' }}><b>規則</b>：{st.rule}<br /><b>還做不到的</b>：{st.limits}</p>
    </div>
  )
}

// Guide: what the stress option adds, and what it leaves out.
export function StressFigure() {
  const pot = (cx, cy) => <circle cx={cx + 46} cy={cy + 34} r="34" fill={SOIL} stroke="#555" strokeWidth="3" />
  const loose = (cx, cy, on) => <g><ellipse cx={cx + 96} cy={cy + 70} rx="15" ry="8" fill={DEAD} stroke={DEAD2} transform={`rotate(-25 ${cx + 96} ${cy + 70})`} />
    {on && <text x={cx + 96} y={cy + 92} textAnchor="middle" fontSize="11" fill="#ff8a80">沒連到植株 ✗</text>}</g>
  const bar = (x, y, w, share, on) => <g>
    <rect x={x} y={y} width={w * (1 - share)} height="16" fill={LEAF} />
    {on ? <rect x={x + w * (1 - share)} y={y} width={w * share} height="16" fill={DEAD} />
      : <rect x={x + w * (1 - share)} y={y} width={w * share} height="16" fill="none" stroke="#ff5a4d" strokeWidth="1.2" strokeDasharray="4 3" />}
    <rect x={x} y={y} width={on ? w : w * (1 - share)} height="16" fill="none" stroke="#fff" strokeWidth="1" /></g>
  return (
    <figure className="fig">
      <div className="figscroll"><svg viewBox="0 0 880 262" width="100%" style={{ maxWidth: 900 }} role="img" aria-label="逆境選項：黃褐色的部分也算植株">
        <rect x="0" y="0" width="282" height="196" rx="10" fill="#15171c" />
        {pot(96, 92)}{loose(96, 92, false)}
        <StressPlant cx={104} cy={96} on={false} />
        <text x="141" y="216" textAnchor="middle" fontSize="14" fontWeight="700" fill="var(--text)">一般：只算綠色</text>
        <text x="141" y="235" textAnchor="middle" fontSize="12" fill="var(--muted)">枯葉、斑點（紅色虛線）沒有算進這一株</text>
        <text x="141" y="252" textAnchor="middle" fontSize="12" fill="var(--muted)">面積少算，顏色和指數只反映綠色的部分</text>

        <rect x="299" y="0" width="282" height="196" rx="10" fill="#15171c" />
        {pot(395, 92)}{loose(395, 92, true)}
        <StressPlant cx={403} cy={96} on={true} />
        <text x="476" y="150" fontSize="11" fill="#ff8a80">盆土太暗 ✗</text>
        <text x="440" y="216" textAnchor="middle" fontSize="14" fontWeight="700" fill="var(--text)">逆境：黃褐也算</text>
        <text x="440" y="235" textAnchor="middle" fontSize="12" fill="var(--muted)">連在植株上的枯葉、葉片裡的斑點算進這一株（白框）</text>
        <text x="440" y="252" textAnchor="middle" fontSize="12" fill="var(--muted)">盆土、盆緣、掉在旁邊的枯葉不算</text>

        <rect x="598" y="0" width="282" height="196" rx="10" fill="#15171c" />
        <text x="618" y="32" fontSize="13" fontWeight="700" fill="#fff">量的是整個冠層，不分開</text>
        <text x="618" y="58" fontSize="12" fill="#cfd6e4">一般：面積只有綠色</text>
        {bar(618, 66, 240, 0.18, false)}
        <text x="618" y="108" fontSize="12" fill="#cfd6e4">逆境：面積 = 綠色＋黃褐，當成一整株</text>
        {bar(618, 116, 240, 0.18, true)}
        <text x="618" y="158" fontSize="11" fill="#9aa3b2">形狀、顏色、光譜指數也都是整株一起算</text>
        <text x="618" y="178" fontSize="11" fill="#9aa3b2">不另外給黃化面積、黃化比例</text>
        <text x="739" y="216" textAnchor="middle" fontSize="14" fontWeight="700" fill="var(--text)">量到什麼</text>
        <text x="739" y="235" textAnchor="middle" fontSize="12" fill="var(--muted)">黃化和健康的交界在整株的尺度切不準</text>
        <text x="739" y="252" textAnchor="middle" fontSize="12" fill="var(--muted)">黃化面積留到單片葉片分析再量</text>
      </svg></div>
      <figcaption>示意圖，不是實驗照片。開了逆境選項，黃褐色的部分就是這一株的一部分：外框圖、單株影像和所有數值都把它和綠色的部分當成同一株，不分開畫、不分開算。</figcaption>
    </figure>
  )
}

// Guide: why one rule does not fit both plants.
export function GroupingFigure() {
  const two = (dx, leaves, pet) => <>
    <Plant cx={dx + 78} cy={92} leaves={leaves} petiole={pet} />
    <Plant cx={dx + 200} cy={104} leaves={leaves.map(([d, r, a, b]) => [d + 28, r, a * 0.92, b * 0.92])} petiole={pet} fill="#4a9bd8" stroke="#2f6fa8" />
  </>
  const peaks = (cx, cy, leaves) => leaves.map((l, i) => { const [x, y] = tip(cx, cy, [l[0], l[1], l[2] / 2]); return <circle key={i} cx={x} cy={y} r="5" fill={PATH} stroke="#222" /> })
  return (
    <figure className="fig">
      <div className="figscroll"><svg viewBox="0 0 880 250" width="100%" style={{ maxWidth: 900 }} role="img" aria-label="蓮座型和香蕉的分株方式">
        <rect x="0" y="0" width="282" height="196" rx="10" fill="#15171c" />
        {two(0, ROSETTE.map(([d, r, a, b]) => [d, r, a * 0.82, b * 0.82]), false)}
        <circle cx={78} cy={92} r="7" fill={HUB} stroke="#fff" strokeWidth="2" /><circle cx={200} cy={104} r="7" fill={HUB} stroke="#fff" strokeWidth="2" />
        <text x="141" y="218" textAnchor="middle" fontSize="14" fontWeight="700" fill="var(--text)">蓮座型：一株 = 一個密集的中心</text>
        <text x="141" y="238" textAnchor="middle" fontSize="12" fill="var(--muted)">兩株相接也數得出 2 個中心 ✓</text>

        <rect x="299" y="0" width="282" height="196" rx="10" fill="#15171c" />
        <Plant cx={440} cy={98} leaves={BANANA} />
        {peaks(440, 98, BANANA.filter(l => l[2] >= 30))}
        <text x="440" y="218" textAnchor="middle" fontSize="14" fontWeight="700" fill="var(--text)">香蕉用蓮座型的方法</text>
        <text x="440" y="238" textAnchor="middle" fontSize="12" fill="var(--muted)">每片大葉都是一個密集的中心 → 1 株被數成 4 株 ✗</text>

        <rect x="598" y="0" width="282" height="196" rx="10" fill="#15171c" />
        <Plant cx={739} cy={98} leaves={BANANA} />
        {BANANA.map((l, i) => { const [x, y] = tip(739, 98, l); return <g key={i}>
          <line x1={739} y1={98} x2={x} y2={y} stroke={PATH} strokeWidth="1.4" strokeDasharray="4 3" /><circle cx={x} cy={y} r="4" fill="#fff" stroke="#222" /></g> })}
        <circle cx={739} cy={98} r="7" fill={HUB} stroke="#fff" strokeWidth="2" />
        <text x="739" y="218" textAnchor="middle" fontSize="14" fontWeight="700" fill="var(--text)">香蕉：相連的一群葉片 = 一株</text>
        <text x="739" y="238" textAnchor="middle" fontSize="12" fill="var(--muted)">中心點 = 到每個葉尖的路程加起來最短的地方 ✓</text>
      </svg></div>
      <figcaption>紅點 = 中心點；黃點 = 蓮座型方法找到的「密集中心」；白點 = 葉尖，黃色虛線 = 沿著葉片從中心點走到葉尖的路。示意圖，不是實驗照片。</figcaption>
    </figure>
  )
}

// Guide: the same solidity value does not mean the same thing in the two plants.
export function SolidityTypeFigure() {
  const hull = (cx, cy, leaves) => {                        // convex hull of the leaf tips and shoulders (schematic)
    const pts = []
    for (const [deg, r, a, b] of leaves) for (const [u, v] of [[r + 2 * a, 0], [r + a * 1.5, b * 0.85], [r + a * 1.5, -b * 0.85], [r + a * 0.5, b * 0.85], [r + a * 0.5, -b * 0.85]]) {
      const t = deg * Math.PI / 180; pts.push([cx + u * Math.cos(t) - v * Math.sin(t), cy + u * Math.sin(t) + v * Math.cos(t)])
    }
    pts.sort((p, q) => p[0] - q[0] || p[1] - q[1])
    const cross = (o, p, q) => (p[0] - o[0]) * (q[1] - o[1]) - (p[1] - o[1]) * (q[0] - o[0])
    const half = arr => { const h = []; for (const p of arr) { while (h.length >= 2 && cross(h[h.length - 2], h[h.length - 1], p) <= 0) h.pop(); h.push(p) } h.pop(); return h }
    return [...half(pts), ...half([...pts].reverse())].map(p => p.map(v => v.toFixed(1)).join(',')).join(' ')
  }
  const loose = ROSETTE.filter((_, i) => i % 2 === 0).map(([d, r, a, b]) => [d, 16, a * 0.95, b * 0.62])
  const items = [
    ['萵苣：緊密', ROSETTE, false, '緊密度高（約 0.8）', '葉片把佔地範圍填滿'],
    ['萵苣：徒長', loose, true, '緊密度下降（約 0.6）', '葉柄拉長、葉片之間露出空隙 → 徒長的訊號'],
    ['香蕉：正常', BANANA, true, '緊密度本來就低（約 0.5–0.6）', '葉片少而長，空隙是長相，不是徒長'],
  ]
  return (
    <figure className="fig">
      <div className="figscroll"><svg viewBox="0 0 880 262" width="100%" style={{ maxWidth: 900 }} role="img" aria-label="緊密度在萵苣和香蕉代表不同的事">
        {items.map(([title, leaves, pet, val, why], i) => { const cx = 141 + i * 299, cy = 98; return <g key={title}>
          <rect x={i * 299} y="0" width="282" height="196" rx="10" fill="#15171c" />
          <polygon points={hull(cx, cy, leaves)} fill="rgba(255,60,200,.10)" stroke="#ff3cc8" strokeWidth="1.6" />
          <Plant cx={cx} cy={cy} leaves={leaves} petiole={pet} />
          <text x={cx} y="216" textAnchor="middle" fontSize="14" fontWeight="700" fill="var(--text)">{title}</text>
          <text x={cx} y="235" textAnchor="middle" fontSize="13" fill="var(--text)">{val}</text>
          <text x={cx} y="254" textAnchor="middle" fontSize="12" fill="var(--muted)">{why}</text>
        </g> })}
      </svg></div>
      <figcaption>洋紅線 = 凸包（橡皮筋圍起來的範圍），緊密度 = 綠色面積 ÷ 凸包面積。括號裡的數字是示意的大小關係，不是量出來的標準值；同一種植物、同一個時期之間才能互相比。</figcaption>
    </figure>
  )
}

// Guide: a colour photo put together from three band photos.
export function ComposeFigure() {
  const leaf = (x, y, fill) => <g transform={`translate(${x} ${y})`}>
    <rect width="120" height="96" rx="8" fill="#101216" stroke="var(--line, #2c313c)" />
    <ellipse cx="60" cy="50" rx="44" ry="24" fill={fill} transform="rotate(-18 60 50)" />
  </g>
  const pts = [[0, 0], [0.02, 26], [0.05, 49], [0.1, 82], [0.2, 130], [0.3, 167], [0.4, 200], [0.5, 230], [0.59, 255], [0.7, 255]]
  const X = v => 690 + v / 0.7 * 170, Y = v => 150 - v / 255 * 120
  return (
    <figure className="fig">
      <div className="figscroll"><svg viewBox="0 0 880 200" width="100%" style={{ maxWidth: 900 }} role="img" aria-label="用三個波段合成彩色照片">
        {leaf(0, 30, '#3a3a3a')}{leaf(134, 30, '#8a8a8a')}{leaf(268, 30, '#333')}
        <text x="60" y="146" textAnchor="middle" fontSize="13" fontWeight="700" fill="#ff6b5a">L630（紅）</text>
        <text x="194" y="146" textAnchor="middle" fontSize="13" fontWeight="700" fill="#5fd07a">L540（綠）</text>
        <text x="328" y="146" textAnchor="middle" fontSize="13" fontWeight="700" fill="#5aa8ff">L450（藍）</text>
        <text x="194" y="168" textAnchor="middle" fontSize="12" fill="var(--muted)">三張波段照片（灰階）：葉子反射綠光最多，所以中間那張最亮</text>
        <text x="420" y="84" textAnchor="middle" fontSize="26" fill="var(--muted)">→</text>
        {leaf(456, 30, '#4f9a4a')}
        <text x="516" y="146" textAnchor="middle" fontSize="13" fontWeight="700" fill="var(--text)">合成的彩色照片</text>
        <text x="516" y="168" textAnchor="middle" fontSize="12" fill="var(--muted)">標「合成」</text>
        <line x1={X(0)} y1={Y(0)} x2={X(0.7)} y2={Y(0)} stroke="var(--muted)" /><line x1={X(0)} y1={Y(0)} x2={X(0)} y2={Y(255)} stroke="var(--muted)" />
        <polyline points={pts.map(([r, v]) => `${X(r).toFixed(1)},${Y(v).toFixed(1)}`).join(' ')} fill="none" stroke={PATH} strokeWidth="2.2" />
        <text x={X(0.35)} y="168" textAnchor="middle" fontSize="12" fill="var(--muted)">反射率 0 → 70%</text>
        <text x={X(0) - 6} y={Y(255) + 4} textAnchor="end" fontSize="11" fill="var(--muted)">255</text>
        <text x={X(0) - 6} y={Y(0) + 4} textAnchor="end" fontSize="11" fill="var(--muted)">0</text>
        <text x={X(0.35)} y="22" textAnchor="middle" fontSize="12" fill="var(--text)">反射率 → 照片亮度（儀器的曲線）</text>
      </svg></div>
      <figcaption>儀器自己的彩色照片就是這三個波段疊起來的（Color.ini：R = L630、G = L540、B = L450）。app 用儀器自己的彩色照片量出同一條曲線，照著合成；和儀器存的彩色照片比，平均差約 1 個灰階（0–255），最多 5 個。</figcaption>
    </figure>
  )
}
