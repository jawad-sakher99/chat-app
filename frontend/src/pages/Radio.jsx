import { useCallback, useEffect, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { api } from '../api'
import { useAuth } from '../auth'
import { useChats } from '../chats'
import { useRealtimeEvents } from '../realtime'
import { timeOf } from '../time'
import { formatDuration, useVoiceRecorder } from '../useVoiceRecorder'
import { displayName } from '../components/Avatar'
import VoicePlayer from '../components/VoicePlayer'

// Radio (/radio): walkie-talkie for organizers + admins.
// It is a normal chat (kind "radio") holding voice notes: the upload, storage, live
// delivery and push for closed apps are the existing voice-note code. What's new is
// hold-to-talk and auto-play (useRadioAutoPlay, mounted once in ChatLayout).
const HISTORY = 30

const useRadioChat = () => useChats().chats?.find((c) => c.kind === 'radio')

// Play every new clip from someone else as soon as it arrives, on any screen.
// Browsers only allow this after the user has tapped the page once; iOS with the app
// closed gets a normal push instead (known limit).
export function useRadioAutoPlay() {
  const { user } = useAuth()
  const radio = useRadioChat()
  useRealtimeEvents((event) => {
    const m = event.type === 'message.new' ? event.message : null
    if (!radio || !m || m.chat_id !== radio.id || m.kind !== 'voice' || m.sender_id === user.id) return
    if (!m.media_url) return
    new Audio(m.media_url).play().catch(() => {}) // blocked autoplay: the clip is still in the list
  })
}

export default function Radio() {
  const { user } = useAuth()
  const radio = useRadioChat()
  const voice = useVoiceRecorder()
  const [clips, setClips] = useState(null) // newest first
  const [error, setError] = useState('')
  const [sending, setSending] = useState(false)
  const held = useRef(false) // is the button pressed right now?

  const add = (list) =>
    setClips((prev) => {
      const seen = new Set((prev ?? []).map((c) => c.id))
      return [...list.filter((c) => c.kind === 'voice' && !seen.has(c.id)), ...(prev ?? [])]
    })

  const radioId = radio?.id
  const load = useCallback(async () => {
    if (!radioId) return
    try {
      const page = await api(`/chats/${radioId}/messages?limit=${HISTORY}`)
      setClips(page.filter((m) => m.kind === 'voice' && !m.deleted_at).reverse())
    } catch (err) {
      setError(err.message)
    }
  }, [radioId])
  useEffect(() => {
    load()
  }, [load])

  useRealtimeEvents((event) => {
    if (event.type === 'message.new' && event.message.chat_id === radioId) add([event.message])
    if (event.type === 'resync') load()
  })

  async function press() {
    if (held.current || sending) return
    held.current = true
    setError('')
    try {
      await voice.start()
      if (!held.current) voice.cancel() // let go while the mic permission prompt was open
    } catch (err) {
      held.current = false
      setError(err.message)
    }
  }

  async function release() {
    if (!held.current) return
    held.current = false
    const result = await voice.stop()
    if (!result || result.durationMs < 500) return // a tap, not a message
    const ext = result.mimeType.includes('mp4') ? 'm4a' : result.mimeType.includes('ogg') ? 'ogg' : 'webm'
    const form = new FormData()
    form.append('file', result.blob, `radio.${ext}`)
    form.append('duration_ms', Math.max(1, Math.round(result.durationMs)))
    setSending(true)
    try {
      add([await api(`/chats/${radioId}/messages/voice`, { method: 'POST', body: form })])
    } catch (err) {
      setError(err.message)
    } finally {
      setSending(false)
    }
  }

  const nameOf = (id) => {
    if (id === user.id) return 'You'
    const m = radio?.members.find((x) => x.id === id)
    return m ? displayName(m) : 'Someone'
  }

  return (
    <div className="conversation radio-page">
      <header className="topbar conversation-header">
        <Link to="/" className="icon-btn back-btn mobile-only" aria-label="Back to chats">
          ←
        </Link>
        <div className="conversation-title">
          <strong>Radio</strong>
          <span className="muted">Organizers · {radio?.members.length ?? 0} on the channel</span>
        </div>
      </header>

      <div className="admin-body">
        {!radio && <p className="search-hint">The Radio is for organizers.</p>}
        {error && <p className="auth-error">{error}</p>}

        {radio && (
          <div className="radio-ptt">
            <button
              type="button"
              className={`ptt-btn ${voice.recording ? 'is-live' : ''}`}
              disabled={sending}
              onPointerDown={(e) => {
                e.currentTarget.setPointerCapture?.(e.pointerId) // keep the press if the finger slides
                press()
              }}
              onPointerUp={release}
              onPointerCancel={release}
              onKeyDown={(e) => (e.key === ' ' || e.key === 'Enter') && !e.repeat && (e.preventDefault(), press())}
              onKeyUp={(e) => (e.key === ' ' || e.key === 'Enter') && release()}
              onContextMenu={(e) => e.preventDefault()} // long-press menu on phones
            >
              {sending ? 'Sending…' : voice.recording ? formatDuration(voice.elapsedMs) : 'Hold to talk'}
            </button>
            <p className="muted">
              {voice.recording ? 'On air – let go to send' : 'New clips play by themselves while the app is open.'}
            </p>
          </div>
        )}

        {clips?.length === 0 && <p className="search-hint">No radio messages yet.</p>}
        <ul className="schedule-list">
          {clips?.map((c) => (
            <li key={c.id} className="schedule-item radio-clip">
              <div className="schedule-time">
                <span>{timeOf(c.created_at)}</span>
              </div>
              <div className="schedule-main">
                <strong>{nameOf(c.sender_id)}</strong>
                {c.media_url && <VoicePlayer src={c.media_url} durationMs={c.media_duration_ms} onError={load} />}
              </div>
            </li>
          ))}
        </ul>
      </div>
    </div>
  )
}
