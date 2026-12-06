import { useEffect, useRef, useState } from 'react'
import { api } from '../api'
import { fromLocalInput } from '../time'

// Create a poll (P10.7): question, 2–10 options, single/multiple, anonymous, optional closing time.
export default function PollDialog({ chatId, onClose, onSent }) {
  const dialog = useRef(null)
  const [question, setQuestion] = useState('')
  const [options, setOptions] = useState(['', ''])
  const [multiple, setMultiple] = useState(false)
  const [anonymous, setAnonymous] = useState(false)
  const [closes, setCloses] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  // Same rule as ForwardDialog: never close() in a cleanup (StrictMode runs effects twice).
  useEffect(() => {
    if (!dialog.current.open) dialog.current.showModal()
  }, [])

  const setOption = (i, v) => {
    const next = options.map((o, j) => (j === i ? v : o))
    // A new empty row appears once the last one is used (max 10).
    if (i === next.length - 1 && v.trim() && next.length < 10) next.push('')
    setOptions(next)
  }

  async function create(e) {
    e.preventDefault()
    setBusy(true)
    setError('')
    try {
      const message = await api(`/chats/${chatId}/polls`, {
        method: 'POST',
        body: { question, options: options.filter((o) => o.trim()), multiple, anonymous, closes_at: fromLocalInput(closes) },
      })
      onSent(message)
    } catch (err) {
      setError(err.message)
      setBusy(false)
    }
  }

  return (
    <dialog ref={dialog} className="dialog" onClose={onClose} aria-labelledby="poll-title">
      <form className="poll-form" onSubmit={create}>
        <header className="dialog-header">
          <h2 id="poll-title">New poll</h2>
          <button type="button" className="icon-btn" onClick={onClose} aria-label="Close">
            ✕
          </button>
        </header>
        <input value={question} onChange={(e) => setQuestion(e.target.value)} placeholder="Question" maxLength={300} required autoFocus />
        {options.map((o, i) => (
          <input
            key={i}
            value={o}
            onChange={(e) => setOption(i, e.target.value)}
            placeholder={`Option ${i + 1}`}
            maxLength={100}
            aria-label={`Option ${i + 1}`}
          />
        ))}
        <label className="poll-check">
          <input type="checkbox" checked={multiple} onChange={(e) => setMultiple(e.target.checked)} /> Allow several answers
        </label>
        <label className="poll-check">
          <input type="checkbox" checked={anonymous} onChange={(e) => setAnonymous(e.target.checked)} /> Anonymous (hide who voted)
        </label>
        <label className="poll-check">
          Closes (optional)
          <input type="datetime-local" value={closes} onChange={(e) => setCloses(e.target.value)} />
        </label>
        {error && <p className="auth-error">{error}</p>}
        <footer className="dialog-footer">
          <button type="submit" className="primary-btn" disabled={busy || !question.trim() || options.filter((o) => o.trim()).length < 2}>
            {busy ? 'Sending…' : 'Send poll'}
          </button>
        </footer>
      </form>
    </dialog>
  )
}
