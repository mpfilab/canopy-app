import { useCallback, useEffect, useMemo, useState } from 'react'
import { api } from './lib.js'
import StepUpload from './StepUpload.jsx'
import StepReview from './StepReview.jsx'
import StepGroup from './StepGroup.jsx'
import StepCompare from './StepCompare.jsx'
import StepHarvest from './StepHarvest.jsx'
import FrameMode from './FrameMode.jsx'
import LibraryMode from './LibraryMode.jsx'

const SOURCES = [
  { k: 'frames', t: '整張照片（一張好幾株）', d: '儀器拍的原始整張照片。先把每一株完整切出來，再進到下一步。' },
  { k: 'upload', t: '單株照片（一張一株）', d: '已經是一株一張的影像，例如儀器輸出的 Color.png 或自己去背的照片。' },
  { k: 'library', t: '實驗室資料庫', d: '存在 4070 上的單株影像（學生的 Greenhouse 資料庫）。選批次、日期、光照後匯入。' },
]


export default function SingleMode({ eid, meta, refreshExps, openGuide, openScale }) {
  const [data, setData] = useState(null)
  const [step, setStep] = useState(1)
  const [err, setErr] = useState(null)
  const [startId, setStartId] = useState(null)
  const [source, setSource] = useState(null)        // step 1: 'upload' | 'frames' | 'library'

  const load = useCallback(async (id) => {
    if (!id) { setData(null); return }
    try { setData(await api(`/api/exps/${id}`)) } catch (e) { setErr(e.message); setData(null) }
  }, [])
  const reload = useCallback(() => { load(eid); refreshExps() }, [load, refreshExps, eid])
  useEffect(() => { load(eid) }, [eid, load])
  // first time an experiment opens: jump to the first step that still needs work
  useEffect(() => {
    if (!data) return
    const ims = data.images
    setStep(!ims.length ? 1 : ims.some(i => i.status === 'check') ? 2 : ims.some(i => !i.condition && !i.excluded) ? 3 : 4)
    setSource(ims.some(i => i.meta?.image_source === 'frame_cut') ? 'frames' : ims.some(i => i.meta?.library_id) ? 'library' : null)
  }, [data?.exp?.id]) // eslint-disable-line react-hooks/exhaustive-deps

  const exp = data?.exp
  const images = useMemo(() => data?.images ?? [], [data])
  const conditions = useMemo(() => data?.conditions ?? [], [data])
  const patchImage = useCallback(s => setData(D => D && ({ ...D, images: D.images.map(i => i.id === s.id ? { ...i, ...s } : i) })), [])
  const patchExp = async body => { try { await api(`/api/exps/${exp.id}`, { method: 'PATCH', body: JSON.stringify(body) }); reload() } catch (e) { setErr(e.message) } }

  const nCheck = images.filter(i => i.status === 'check').length
  const nUnassigned = images.filter(i => !i.condition && !i.excluded).length
  const STEPS = [
    { n: 1, t: '照片來源', s: images.length ? `${images.length} 株` : '還沒有照片', done: images.length > 0 },
    { n: 2, t: '檢查圈選', s: !images.length ? '—' : nCheck ? `${nCheck} 張待確認` : '都確認了', done: images.length > 0 && !nCheck, warn: nCheck > 0 },
    { n: 3, t: '分組', s: !images.length ? '—' : nUnassigned ? `${nUnassigned} 張未分組` : `${conditions.length} 個條件，已分好`, done: images.length > 0 && !nUnassigned, warn: images.length > 0 && nUnassigned > 0 },
    { n: 4, t: '比較與匯出', s: exp?.control ? `對照 ${exp.control}` : '選對照組', done: false },
    { n: 5, t: '採收與資料包', s: data?.n_harvest ? `${data.n_harvest} 株有採收紀錄` : '選用：接上採收結果', done: !!data?.n_harvest },
  ]

  return (
    <div className="single">
      {err && <div className="msg errbar" onClick={() => setErr(null)}>⚠️ {err}（點一下關閉）</div>}
      {exp && <>
        <nav className="stepper">
          {STEPS.map(s => <button key={s.n} className={`stp ${step === s.n ? 'on' : ''} ${s.done ? 'done' : ''} ${s.warn ? 'warn' : ''}`} onClick={() => setStep(s.n)}>
            <span className="no">{s.done && step !== s.n ? '✓' : s.n}</span><span className="tt">{s.t}<small>{s.s}</small></span></button>)}
        </nav>
        {step === 1 && <>
          <section className="card">
            <h2 className="srch">① 照片來源：這個實驗的照片從哪裡來？</h2>
            <div className={`methods ${meta?.library ? '' : 'two'}`}>
              {SOURCES.filter(x => x.k !== 'library' || meta?.library).map(x => <button key={x.k} className={`mcard ${source === x.k ? 'on' : ''}`} onClick={() => setSource(x.k)}>
                <b>{x.t}</b><span>{x.d}</span></button>)}
            </div>
            {!source && <p className="muted small" style={{ marginBottom: 0 }}>選一種。之後可以回來用另一種再加照片；三種來源的照片都會進到同一個實驗。</p>}
          </section>
          {source === 'upload' && <StepUpload exp={exp} images={images} reload={reload} onNext={() => setStep(2)} setErr={setErr} />}
          {source === 'frames' && <FrameMode meta={meta} eid={exp.id} openGuide={openGuide} onChanged={reload} onDone={() => { reload(); setStep(2) }} />}
          {source === 'library' && <LibraryMode eid={exp.id} expName={exp.name} onImported={reload} onDone={() => { reload(); setStep(2) }} />}
        </>}
        {step === 2 && <StepReview key={exp.id} exp={exp} images={images} meta={meta} patchImage={patchImage} reload={reload}
          onNext={() => setStep(nUnassigned ? 3 : 4)} openGuide={openGuide} setErr={setErr} startId={startId} clearStart={() => setStartId(null)} />}
        {step === 3 && <StepGroup exp={exp} images={images} conditions={conditions} meta={meta} reload={reload} onNext={() => setStep(4)} setErr={setErr}
          openImage={id => { setStartId(id); setStep(2) }} />}
        {step === 4 && <StepCompare exp={exp} images={images} conditions={conditions} meta={meta} patchExp={patchExp} scaleStatus={data.scale_status} spectralKeys={data.spectral_keys} spectralStale={data.spectral_stale} traitsOld={data.traits_old} reload={reload}
          openImage={id => { setStartId(id); setStep(2) }} openGuide={openGuide} openScale={openScale} setErr={setErr} />}
        {step === 5 && <StepHarvest exp={exp} images={images} openGuide={openGuide} setErr={setErr} onChanged={reload} />}
      </>}
    </div>
  )
}
