import { useEffect } from 'react'
import { EccentricityFigure, ColourFigure, SpectrumFigure, BandStrip } from './GuideFigures.jsx'
import { GroupingFigure, SolidityTypeFigure, ComposeFigure, TypeIcon, StressFigure, StressIcon } from './PlantType.jsx'
import { ScaleFigure, MarkerShapesFigure, SameSizeFigure } from './MarkerFigures.jsx'
import { ColourBar } from './MarkerTool.jsx'

// In-app user guide + methods. Trait / flag / segmentation texts come from the API (/api/meta),
// the same source as the Excel how_measured sheet, so the two cannot drift apart.
const TOC = [
  ['quick', '快速開始'], ['photos', '照片要準備成什麼樣子'], ['seg', '電腦怎麼找植株'], ['flags', '黃框是什麼意思'],
  ['traits', '每個數值怎麼量'], ['stats', '統計怎麼算、要注意什麼'], ['scale', '比例尺：把像素換成公分'], ['excel', 'Excel 各分頁'], ['library', '影像資料庫與自動標記'], ['tray', '整盤模式'], ['frames', '整張切株：從原始照片切出每一株'], ['spectral', '反射光譜與光譜指數'], ['harvest', '採收紀錄、好／不好與資料包'], ['types', '植物類型（香蕉）與沒有彩色照片的拍攝'], ['markers', '指數圖的顏色與標記'], ['stress', '逆境試驗：黃化、褐化也算植株'],
]

export default function Guide({ meta, anchor, back }) {
  useEffect(() => { if (anchor && meta) document.getElementById('g-' + anchor)?.scrollIntoView({ block: 'start' }) }, [anchor, meta])
  const T = meta?.trait_docs ?? {}
  return (
    <div className="guide">
      <section className="card">
        <div className="ctrl"><button className="ghost" onClick={back}>← 回到 app</button><span className="muted small">v{meta?.version} · 這一頁的數值說明與 Excel 的 how_measured 分頁是同一份</span></div>
        <nav className="toc">{TOC.map(([id, t], k) => <a key={id} href={'#g-' + id} onClick={e => { e.preventDefault(); document.getElementById('g-' + id)?.scrollIntoView({ behavior: 'smooth' }) }}>{k + 1}. {t}</a>)}</nav>
      </section>

      <section className="card" id="g-quick">
        <h2>1 · 快速開始（單株模式）</h2>
        <ol className="howto big">
          <li><b>建立實驗</b>：上方輸入名稱 → 建立新實驗。一個實驗 = 一次要一起比較的照片。</li>
          <li><b>① 上傳</b>：選擇資料夾。上傳時電腦自動圈出每張的植株；資料夾照儀器命名（<code>A-1/2026-06-08_13-48-07/plant-03/Color.png</code> 或 <code>0608 A1</code>）會自動標記光照、日期、株號。也可以從「資料庫」頁直接匯入。</li>
          <li><b>② 檢查圈選</b>：只看黃框。每張會寫「這是什麼意思／你要做什麼」；圈得對按 Enter，圈錯就點區塊切換，壞照片按排除。圖可以<b>放大</b>（滑鼠滾輪，或右上角的 ＋／－；放大後按住拖曳移動），「原圖」分頁是沒有上色的彩色照片。</li>
          <li><b>③ 分組</b>：從整張照片切出、照儀器命名、或從資料庫來的照片已經自動分好，這一步只要看「處理 × 日期」的株數表，沒問題可以直接跳過。其他照片用資料夾名稱、檔名或手動指定條件；先預覽再套用。預覽和下方都會顯示每個條件裡圈選的植株縮圖，點縮圖看大圖。</li>
          <li><b>④ 比較與匯出</b>：選對照組和指標，看每株一點的圖與 Dunnett 檢定。滑過點會顯示那株，點一下看大圖；表格下方列出每個條件的植株縮圖（依指標由小到大）。最後下載 Excel。</li>
          <li><b>④ 有好幾個日期時（v0.14）</b>：最上面先選要比什麼。<b>比處理</b> = 選一天，比那天的各個處理（就是上面那一項；換日期時對照組會自動換成同一個處理）。<b>比時間</b> = 每個處理一條生長曲線（每天的平均），下面是每一株的變化量。<b>比植株</b> = 選一個處理，一株一條線，點一株看它每一天的樣子。</li>
        </ol>
        <p className="small muted">上方步驟列會顯示每一步還剩多少事（例如「3 張待確認」「5 張未分組」）。可以隨時跳回前面的步驟修改，所有修改都會保存並記錄。</p>
      </section>

      <section className="card" id="g-photos">
        <h2>2 · 照片要準備成什麼樣子</h2>
        <ul className="dots">
          <li><b>一張一株</b>，從正上方拍。照片中間那株是主角；鄰株伸進來的葉子會被自動排除。</li>
          <li><b>最好是背景透明的 PNG</b>（3D 儀器的去背輸出）：電腦直接用透明度判斷植株，不受葉色影響，紅葉品種也不會漏。沒有透明背景的照片會改用顏色閾值（綠葉）。</li>
          <li><b>裁切框要比植株大</b>：植株碰到畫面邊緣的部分量不到，面積會偏小（app 會標 ✂ 並在 Excel 註明）。後期大株最容易發生。</li>
          <li><b>同一個實驗的照片要用同樣的倍率</b>：像素數才能互相比較；要換成 cm² 需要比例尺（第 7 節）。</li>
          <li><b>統一在白光下拍</b>：在紅藍 LED 處理光下拍，色相會偏，不同條件不能比色相。</li>
        </ul>
      </section>

      <section className="card" id="g-seg">
        <h2>3 · 電腦怎麼找植株</h2>
        <ol className="howto">{(meta?.seg_steps ?? []).map(([t, d], k) => <li key={k}><b>{t}</b>：{d}</li>)}</ol>
        <figure className="fig" style={{ maxWidth: 420 }}><img src="/guide/review_neighbour.jpg" width={537} height={820} alt="鄰株葉片被自動切開的例子" />
          <figcaption>例：綠 = 這株（算進），橘 = 從上方伸進來、黏在一起的鄰株葉片（自動切開，不算進），紅 = 另一塊鄰株。右側直線是儀器輸出的裁切線，所以這張也標了「超出畫面」。</figcaption></figure>
      </section>

      <section className="card" id="g-flags">
        <h2>4 · 黃框是什麼意思</h2>
        <p>黃框 = 電腦不確定，需要人看一眼。確認過（按「圈得對」或點過區塊）就會變成通過，但旗標會留在 Excel。</p>
        <div className="flaggrid">{Object.entries(meta?.flag_docs ?? {}).map(([k, d]) => <div key={k} className="why">
          <b>{d.tag} {d.title}</b> <code className="small">{k}</code>
          <p><span className="k">這是什麼意思</span>{d.meaning}</p><p><span className="k">你要做什麼</span>{d.action}</p></div>)}</div>
      </section>

      <section className="card" id="g-traits">
        <h2>5 · 每個數值怎麼量</h2>
        <p>所有數值都只用「算進這株」的區塊（圈選圖上的綠色）計算。面積、凸包、周長、寬、高、最長跨距、橢圓長短軸和離心率都用 PlantCV 4.11 的 <code>analyze.size</code>，和整盤模式定義相同。單張檢視的「量測方式」分頁會把這些線畫在每一張照片上，線旁的數字就是那一株的數值（像素）。</p>
        <div className="figrow">
          <figure className="fig"><img src="/guide/measure_elongated.jpg" width={704} height={573} alt="細長植株的量測圖" />
            <figcaption>細長、鬆散的植株：面積 106,449 px、凸包 152,017 px → 緊密度 <b>0.70</b>；橢圓 552 × 317 → 離心率 <b>0.82</b>；最長跨距 568</figcaption></figure>
          <figure className="fig"><img src="/guide/measure_compact.jpg" width={654} height={820} alt="緊密植株的量測圖" />
            <figcaption>緊密的大株：面積 459,196 px、凸包 580,439 px → 緊密度 <b>0.79</b>；橢圓 822 × 761 → 離心率 <b>0.38</b>；最長跨距 898</figcaption></figure>
        </div>
        <p className="legendline"><span className="sw g" />綠色填色 = 面積（數像素） <span className="sw m" />洋紅線 = 凸包 <span className="sw w" />白線 = 周長 <span className="sw y" />黃框 = 寬（W）、高（H）<br /><span className="sw b" />藍色橢圓 = 貼合輪廓的橢圓，a 長軸、b 短軸 <span className="sw l" />橘線 = 最長跨距（L），白點 = 重心</p>
        <h3>離心率的數字長什麼樣子</h3>
        <EccentricityFigure />
        <h3>顏色的五個數值</h3>
        <ColourFigure />
        <h3>每個數值的定義</h3>
        <div className="traitcards">{(meta?.traits ?? []).map(k => { const d = T[k]; return d && <div key={k} className="tcard">
          <h3>{d.zh} <span className="muted">{d.en}</span> <code>{k}</code></h3>
          <p className="small muted">單位：{d.unit}</p>
          <p><span className="k">代表什麼</span>{d.meaning}</p>
          <p><span className="k">怎麼量</span>{d.how}</p>
          <p className="formula">{d.formula}</p>
          <p><span className="k">注意</span>{d.caveat}</p>
          {(meta?.plant_types?.types ?? []).filter(t => meta.plant_types.notes?.[t.key]?.[k]).map(t => <p key={t.key} className="small typenote"><span className="typetag">{t.zh}</span> {meta.plant_types.notes[t.key][k].meaning}{meta.plant_types.notes[t.key][k].caveat ? <> <b>注意：</b>{meta.plant_types.notes[t.key][k].caveat}</> : null}</p>)}</div> })}</div>
        <p className="small">上面的「代表什麼」是照萵苣（蓮座型）寫的；有 <span className="typetag">香蕉</span> 標記的那一段是香蕉的解讀，見第 14 節。有設定比例尺時另有 <code>_cm</code>（長度 ÷ px/cm）與 <code>_cm2</code>（面積 ÷ (px/cm)²）欄位。</p>
      </section>

      <section className="card" id="g-stats">
        <h2>6 · 統計怎麼算、要注意什麼</h2>
        <ul className="dots">{Object.entries(meta?.tests ?? {}).map(([k, v]) => <li key={k}><code>{k}</code>：{v}</li>)}</ul>
        <div className="note">⚠️ {meta?.note}</div>
        <p className="small">實際做法：要說光照造成差異，需要同一個條件在不同架或不同批次重複（例如每批隨機換架，或固定放一個 anchor 條件）。目前的 p 值適合用來篩選「值得重複驗證的條件」。</p>
      </section>

      <section className="card" id="g-scale">
        <h2>7 · 比例尺：把像素換成公分</h2>
        <p>照片上的數值原本都是像素。只要每張植物照片都是同一台相機、同樣高度、同樣解析度拍的，量一次「1 公分是幾個像素」就能全部換算。</p>
        <ol className="howto">
          <li><b>拍一張有尺的照片</b>：和植物照片同樣的相機、高度、解析度（不要另外裁切或縮小）。尺平放在盆面的高度，刻度朝上。能的話在畫面中央和邊緣各放一次，橫的和直的各一次。</li>
          <li>到右上角工具區的 <b>比例尺 Scale</b> 頁，取個名稱、上傳這張照片。</li>
          <li>在尺上<b>點兩個刻度</b>，填這一段實際是幾公分。段越長越準：兩端各點歪 1 個像素，20 cm 的段只差約 0.2%，1 cm 的段會差好幾 %。</li>
          <li><b>多量幾段</b>。頁面會算出每一段的 px/cm 和它們相差多少；相差超過 2% 會提醒。</li>
          <li>到「單株」的 <b>④ 比較與匯出</b>，在「比例尺」選這個校正檔。指標會多出 cm、cm² 的選項，Excel 也會多出 <code>_cm</code>、<code>_cm2</code> 欄位。</li>
        </ol>
        <ul className="dots">
          <li><b>怎麼算</b>：比例尺 = 各段像素數的總和 ÷ 各段實際長度的總和。長度(cm) = 像素 ÷ px/cm；面積(cm²) = 像素數 ÷ (px/cm)²。</li>
          <li><b>只在尺的那個平面準確</b>：葉片長高、離鏡頭更近，就會被量得偏大。相機離尺 D cm、葉片高出 h cm 時，長度放大 D ÷ (D − h) 倍（例如 D = 50、h = 5：長度 +11%，面積 +23%）。在校正檔填相機距離，頁面會列出估計值。</li>
          <li><b>照片不能縮放過</b>：校正照片和植物照片的每個像素要代表同樣大小。切出來的單株小圖只要沒有縮放就可以用同一個比例尺。</li>
          <li><b>實驗會記住套用時的數值</b>：之後校正檔重新量或刪除，已套用的實驗不會自動改變；④ 會提醒，由你決定要不要改用新的。</li>
          <li>也可以不拍尺，在 ④ 選「手動輸入數值」直接填 px/cm。</li>
        </ul>
      </section>

      <section className="card" id="g-excel">
        <h2>8 · Excel 各分頁</h2>
        <ul className="dots">
          <li><code>README</code>：統計限制、單位、未納入的照片數。</li>
          <li><code>per_plant</code>：每株一列（照片路徑、條件、所有數值、<code>area_is_lower_bound</code> 是否超出畫面、人工修改次數）。</li>
          <li><code>per_condition</code>：每個條件 × 每個數值的 n、平均、SD、SE、CV、和對照差幾 %、Dunnett p 與信賴區間。</li>
          <li><code>omnibus_tests</code>：每個數值的 ANOVA 表（SS、df、MS、F、p、η²）、Levene、Shapiro–Wilk、Kruskal–Wallis。</li>
          <li><code>tukey_pairs</code>：每個數值、每兩個條件的 Tukey HSD（平均差、校正後 p、95% 信賴區間）；<code>per_condition</code> 的 <code>letters</code> 是分群字母。</li>
          <li><code>how_measured</code>：每個數值怎麼量（就是第 5 節）。<code>segmentation</code>：電腦怎麼找植株、黃框規則、參數。</li>
          <li><code>parameters</code>、<code>image_parameters</code>：實驗設定、軟體版本、每張照片實際用的參數。</li>
          <li><code>manual_edits</code>：每一次人工點擊與修改。<code>skipped</code>：沒納入分析的照片與原因。</li>
          <li>填了定植日的批次，<code>per_plant</code> 多一欄 <code>day</code>（日齡）；匯入採收表之後再多 <code>harvest_…</code>（採收數值）、<code>grade</code>（good／not_good）和 <code>grade_raw</code>（表裡的原文）。這些欄不做檢定。</li>
        </ul>
      </section>

      <section className="card" id="g-library">
        <h2>9 · 影像資料庫與自動標記</h2>
        <p><b>① 照片來源 → 實驗室資料庫</b> 可以看存在 4070 主機上的單株彩色影像（萵苣兩批、12 種光照、每兩天拍一次；存 Color.png；來源沒有 Color.png 的 1,473 筆改存合成影像）。選批次、日期、光照 → 點縮圖看原圖 → 按 <b>匯入並自動標記</b>，照片會複製進實驗、自動圈選並標好條件。</p>
        <ul className="dots">
          <li><b>條件怎麼命名</b>：實驗裡只有一個日期 → <code>A-1</code>；有好幾個日期 → <code>0608 A-1</code>；有好幾個批次 → <code>R1 0608 A-1</code>。可以在「③ 分組 → 儀器命名」改。</li>
          <li><b>自己上傳也一樣</b>：資料夾寫成 <code>A-1/2026-06-08_13-48-07/plant-03/</code>、<code>0608 A1/</code> 或 <code>0608_A-1/</code> 都讀得懂。</li>
          <li><b>一批一批比</b>：在「④ 比較」用快速選擇，一次只看某一天、某一種光照或某一批。</li>
          <li><b>合成影像</b>（縮圖有紫色「合成」標記）：來源沒有 Color.png 的紀錄，用學生的遮罩加 L630、L540、L450 三個波段合成。形狀指標可以照常用；顏色是近似值，<b>色相不要和儀器影像互比</b>。Excel 的 <code>image_source</code> 欄會標明。</li>
          <li><b>被直線切掉的遮罩</b>：有些遮罩在影像中間被一條直線切掉，會標 ✂（面積是低估值）。</li>
        </ul>
      </section>

      <section className="card" id="g-tray">
        <h2>10 · 整盤模式</h2>
        <p>一張照片裡有很多株（例如一整盤阿拉伯芥）。用顏色閾值（LAB a 通道）找綠色植株，滑桿可調閾值、最小面積、合併距離；碰到照片邊緣的植株會標示。每株的數值定義和第 5 節相同（不含不相連塊數）。整盤模式不存檔，每次分析一張。</p>
      </section>

      <section className="card" id="g-frames">
        <h2>11 · 整張切株：從原始照片切出每一株</h2>
        <p>儀器自己輸出的單株影像是照<b>固定格子</b>切的：葉片跨過格線就被切掉，隔壁株伸進來的葉子又留在格子裡。<b>① 照片來源 → 整張照片</b> 改從原始的整張照片（一張 4 或 6 株）切，每一株保留所有和它相連的葉片。切出的影像是<b>原尺寸</b>（外接方框加 30 px 透明邊，不縮放），所以設定比例尺後可以直接換成 cm、cm²。</p>
        <ol className="howto">
          <li><b>a 上傳整張照片</b>：把整張照片的資料夾拖進去。檔名有拍攝時間（<code>2026-06-26_12-41-00__Color.png</code>）而且實驗室資料庫裡有這個時間 → 批次、光照、株號自動填好；沒有就在 b 的「設定」自己填。</li>
          <li><b>b 逐張檢查分株</b>：每株一個顏色。分得對 → 按「分得對，切出，下一張」。葉片歸錯株 → 用「中心點」工具選那一株，點那片葉子。兩株疊在一起分不開 → 用「手動圈選」工具把該歸給某一株的範圍圈起來。株數不對 → 在「設定」填株數後按「重新自動找中心點」。</li>
          <li><b>c 切出與下載</b>：切出的植株已經在實驗裡，按「下一步」接著做 ② 檢查圈選、③ 分組、④ 比較；也可以按「下載切好的影像」拿到 ZIP（每株一個原尺寸的透明背景 PNG、<code>manifest.csv</code>、<code>README.txt</code>）。</li>
        </ol>
        <p><b>快速看過、一鍵切出其餘</b>：b 的「總覽」每張照片一張小圖。有問題的按「🚩 先不切」，再按「一鍵切出其餘」；標了 🚩 的不會切，之後點開來調整，調好切出後 🚩 自動拿掉。</p>
        <p><b>資料夾與處理（v0.14）</b>：上傳後，app 會從每個資料夾的名稱讀出處理（<code>A-1</code>、<code>紅光</code>、<code>0610_lettuce_5A</code> → A），日期從檔名的拍攝時間讀，株號在同一個處理裡照拍攝順序接著編（6 株 → 1–6，下一張 7–12）。b 的「總覽」最上面的「資料夾與處理」一列是一個資料夾在一天裡的照片：</p>
        <ul>
          <li><b>名稱猜錯</b>：改那一列左邊的欄位，按 Enter。猜的方法：把資料夾名稱切成字，拿掉日期、批次、每個資料夾都有的字（例如作物名稱）和只跟著日期變的數字，剩下的就是處理。只有一個資料夾時沒有東西可以比較，會整個留下來。</li>
          <li><b>一個資料夾裡有好幾個處理</b>：填「每個處理幾株」按 Enter，每一列自動分開；改某一列的大組，後面的名稱跟著變。照拍攝順序，一張照片屬於第 ⌊(它前面的株數 + 它自己株數的一半) ÷ 每個處理幾株⌋ 個處理，命名成「資料夾的處理-1、-2 …」（A-1、A-2）；想用別的名稱就在「處理名稱想自己取」照順序寫。</li>
          <li><b>黃色框</b> = 這個處理的株數不是你填的數字。通常是某張照片株數數錯（點照片打開來修），或那天有照片不照順序拍。</li>
          <li><b>✂</b>（兩張照片中間）= 從這張開始另一個處理；<b>⇆</b>（兩個處理中間）= 合併；處理名稱可以直接改。這樣調過的列會標「手動調過」，之後改規則不會動到它；要回到規則按「照規則重排」。</li>
          <li>照片的株數改過之後，後面照片的株號會沒接上：面板會出現「株號重新接續」，按一下。</li>
        </ul>
        <p className="small muted">這個方法靠 app 數每張照片的株數。用實驗室兩個完整拍攝日（62 張，12 個處理）對過資料庫：處理 62 張全對，其中 2 張株數少數 1 株、有被標成黃色。照片不照順序拍的日子一定要人看。</p>
        <p><b>個別照片另外填</b>：b 的「總覽」有「個別照片另外填」。在照片下方勾「選取」（或按「全選」「未填光照的」「選一個資料夾」；按住 Shift 再點 = 選一整段），填光照（需要的話加日期、批次），按「套用」。留白的欄位不會改。勾「株號接續編」時，選取的照片裡批次＋日期＋光照都相同的，會照拍攝順序接著編（4 株 → 1–4，下一張 5–8）。已經切出的照片改了條件會標成「改過，要重切」。</p>
        <p><b>電腦怎麼數株數</b>：資料庫沒有這張照片的紀錄、你也沒填株數時，電腦先把相連的綠色分成團，再把每一團模糊成「冠層密度」，有幾個密集的中心就算幾株，所以葉片互相碰到的幾株也分得開。在 88 張有資料庫株數的儀器照片上數對 85 張（舊的「一團算一株」是 62 張）；小苗有兩株靠太近、或葉片大面積重疊時仍會數錯，這時填株數再按「重新自動找中心點」。</p>
        <p><b>植物排列與編號</b>：b 上方可以設定整個實驗「每張幾株」和「編號順序」（8 種：橫排或直排、每排的方向、排與排的方向），按「套用」會改所有還沒切的照片，之後上傳的也照這個。某一張不一樣 → 打開那張，在「設定」另外選；盆子交錯擺放、哪一種都不合 → 用「點選順序編號」，照你要的順序一株一株點。</p>
        <p><b>做錯了想回上一步</b>：b 的右上有「↶ 復原上一步」（Ctrl+Z／⌘Z）。畫到一半的圈選退一個角；否則回到上一次更動中心點或手動圈選之前，可以連按。只記得打開這張照片之後的動作，「切出」不能用它復原。</p>
        <p><b>真的切不開怎麼辦？</b>由輕到重：（1）多放一個中心點；（2）手動圈選，分界由你畫，蓋過電腦的結果；（3）照片上根本看不出哪片葉子是誰的 → 兩株都照樣切出，它們會標「⇄ 相接」，在「單株分析」② 把不可信的那幾株按「排除這張」，不讓它們進統計；或是用「× 不是植株」把重疊的那一塊兩邊都不算（兩株的面積都是低估值）。哪一種都會記錄在 Excel 的 <code>frames</code> 分頁。</p>
        <table className="mini"><tbody>
          {Object.entries(meta?.frame_formulas ?? {}).map(([k, v]) => <tr key={k}><td style={{ textAlign: 'left', whiteSpace: 'nowrap' }}><code>{k}</code></td><td style={{ textAlign: 'left' }}>{v}</td></tr>)}
        </tbody></table>
        <ul className="dots">
          <li><b>相接的植株（⇄）</b>：兩株的葉片接在一起或疊在一起時，照片看不出重疊的地方是誰的。分界是「沿著葉片走到哪個中心點比較近」估計出來的，兩株的面積一邊多算、一邊少算。這些植株切出後會標「待確認」。</li>
          <li><b>超出照片（✂）</b>：葉片伸出照片邊緣的植株，面積是低估值，Excel 會標 <code>area_is_lower_bound</code>。</li>
          <li><b>顏色閾值</b>：只算綠色像素（LAB a ≤ 120，可在頁面上調）。很白的葉柄和很暗的陰影可能沒算進去；小苗的照片特別暗時，把閾值調高到 122–124 再按「重新自動找中心點」；和儀器輸出的遮罩不完全一樣，兩種來源的數值不要混在同一個比較裡。</li>
          <li><b>重新切出</b>會取代這張照片之前切出的植株，它們在「單株」的確認和分組標記要重做。</li>
          <li>Excel 的 <code>frames</code> 分頁記錄每張照片的中心點、參數、相接的植株；<code>per_plant</code> 的 <code>frame_file</code>、<code>frame_bbox</code> 記錄每株是從哪張照片的哪個位置切的。</li>
        </ul>
      </section>

      <section className="card" id="g-spectral">
        <h2>反射光譜與光譜指數</h2>
        <p>多光譜儀器每次拍攝除了彩色照片，還有 16 張波段照片（<code>…__L405.png</code> 到 <code>…__L980.png</code>），和彩色照片是同一個像素格。「整張切株」上傳儀器的整個資料夾時，波段照片會一起上傳；切株時，每一株多存一份 16 個波段的切圖，並算出各波段反射率和光譜指數。</p>
        <p><b>沒有光譜？</b>多半是上傳的資料夾裡只有彩色照片（例如只複製了彩色照片的備份）。把儀器上含波段照片的整個資料夾再放一次就會補上：波段照片照檔名開頭的拍攝時間對到彩色照片，資料夾名稱不同也對得上；彩色照片不會重複，已經切好的植株會自動補算。</p>
        <SpectrumFigure bands={meta?.spectral?.bands ?? []} />
        <ul className="dots">
          <li><b>看</b>：單株大圖的「波段」分頁（16 張切圖＋數值）；「④ 比較」的指標選單和「看光譜」。</li>
          <li><b>下載</b>：「整張切株 → c」的「連同每株的波段切圖一起下載」。每一株有彩色 PNG、遮罩、每個波段一張 16-bit PNG；植株以外是 0，<b>每個波段同一個刻度：像素值 ÷ 655.2 = 反射率(%)</b>。</li>
          <li><b>釋放空間</b>：切好之後，整張的波段原檔可以一鍵刪除（同一頁）。每一株的數值和波段切圖會留著；原檔刪掉的照片要重新切株時，得重新上傳波段照片。</li>
          <li><b>假色圖</b>：「波段」分頁上面的選單可以改看某一個指數或波段畫在植株上的樣子（深紫 = 低，黃 = 高；色階是這一株自己的範圍）。指數表數字後面的 ± 是這一株像素之間的標準差。</li>
          <li><b>只做分析</b>：把下載的切圖 ZIP 拖進「① 照片來源 → 單株照片」，就能在另一個實驗或另一台電腦直接分析，不需要整張的大檔；處理、日期、株號和光譜都會帶入。</li>
          <li><b>反射率怎麼換算</b>：每張波段 PNG 的檔頭記著有效位元數（sBIT，11 或 12），拍攝程式每次、每個波段各自決定。<span className="formula">反射率(%) = 16-bit 值 ÷ 2^(16 − sBIT) ÷ 4095 × 100</span>。所以<b>一定要用儀器輸出的原始檔</b>，另存或轉檔會把檔頭弄丟（app 會拒收）。</li>
          <li><b>用哪些像素</b>：彩色照片切出這一株的那些像素，去掉最外圈一個像素（邊緣的像素混到背景）。很小的苗去掉一圈會剩不到六成，就不去。</li>
          <li><b>和廠商軟體的差別</b>：同一次拍攝，app 的反射率比廠商高 1–5%（一般植株）到約 10%（小苗），因為廠商把邊緣像素也算進去。app 的數值和廠商 Excel 的數值不要混在一起比。</li>
          <li><b>過曝</b>：某一株在某個波段有超過 1% 的像素達到 16-bit 上限時，該波段的反射率和用到它的指數留空，Excel 的 <code>spectral_dropped_bands</code> 會列出波長。</li>
          <li>100% 對應儀器拍攝時的白色參考；這一點沒有另外用標準板查證。</li>
        </ul>
        <h3>指數公式：預設是 PlantCV 的定義，可以自己改</h3>
        <p>內建的指數是 PlantCV 4.11.3 <code>spectral_index</code> 模組的定義（app 的測試會逐一和 PlantCV 的函式比對），不是儀器廠商的公式檔。算式用標稱波長寫（R800 = 800 nm 的反射率，0–1）；儀器沒有剛好的波段時用最近的，但只在相差不超過容許波長差（預設 10 nm）時才算，差太多就不提供。每個像素先算，再對整株取平均。下面每張卡片的色條是光譜（藍、綠、紅、紅邊、近紅外），大的白點是這個指數用到的波段，小灰點是儀器的其他波段。</p>
        <p>在「④ 比較與匯出」指標下面的「✎ 指數公式」可以新增自己的算式、修改或刪除內建的、還原、匯出整份公式檔。修改存在這台電腦；匯出的公式檔放進 app 的下一次更新，所有人就會用同一份。</p>
        <div className="traitcards">{(meta?.spectral?.indices ?? []).map(k => { const d = meta.spectral.docs[k]; return d && <div key={k} className="tcard">
          <h3>{d.zh} <code>{k}</code></h3>
          <p><span className="k">代表什麼</span>{d.meaning}</p>
          <p className="formula">{d.formula}</p>
          <BandStrip bands={meta.spectral.bands} used={d.bands} />
          {d.caveat && <p><span className="k">注意</span>{d.caveat}</p>}</div> })}</div>
        <p className="small">這台儀器沒有夠近的波段、所以沒有提供的指數：{Object.entries(meta?.spectral?.docs ?? {}).filter(e => !e[0].startsWith('refl_') && !(meta.spectral.indices || []).includes(e[0])).map(e => e[1].zh).join('、') || '（無）'}。
          各波段反射率的欄位是 <code>refl_405</code> … <code>refl_980</code>（單位 %）。</p>
      </section>

      <section className="card" id="g-harvest">
        <h2>採收紀錄、好／不好與資料包</h2>
        <p>照片只知道植株每一天長什麼樣子。要讓模型學會「看一張冠層照片或幾個波段，就說這一株長得好不好」，每一張照片都要帶著兩件照片裡沒有的事：這一株<b>當時幾天大</b>，以及它<b>後來採收時的結果</b>。「⑤ 採收與資料包」就是把這兩件事接上去。</p>
        <ul className="dots">
          <li><b>日齡</b>：每一批填一個定植日（或播種日、實驗開始日），日齡 = 拍照日期 − 那一天。同樣的面積，第 10 天和第 20 天代表的意思完全不同；不同批次也要靠日齡才對得起來。</li>
          <li><b>採收表</b>：一列一株，用 批次＋處理＋株號 對到照片（和「比時間」用的是同一把鑰匙，所以每次拍照的順序要相同）。可以上傳自己的 Excel／CSV 再指出每一欄是什麼，也可以下載已列好每一株的空白表來填。名稱寫法不同沒關係（A1、a-1、A-01 都是 A-1）；名稱完全不同時（表裡是 Light01、照片是 A-1），匯入後逐一指出哪個是哪個，app 只會依順序先猜、不會自己套用。對不到的列會列出原因，不會默默丟掉。</li>
          <li><b>好／不好</b>：可以用表裡自己評的，或訂門檻讓 app 算（每一項都成立才算好，例如 鮮重 ≥ 某個數 而且 莖長 ≤ 某個數）。需要的數值沒填的植株是「不知道」，不會被當成不好。</li>
          <li><b>光條件</b>（選填）：每個批次＋處理的燈怎麼設（各色光的光量、每天照光幾小時），一格一格填或從 Excel 貼上；app 算出總光量和日累積光量。處理的名稱常常只是層架的名稱，同一個名稱在下一批可以是另一種光，所以要比光條件得靠這張表。app 本身不帶任何光配方。</li>
          <li><b>資料包</b>：一個 ZIP。<code>plants.csv</code> 每一株、每一個日期一列（冠層數值、光譜、日齡，再接採收數值和評級）；<code>harvest.csv</code> 每一株一列；<code>columns.csv</code> 解釋每一欄；<code>README.txt</code> 寫明評級規則和使用時要注意的事；可以連每一株的影像、遮罩和波段切圖一起附上。</li>
        </ul>
        <h3>這份資料能回答什麼、不能回答什麼</h3>
        <ul className="dots">
          <li><b>能</b>：某一天的冠層或光譜數值，和「這一株後來被評為好或不好」有沒有關係、最早哪一天看得出來。</li>
          <li><b>答案是實驗室的判斷</b>：好／不好不是量出來的。換一個人評、換一組門檻，答案就不同；所以規則會寫進每一份匯出檔，請不要拿掉。</li>
          <li><b>鮮重高不等於長得好</b>：徒長的植株可以很重。只用鮮重當答案，模型會把徒長學成「好」。</li>
          <li><b>同一株的每一天都帶同一個答案</b>：它說的是「這一株後來好不好」，不是「這一天看起來好不好」。早期的照片本來就可能看不出來。</li>
          <li><b>切訓練／測試資料要以植株為單位，最好以批次為單位</b>：同一株不同天的列非常像，隨機以列切會讓測試分數虛高。</li>
          <li><b>每個處理只有一層架</b>：模型可能學到的是「哪一層架」而不是「長得好不好」。要換一批沒看過的資料驗證才算數；目前只有兩批。</li>
          <li><b>不能直接回答「該怎麼調整」</b>：模型只能說「看起來像後來不好的那一類」。該往哪個方向調，要靠光條件的實驗結果，而不是這個分類本身。</li>
        </ul>
      </section>

      <section className="card" id="g-types">
        <h2>14 · 植物類型（香蕉）與沒有彩色照片的拍攝（v0.16）</h2>
        <p><b>模式在建立實驗的時候選</b>：「分析」頁最上面按「＋ 建立新實驗」，先選模式（蓮座型／香蕉），再取名字。實驗列上會一直顯示這個實驗的模式；要改的話在 ① 照片來源 → 整張照片 → a。v0.16 以前建立的實驗都是蓮座型。</p>
        <p>同一台儀器、同一塊黑布拍的照片，<b>找出植株像素</b>（去背）的方法每一種植物都一樣。不一樣的是<b>哪些葉片算同一株</b>，還有<b>每個數值該怎麼解讀</b>。所以每個實驗要選一個「植物類型」：在 <b>① 照片來源 → 整張照片 → a 上傳</b> 的最上面。v0.16 有兩種，萵苣的實驗不用動，結果和以前一樣。</p>
        <div className="ptgrid guidept">{(meta?.plant_types?.types ?? []).map(t => <div key={t.key} className="ptcard static">
          <TypeIcon kind={t.key} size={118} />
          <span className="pttext"><b>{t.zh}</b> <span className="muted small">{t.en}</span>
            <span className="small">{t.short}</span><span className="small muted">適用：{t.works_for}</span><span className="small muted">測過：{t.tested}</span></span></div>)}</div>
        <h3>為什麼香蕉不能用萵苣的分株方法</h3>
        <GroupingFigure />
        <ol className="howto">
          <li><b>先分團</b>：植株像素之間的空隙小於 <code>merge_px</code>（40 px）就算同一團。香蕉的葉柄很細、有時被上面的葉子擋住，這一步把斷開的葉片接回來。</li>
          <li><b>一團 = 一株</b>（每張株數填 0 時）。面積不到最大那團 5% 的碎片不算一株。</li>
          <li><b>找葉尖</b>：沿著植株像素走，離已經找到的葉尖最遠的地方就是下一個葉尖；剩下的最遠距離不到「最遠兩個葉尖之間距離」的 40% 就停（最多 8 個）。</li>
          <li><b>中心點</b> = 沿著葉片走到每個葉尖的路程加起來最短的那個像素。三片以上的葉子時，這個點就在葉柄匯合的地方（假莖）：往任何一片葉子裡移動，到那一片的路變短，到其他每一片的路都變長。只有兩個葉尖時取中點。</li>
          <li><b>分葉片</b>：和萵苣一樣，每個植株像素歸給「沿著植株走過去最近」的中心點。</li>
        </ol>
        <ul className="dots">
          <li><b>植株彼此相接</b>：會被當成一株。在 b 的「植物排列與編號」填每張株數，電腦會把最大的一團照位置分開、各找一個中心點。這時請看每個紅點有沒有落在假莖上，沒有就拖過去。<b>目前只在 4 張這樣的照片上試過，都分對了；照片少，請每張都看一眼。</b></li>
          <li><b>中心點放歪了</b>：打開那張照片，用「中心點」工具把紅點拖到假莖上，葉片會重新分。</li>
          <li><b>測試</b>（2026-12-12）：儀器上 8 個香蕉資料夾的 76 張整株照片（每張 1–3 株，共 132 株）。不填株數：72 張株數正確（同一批照片用萵苣的方法只有 20 張對）；另外 4 張是兩株的葉片碰在一起，被算成一株。這 4 張填上株數後都分對了。76 張裡 75 張沒有儀器的彩色照片，是用波段合成的。中心點大多落在假莖旁邊，有幾張偏到某一片葉子的基部；植株不相接時不影響分株。</li>
          <li><b>去背</b>：和萵苣同一條規則（LAB a ≤ 120、L ≥ 20）。香蕉幼葉上的暗紅色斑塊在這個門檻下還是算進葉片。<b>整片黃掉或褐化的組織目前不算進植株</b>（之後的版本會加「黃化、褐化也算植株」和綠色比例）。</li>
          <li><b>圓葉菸草、瓜類</b>還沒有做：等有整株照片再加。</li>
        </ul>
        <h3>同一個數值，在香蕉代表的事不一樣</h3>
        <SolidityTypeFigure />
        <p>實驗選了香蕉之後，④ 比較頁選指標時顯示的「代表什麼／注意」、Excel 的 <code>how_measured</code> 分頁，都會換成香蕉的解讀。公式和量法完全一樣，數字本身不變。第 5 節每張卡片下面有 <span className="typetag">香蕉</span> 標記的就是這些。</p>
        <h3>沒有彩色照片的拍攝：用波段合成</h3>
        <ComposeFigure />
        <ul className="dots">
          <li>儀器不一定每次都存彩色照片（<code>…__Color.png</code>）。以前這種拍攝不能用；現在只要有 <code>L630</code>、<code>L540</code>、<code>L450</code> 三張波段照片，app 就會合成一張彩色照片，再照一般流程找植株、切株。</li>
          <li>合成的照片在總覽標 <span className="compmark">合成</span>，切出的植株在 Excel 和資料包的 <code>colour_from</code> 欄是 <code>bands</code>。</li>
          <li>「一起上傳波段照片」沒有勾時，沒有彩色照片的拍攝還是會帶這三個波段（不然沒有東西可以看），所以這些植株會有 3 個波段的反射率、但算不出需要其他波段的指數。要完整的光譜就把勾打開。</li>
          <li>之後儀器的彩色照片補上傳了：還沒切株的合成照片會被儀器的照片取代。</li>
        </ul>
      </section>

      <section className="card" id="g-markers">
        <h2>15 · 指數圖的顏色與標記（v0.16）</h2>
        <p>有波段照片的植株，打開大圖（② 檢查圈選或 ④ 比較裡點一株）會多一個 <b>指數圖・標記</b> 分頁：把一個光譜指數或一個波段的反射率<b>畫在葉片上</b>，並且可以在上面<b>放標記</b>，讀出一小塊葉面或一整片葉子的數值。沒有波段照片的植株也可以放標記，只是只有面積。</p>
        <h3>顏色怎麼看</h3>
        <ScaleFigure />
        <table className="mini" style={{ maxWidth: 640 }}><thead><tr><th style={{ textAlign: 'left' }}>配色</th><th style={{ textAlign: 'left' }}>色帶（左 = 低，右 = 高）</th><th style={{ textAlign: 'left' }}>預設用在</th></tr></thead>
          <tbody>{Object.entries(meta?.display?.cmaps ?? {}).map(([k, c]) => <tr key={k}><td style={{ textAlign: 'left' }}>{c.zh}</td>
            <td><div style={{ width: 260, height: 12, borderRadius: 3, background: `linear-gradient(90deg, ${c.stops.join(', ')})` }} /></td>
            <td style={{ textAlign: 'left' }}>{k === 'rainbow' ? 'NDVI 等所有指數、各波段反射率' : k === 'water' ? 'WI 水分指數（乾 = 黃褐，含水多 = 藍）' : '可以自己改選'}</td></tr>)}</tbody></table>
        <ul className="dots">
          <li><b>彩虹</b>：數值高 = 紅，低 = 藍，中間是綠和黃。這是 matplotlib 的 turbo 色帶（去掉兩端太暗的部分）。<b>注意</b>：「高」不一定是「好」——花青素指數 ARI 高（紅）代表花青素多，常常是逆境。</li>
          <li><b>水分指數 WI</b> 預設用黃褐→藍，和一般水分圖的習慣一樣。其他指數如果想換配色，在圖下面的「配色」選。</li>
          <li><b>固定範圍</b>（預設）：每個指數有一個預設的最小值和最大值（下表），這個實驗的每一株都用它。超出範圍的像素畫成最兩端的顏色。</li>
          <li><b>這一株自動</b>：用這一株自己第 2–98 百分位的數值當範圍（v0.15 的畫法）。對比最強，但不能和別株比顏色。</li>
          <li><b>照這個實驗的植株訂</b>：預設範圍是照萵苣和香蕉的照片訂的，別的作物或逆境處理可能整片偏一端。按這個鈕，會用這個實驗的植株（最多 60 株）重新訂一個範圍，存在這個實驗裡。也可以自己填最小、最大值。</li>
          <li>顏色只影響<b>圖</b>，不影響任何數值：表格、Excel、標記算出來的數字都一樣。</li>
        </ul>
        <details><summary>每個指數預設的範圍</summary>
          <table className="mini" style={{ maxWidth: 520 }}><thead><tr><th style={{ textAlign: 'left' }}>數值</th><th>最小（藍）</th><th>最大（紅）</th></tr></thead>
            <tbody>{Object.entries(meta?.display?.ranges ?? {}).map(([k, r]) => <tr key={k}><td style={{ textAlign: 'left' }}>{meta?.spectral?.docs?.[k]?.zh || k.toUpperCase()}</td><td>{r.lo}</td><td>{r.hi}</td></tr>)}
              {(meta?.display?.band_ranges ?? []).map(r => <tr key={r.nm}><td style={{ textAlign: 'left' }}>{r.nm} nm 反射率</td><td>{r.lo}%</td><td>{r.hi}%</td></tr>)}</tbody></table>
          <p className="small muted">這些範圍是看了 70 株萵苣和 3 株香蕉的像素分布訂的（大約涵蓋第 2 到第 98 百分位，取整數）。自己加的指數沒有預設範圍，一開始是「這一株自動」。</p></details>
        <h3>標記：點、圓、方框、外框</h3>
        <MarkerShapesFigure />
        <ol>
          <li>選工具：<b>點</b>（點一下）、<b>圓</b>（從圓心往外拖）、<b>方框</b>（從一角拖到對角）、<b>外框</b>（沿著葉緣按住拖一圈，放開就完成；或一個角一個角點，點回第一個角或按 Enter 完成）。</li>
          <li>名稱可以先填（例如「葉中央」「病斑」「第 3 葉」）；留白會自動叫 圓1、圓2…，之後在右邊表格直接改。</li>
          <li>外框勾「這是一片葉子」的話，表格會另外告訴你畫了幾片葉子、合計佔整株多少。<b>葉片數是你畫了幾片，不是電腦數的。</b></li>
          <li><b>移動</b>：按住標記的<b>編號</b>拖曳（任何工具下都可以）；用「選取／移動」工具時，按住標記裡面任何地方都能拖。</li>
          <li><b>改大小</b>：點一下標記把它選起來，它會出現白色小方塊——圓在右邊緣（拖它改半徑）、方框在右下角（拖它改寬高）、外框在每個角（拖它改形狀；角超過 60 個的手畫外框只能整個移動）。</li>
          <li>按 Delete 或表格的 ✕ 刪除。</li>
        </ol>
        <h3>放大看細部</h3>
        <ul className="dots">
          <li><b>滑鼠滾輪</b>：以游標的位置為中心放大、縮小；或用圖右上角的 ＋／－（鍵盤 + / −），「全圖」（鍵盤 0）回到整株。最多放大 24 倍，放到很大時會看到一格一格的<b>原始像素</b>（不做平滑），一格就是儀器拍到的一個像素。</li>
          <li><b>平移</b>：放大之後，用「選取／移動」工具按住空白處拖曳，或在任何工具下按住滑鼠中鍵拖曳。</li>
          <li><b>旁邊並排 RGB 彩色照片</b>（預設打開，圖上方可以關）：左邊是指數圖，右邊是同一株的彩色照片。兩張一起放大、一起移動，標記兩邊都看得到，在哪一張畫都可以——在彩色照片上看到病斑就直接圈，數值是同一個位置的指數。</li>
          <li>放大時照樣可以畫標記、移動標記；標記的線和編號在畫面上維持一樣粗細。彩色照片（「看哪一個數值」選最下面那一項）也可以這樣放大。</li>
        </ul>
        <h3>整株和每個標記的全部數值</h3>
        <ul className="dots">
          <li>右邊的<b>「整株與每個標記的數值」</b>表有兩頁：<b>光譜指數</b>（NDVI、NDRE、花青素 ARI、類胡蘿蔔素 CRI、水分 WI…，儀器的 16 個波段可以算 25 個）和<b>各波段反射率</b>（16 個波段的反射光譜）。每一列是一個數值，欄是整株（平均和 SD）和每個標記。</li>
          <li>指數是用這一株每個波段的反射率、照 <b>PlantCV</b> 的公式算的（第 12 節有每個指數的公式、用到哪些波段、怎麼解讀）。</li>
          <li><b>點表裡的一列</b>，左邊的圖就換成那個指數（或波段）的彩虹圖，標記表也跟著換；也可以用圖上面的「看哪一個數值」選。</li>
          <li><b>沒有指數？</b> 指數需要那幾個波段的照片。只匯入彩色照片、或只有合成彩色用的 3 個波段（630、540、450 nm）時算不出來，表格會寫出原因。把同一批拍攝的 16 個波段照片補進來（① 照片來源 → 整張照片，勾「一起上傳波段照片」，或從儀器再匯入一次同一個資料夾），已經切好的植株不用重切，波段和指數會自動補上。</li>
        </ul>
        <p>每個標記的數值：</p>
        <table className="mini"><tbody>
          <tr><td style={{ textAlign: 'left' }}><b>面積</b></td><td style={{ textAlign: 'left' }}>形狀裡面屬於這一株的像素數。實驗有比例尺的話同時給 cm²（像素 ÷ 每公分像素數²）。</td></tr>
          <tr><td style={{ textAlign: 'left' }}><b>幾 % 在植株上</b></td><td style={{ textAlign: 'left' }}>面積 ÷ 形狀本身的大小。不到 100% 表示圈到了黑布或鄰株，那些像素沒有算。</td></tr>
          <tr><td style={{ textAlign: 'left' }}><b>各波段反射率</b></td><td style={{ textAlign: 'left' }}>那些像素的平均反射率（%）和標準差；右邊的小圖是每個標記的光譜曲線，虛線是整株。</td></tr>
          <tr><td style={{ textAlign: 'left' }}><b>各指數</b></td><td style={{ textAlign: 'left' }}>每個像素先算指數再平均（和整株的算法一樣），以及像素之間的標準差。這一株過曝的波段不用、植株最外圈一個像素（和黑布混在一起）不用，都和整株一樣。</td></tr>
        </tbody></table>
        <h3>在另一株放一樣大的標記</h3>
        <SameSizeFigure />
        <ul className="dots">
          <li>換到下一株，選 <b>沿用大小</b>，從清單選一個之前畫過的（名稱 · 大小 · 已經放在幾株上），在圖上點一下就放上同名、同樣大小的標記。外框也可以沿用（形狀照搬，不會旋轉或縮放）。</li>
          <li>標記的大小是<b>像素</b>。同一個實驗、同一台儀器、同樣的拍攝距離，同樣的像素數就是同樣的實際面積。不同高度的植株離鏡頭遠近不同，同樣的像素代表的實際面積會差一點（高的植株看起來比較大）——用株高校正面積是下一個階段要做的。</li>
          <li><b>④ 比較 → 看標記</b>：同一個名稱的標記排在一起，每個條件列出標記數、平均、SD；同一個名稱如果有不同大小會提醒。每一個標記的數值都在 Excel 的 <code>markers</code> 分頁和資料包的 <code>markers.csv</code>。</li>
          <li>這裡<b>不做統計檢定</b>：標記放在哪裡是人決定的，同一株上的幾個標記也不是獨立的重複。要比較處理，請每株放同名的標記，以「株」為單位做檢定。</li>
          <li>重新圈選（改了哪些區塊算這一株）或改了指數公式之後，標記的數值會自動重算；標記的位置不會動。</li>
        </ul>
        <p className="small muted">類似的功能：PlantCV 的 <code>roi.circle</code>／<code>roi.rectangle</code>／<code>roi.custom</code> 是同一個概念（在影像上訂一塊區域再量）；這裡為了能在瀏覽器裡直接畫，用 OpenCV 畫出同樣的區域，指數的公式仍然是 PlantCV 的。</p>
      </section>
      <section className="card" id="g-stress">
        <h2>16 · 逆境試驗：黃化、褐化也算植株（v0.16）</h2>
        <p>app 原本只把<b>綠色</b>的像素當成植株。做病害、藥害、缺水這類試驗時，葉片會變黃、變褐、乾枯：這些正是要量的部分，卻被當成背景漏掉，面積少算，整株的指數平均也只反映還健康的部分。每個實驗有一個選項「<b>什麼算植株</b>」，選<b>逆境</b>就把它們算回來。萵苣、香蕉都可以用。</p>
        <StressFigure />
        <h3>在哪裡選</h3>
        <ul className="dots">
          <li><b>建立實驗時</b>：選完模式（植物），第 2 步選「一般（只算綠色）」或「逆境（黃化、褐化也算）」。實驗列的模式旁邊會顯示「＋逆境」。</li>
          <li><b>已經有的實驗</b>：① 照片來源 → 整張照片 → a 上傳，植物類型下面那一塊。切換時電腦會把每一張整張照片的植株範圍重新找一次（中心點、株號、手動圈選不動）；植株範圍有變的照片會標成「改過，要重切」，按「一鍵切出其餘」換成新的。<b>重切會換掉那些植株原本的單株影像</b>，它們上面的確認和標記要重做，所以最好在開始檢查之前就決定。</li>
          <li>沒有選過的實驗（包括 v0.16 以前建立的）是「一般」，結果和以前完全一樣。</li>
        </ul>
        <h3>哪些像素會被算進來</h3>
        <p>綠色的判定不變。另外加上的「黃褐」像素要同時符合：</p>
        <table className="mini" style={{ maxWidth: 760 }}><tbody>
          <tr><td style={{ textAlign: 'left' }}><b>顏色偏黃、不偏紅</b></td><td style={{ textAlign: 'left' }}>LAB b ≥ 138 而且 a ≤ 150：黃到偏橘、褐色、灰褐色的組織。牆面、盆緣、珍珠石是灰白色（b 約 128–131），不會進來。</td></tr>
          <tr><td style={{ textAlign: 'left' }}><b>不暗</b></td><td style={{ textAlign: 'left' }}>LAB L ≥ 70。盆土是褐色但很暗（L 約 15–25），黑布更暗，都不會進來。</td></tr>
          <tr><td style={{ textAlign: 'left' }}><b>連在植株上</b></td><td style={{ textAlign: 'left' }}>是實心的一塊（至少 60 個像素），而且沿著黃褐色的像素可以連到綠色的植株，中間的空隙不超過 16 個像素（乾掉的葉柄只有幾個像素寬）。</td></tr>
          <tr><td style={{ textAlign: 'left' }}><b>或是葉片裡的斑點</b></td><td style={{ textAlign: 'left' }}>被植株包住的黃褐色斑點，不論大小都算。</td></tr>
        </tbody></table>
        <p className="small muted">測過：{meta?.plant_types?.stress?.tested}</p>
        <h3>數值會怎麼變</h3>
        <ul className="dots">
          <li><b>量的是整個冠層</b>：黃褐色的部分算進來以後，就和綠色的部分是同一株。面積、凸包、緊密度、周長這些形狀數值，色相、L*a*b* 這些顏色數值，還有光譜指數（有波段照片時），都是「綠色＋黃褐」整株一起算。</li>
          <li><b>不另外給黃化面積、黃化比例</b>，外框圖和單株影像也不把黃褐的部分另外標出來：黃化和健康組織的交界在整株的尺度切不準。這些數值留到葉片一片一片分析的時候再量。</li>
          <li>同一張照片開和不開這個選項，數值會不一樣。<b>同一個實驗裡的對照組和處理組用的是同一個選項</b>，可以直接比；開和不開的兩個實驗不要混著比。</li>
          <li>想看某一塊黃化或病斑的指數：在大圖的「指數圖・標記」分頁，對著並排的彩色照片把那一塊圈起來（說明第 15 節）。</li>
        </ul>
        <h3>還做不到的</h3>
        <ul className="dots">
          <li><b>掉在盆土或黑布上、沒有連到植株的枯葉不算</b>，目前也不能用手動的方式加進來（手動圈選只能分配已經判成植株的像素）。</li>
          <li><b>紅紫色（花青素累積）和漂白成白色的組織不算</b>：顏色和盆緣、牆面太接近，還沒有可靠的分法。</li>
          <li><b>軟體分不出病徵、藥害和自然老化</b>：下位葉自然枯黃也會算進來。健康的對照組通常也有一點點（面積的 0–1 %），請用對照組當基準。</li>
          <li><b>淡黃、黃綠色的葉子本來就算植株</b>（LAB a 還在綠色那一邊），開不開這個選項都一樣。輕微黃化請看藍黃軸 b*、色相，或光譜的葉綠素類指數。</li>
          <li>盆土表面如果鋪了黃褐色、偏亮的介質（例如蛭石），緊貼植株的部分可能被算進來：看外框圖確認，必要時用「不是植株」的中心點（株號 0）排除。</li>
        </ul>
      </section>
    </div>
  )
}
