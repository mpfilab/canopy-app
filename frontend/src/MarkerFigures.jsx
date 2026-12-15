// Picture explanations for the index pictures and the markers (v0.16). Schematic drawings, no lab data.
const LEAF = 'M30 110 C 60 40, 170 20, 232 70 C 180 130, 90 150, 30 110 Z'
const RAINBOW = ['#424bb5', '#38a5fb', '#27eea4', '#a4fc3c', '#f2c93a', '#f56918', '#b71d02']
const Bar = ({ x, y, w, lo, hi, stops = RAINBOW, id }) => <g>
  <defs><linearGradient id={id}>{stops.map((c, i) => <stop key={i} offset={i / (stops.length - 1)} stopColor={c} />)}</linearGradient></defs>
  <rect x={x} y={y} width={w} height="9" rx="2" fill={`url(#${id})`} />
  <text x={x} y={y + 21} fontSize="10" fill="var(--muted)">{lo}</text><text x={x + w} y={y + 21} fontSize="10" textAnchor="end" fill="var(--muted)">{hi}</text>
</g>
const Plant = ({ x, y, base, tip, id, s = 0.62 }) => <g transform={`translate(${x} ${y}) scale(${s})`}>
  <defs><linearGradient id={id} x1="0" x2="1"><stop offset="0" stopColor={base} /><stop offset="1" stopColor={tip} /></linearGradient></defs>
  <path d={LEAF} fill={`url(#${id})`} stroke="#0008" /><path d="M30 110 C 100 95, 170 80, 232 70" stroke="#0005" fill="none" />
</g>

// The same two plants drawn twice: each on its own range (both look alike) and on one fixed range (the difference shows).
export function ScaleFigure() {
  return <figure className="fig"><svg viewBox="0 0 560 250" width="100%" role="img" aria-label="每株自動範圍和固定範圍的差別">
    <rect width="560" height="250" rx="10" fill="#141917" />
    <text x="140" y="20" textAnchor="middle" fontSize="13" fontWeight="700" fill="#e8efe9">每一株自己的範圍（自動）</text>
    <text x="420" y="20" textAnchor="middle" fontSize="13" fontWeight="700" fill="#e8efe9">固定範圍（預設）</text>
    <line x1="280" y1="8" x2="280" y2="242" stroke="#ffffff22" />
    <text x="14" y="62" fontSize="11" fill="#b9c4bc">健康株</text><text x="14" y="76" fontSize="10" fill="#8d9a91">NDVI 0.85</text>
    <text x="14" y="152" fontSize="11" fill="#b9c4bc">逆境株</text><text x="14" y="166" fontSize="10" fill="#8d9a91">NDVI 0.55</text>
    <Plant x="70" y="22" base="#38a5fb" tip="#b71d02" id="sfa" /><Bar x="88" y="108" w="150" lo="0.80" hi="0.90" id="sfab" />
    <Plant x="70" y="122" base="#38a5fb" tip="#b71d02" id="sfb" /><Bar x="88" y="208" w="150" lo="0.48" hi="0.62" id="sfbb" />
    <Plant x="350" y="22" base="#f56918" tip="#b71d02" id="sfc" /><Plant x="350" y="122" base="#27eea4" tip="#f2c93a" id="sfd" />
    <Bar x="368" y="208" w="150" lo="0.20" hi="0.90" id="sfcb" />
    <text x="140" y="240" textAnchor="middle" fontSize="11" fill="#f2c93a">兩株看起來一樣，其實尺不一樣</text>
    <text x="420" y="240" textAnchor="middle" fontSize="11" fill="#7fe0a8">同一把尺：顏色可以直接比</text>
  </svg><figcaption><b>為什麼預設用固定範圍。</b>左：每一株都把自己最低到最高的數值拉成整條色帶，健康株和逆境株畫出來幾乎一樣，只看得出「這一株裡面」哪裡高哪裡低。右：每一株都用同一個範圍，健康株整片偏紅、逆境株偏綠黃，<b>不同植株、不同天的圖可以直接比顏色</b>。</figcaption></figure>
}

// The four marker shapes on a leaf; only the plant's pixels inside the shape count.
export function MarkerShapesFigure() {
  return <figure className="fig"><svg viewBox="0 0 560 230" width="100%" role="img" aria-label="四種標記：點、圓、方框、外框">
    <rect width="560" height="230" rx="10" fill="#141917" />
    <defs><clipPath id="mkleaf"><path d={LEAF} transform="translate(20 30) scale(1.25)" /></clipPath></defs>
    <path d={LEAF} transform="translate(20 30) scale(1.25)" fill="#3f8f52" stroke="#0008" />
    <path d="M30 110 C 100 95, 170 80, 232 70" transform="translate(20 30) scale(1.25)" stroke="#0005" fill="none" />
    <circle cx="96" cy="150" r="3" fill="#fff" /><circle cx="96" cy="150" r="9" fill="none" stroke="#fff" strokeWidth="2" /><text x="96" y="178" textAnchor="middle" fontSize="11" fill="#fff">① 點</text>
    <circle cx="165" cy="120" r="24" fill="#ffffff22" stroke="#fff" strokeWidth="2" /><text x="165" y="124" textAnchor="middle" fontSize="11" fill="#fff">② 圓</text>
    <rect x="212" y="88" width="50" height="34" fill="#ffffff22" stroke="#fff" strokeWidth="2" /><text x="237" y="109" textAnchor="middle" fontSize="11" fill="#fff">③ 方框</text>
    <g><circle cx="300" cy="96" r="30" fill="#00000055" stroke="#fff" strokeWidth="2" strokeDasharray="5 3" />
      <circle cx="300" cy="96" r="30" fill="#ffe14d88" clipPath="url(#mkleaf)" /><text x="318" y="60" fontSize="11" fill="#ffe14d">④ 圈到葉子外面</text></g>
    <path d={LEAF} transform="translate(20 30) scale(1.25)" fill="none" stroke="#ffe14d" strokeWidth="2.5" strokeDasharray="7 4" />
    <text x="60" y="64" fontSize="11" fill="#ffe14d">⑤ 外框：沿著葉緣畫一圈</text>
    <g fontSize="11" fill="#d5ddd7"><text x="360" y="112">① 點 = 那個位置的 3×3 像素</text><text x="360" y="132">②③ 圓、方框 = 自己訂大小</text>
      <text x="360" y="152">④ 只算<tspan fill="#ffe14d" fontWeight="700">黃色</tspan>（葉子上）的像素，</text><text x="372" y="168">黑布不算（表上寫幾 % 在植株上）</text>
      <text x="360" y="188">⑤ 外框可以勾「這是一片葉子」</text></g>
  </svg><figcaption><b>四種標記。</b>每個標記算的是<b>形狀裡面、屬於這一株的像素</b>：面積（像素數；有比例尺就有 cm²）、每個波段的平均反射率、每個指數的平均和標準差。圈到黑布或鄰株的部分不算。</figcaption></figure>
}

// The same circle placed on three plants of different size.
export function SameSizeFigure() {
  const P = [[18, 40, 0.5], [190, 26, 0.68], [386, 50, 0.42]]
  return <figure className="fig"><svg viewBox="0 0 560 200" width="100%" role="img" aria-label="在不同植株上放一樣大的標記">
    <rect width="560" height="200" rx="10" fill="#141917" />
    {P.map(([x, y, s], i) => <g key={i}><g transform={`translate(${x} ${y}) scale(${s})`}><path d={LEAF} fill="#3f8f52" stroke="#0008" /><path d="M30 110 C 100 95, 170 80, 232 70" stroke="#0005" fill="none" /></g>
      <circle cx={x + 140 * s} cy={y + 86 * s} r="17" fill="#ffffff22" stroke="#fff" strokeWidth="2" />
      <text x={x + 140 * s} y="168" textAnchor="middle" fontSize="11" fill="#d5ddd7">植株 {i + 1}：葉中央　圓 r=17</text></g>)}
    <text x="280" y="190" textAnchor="middle" fontSize="11.5" fill="#7fe0a8">三株大小不同，標記一樣大、名稱一樣 →「看標記」排在一起比</text>
  </svg><figcaption><b>沿用大小。</b>在第一株畫好一個圓（或方框、外框）之後，換到別株選「沿用大小」，點一下就放上<b>同名、同樣大小</b>的標記。這樣比的是同樣大的一塊葉面，不會因為圈的大小不同而差到。</figcaption></figure>
}
