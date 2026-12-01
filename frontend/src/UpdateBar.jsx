import { useEffect, useRef, useState } from 'react'
import { api } from './lib.js'

// One-click update of a copy installed on someone's own computer (backend/update.py).
// The lab server answers local=false and nothing is shown.
const STATE_TEXT = {
  checking: '向 GitHub 確認版本…',
  downloading: '下載新版中…',
  unpacking: '解開並檢查下載的內容…',
  restarting: '安裝新版並重新啟動中…',
}
const sleep = ms => new Promise(r => setTimeout(r, ms))

export default function UpdateBar({ upd, note, setNote }) {
  const [hidden, setHidden] = useState(false)
  const [phase, setPhase] = useState(null)        // null | 'working' | 'failed'
  const [text, setText] = useState('')
  const alive = useRef(true)
  useEffect(() => () => { alive.current = false }, [])
  if (!upd?.local) return null

  const run = async () => {
    const target = upd.latest
    if (!window.confirm(`要更新到 v${target} 嗎？\n\n• app 會重新啟動，通常不到一分鐘。\n• 正在上傳或切株的話，請等它做完再更新。\n• 實驗和照片不會被動到。`)) return
    setNote(null); setPhase('working'); setText(STATE_TEXT.checking)
    const fail = msg => { if (alive.current) { setPhase('failed'); setText(msg) } }
    try { await api('/api/update/apply', { method: 'POST' }) } catch (e) { fail(e.message); return }
    let down = false
    const t0 = Date.now()
    while (alive.current && Date.now() - t0 < 30 * 60e3) {
      await sleep(1000)
      let s
      try { s = await api('/api/update') } catch { down = true; setText(STATE_TEXT.restarting); continue }
      if (s.current === target) { window.location.reload(); return }
      if (s.job.state === 'error') { fail(`更新沒有完成：${s.job.message}`); return }
      if (down && s.job.state === 'idle') { fail(`安裝沒有完成，目前仍是 v${s.current}。請看「Start Canopy」那個視窗裡的訊息，把它複製下來傳給實驗室。`); return }
      setText(STATE_TEXT[s.job.state] || STATE_TEXT.restarting)
    }
    fail('等了 30 分鐘還沒有完成。請看「Start Canopy」那個視窗裡的訊息。')
  }

  if (phase === 'working') return (
    <div className="panel updbar" role="status">
      <p><b>更新中</b> <span>{text}</span></p>
      <p className="muted">請不要關閉「Start Canopy」那個視窗。完成後這一頁會自己重新整理（套件有更動的版本要多等幾分鐘）。</p>
    </div>
  )
  if (phase === 'failed') return (
    <div className="panel updbar">
      <p className="warnc">⚠️ {text}</p>
      <p className="muted">原來的版本還在，可以照常使用。也可以改用 <a href={upd.repo} target="_blank" rel="noreferrer">GitHub</a> 下載後重新安裝。</p>
      <div className="row"><button className="ghost" onClick={() => setPhase(null)}>知道了</button></div>
    </div>
  )
  if (upd.available && !hidden) return (
    <div className="panel updbar">
      <p><b>有新版 v{upd.latest}</b>（你現在用的是 v{upd.current}）</p>
      {upd.can_apply
        ? <>
          <p className="muted">按「更新」後會自動下載、安裝、重新啟動，實驗和照片不會被動到。</p>
          <div className="row"><button onClick={run}>更新</button><button className="ghost" onClick={() => setHidden(true)}>這次先不要</button></div>
        </>
        : <>
          <p className="muted">這次不是用「Start Canopy」啟動的，不能在這裡直接更新。請關掉 app，到 CanopyApp 資料夾點兩下「Start Canopy」啟動，再按更新；或用你原本的安裝方式更新。</p>
          <div className="row"><button className="ghost" onClick={() => setHidden(true)}>知道了</button></div>
        </>}
    </div>
  )
  if (note) return <div className={'msg updnote' + (note.bad ? ' warnc' : '')} onClick={() => setNote(null)}>{note.text}（點一下關閉）</div>
  return null
}
