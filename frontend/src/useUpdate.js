import { useEffect, useState } from 'react'
import { api } from './lib.js'

// State of the one-click update (backend/update.py): what GitHub has, and the answer to a manual 檢查更新.
export function useUpdate() {
  const [upd, setUpd] = useState(null)
  const [note, setNote] = useState(null)
  const [checking, setChecking] = useState(false)
  useEffect(() => { api('/api/update').then(setUpd).catch(() => {}) }, [])
  const check = async () => {
    setChecking(true); setNote(null)
    try {
      const s = await api('/api/update?refresh=true'); setUpd(s)
      setNote(s.error ? { bad: true, text: s.error } : s.available ? null : { text: `已經是最新版（v${s.current}）。` })
    } catch (e) { setNote({ bad: true, text: e.message }) }
    setChecking(false)
  }
  return { upd, note, setNote, check, checking }
}
