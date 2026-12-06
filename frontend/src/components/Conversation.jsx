import { Fragment, useCallback, useEffect, useLayoutEffect, useRef, useState } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import { api } from '../api'
import { useAuth } from '../auth'
import {
  canPin,
  canPoll,
  canPost,
  chatAvatarUser,
  chatTitle,
  isManaged,
  messagePreview,
  typingLabel,
  useChats,
} from '../chats'
import { useRealtime, useRealtimeEvents } from '../realtime'
import { dayKey, dayLabel } from '../time'
import Avatar, { colorFor, displayName } from './Avatar'
import ForwardDialog from './ForwardDialog'
import PollDialog from './PollDialog'
import ImageViewer from './ImageViewer'
import { formatDuration, useVoiceRecorder } from '../useVoiceRecorder'
import MessageBubble from './MessageBubble'
import MessageSearch from './MessageSearch'
import { KINDS, checkFile, formatSize, sendUpload } from '../upload'

const PAGE_SIZE = 50 // must match the backend default
const AROUND = 25 // opening a search result: this many messages before and after it
const EDIT_WINDOW_MS = 15 * 60 * 1000 // must match the backend (15 minutes)
const MAX_IMAGE_MB = 10 // must match the backend
const TYPING_SEND_EVERY_MS = 2500 // throttle: at most one typing event per 2.5 s

// Combine two message lists, dropping duplicates, ordered by id (= send order).
// A later copy of the same id wins (e.g. an edited version).
function mergeById(a, b) {
  const byId = new Map([...a, ...b].map((m) => [m.id, m]))
  return [...byId.values()].sort((x, y) => x.id - y.id)
}

export default function Conversation({ chatId }) {
  const { user } = useAuth()
  const { reload: reloadChats, typing } = useChats()
  const { send: sendEvent } = useRealtime()
  const lastTypingSent = useRef(0)
  const navigate = useNavigate()
  // ?m=<message id>: open the chat at that message (a search result) instead of the newest.
  const [params, setParams] = useSearchParams()
  const jumpId = Number(params.get('m')) || null

  const [chat, setChat] = useState(null)
  const [pins, setPins] = useState([]) // pinned messages (max 3), oldest pin first
  const [mention, setMention] = useState(null) // { query, start, index } while typing "@na…"
  const [readState, setReadState] = useState([]) // [{user_id, last_read_message_id}]
  const lastMarked = useRef(0) // highest id we've already reported as read
  const [messages, setMessages] = useState([])
  const messagesRef = useRef(messages)
  messagesRef.current = messages
  const [hasOlder, setHasOlder] = useState(false)
  const [loadingOlder, setLoadingOlder] = useState(false)
  // true = showing an older window (from a search result) with newer messages not loaded.
  // Live messages are then not merged in (that would leave a gap); "Load newer" fills it.
  const [hasNewer, setHasNewer] = useState(false)
  const hasNewerRef = useRef(false)
  hasNewerRef.current = hasNewer
  const [loadingNewer, setLoadingNewer] = useState(false)
  const [searchOpen, setSearchOpen] = useState(false)
  const [searchQuery, setSearchQuery] = useState('')
  const pendingJump = useRef(null) // message id to scroll to once it's rendered
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [text, setText] = useState('')
  const [sending, setSending] = useState(false)
  const [replyTo, setReplyTo] = useState(null) // message being replied to
  const [editing, setEditing] = useState(null) // my message being edited
  const [forwarding, setForwarding] = useState(null) // message being forwarded
  const [highlightId, setHighlightId] = useState(null)
  const [photo, setPhoto] = useState(null) // { file, url } picked but not sent yet
  const [viewing, setViewing] = useState(null) // { src, alt } open in the image viewer
  // Video / file picked but not sent yet: { kind, file }. upload: { progress, error } while sending.
  const [attach, setAttach] = useState(null)
  const [upload, setUpload] = useState(null)
  const [attachMenu, setAttachMenu] = useState(false)
  const [pollOpen, setPollOpen] = useState(false)
  const pickKind = useRef('photo') // which attach option opened the file picker
  const uploadAbort = useRef(null)
  const refreshedFor = useRef(new Set()) // message ids whose expired links we've refreshed
  const fileInput = useRef(null)
  const voice = useVoiceRecorder()

  const scroller = useRef(null)
  const input = useRef(null)
  const stickToBottom = useRef(true) // keep the view pinned to the newest message?
  const restoreFromBottom = useRef(null) // keep position when older messages are added on top

  // Load the chat and its newest page of messages, or the messages around ?m=<id>.
  useEffect(() => {
    let cancelled = false
    const pages = jumpId
      ? [
          api(`/chats/${chatId}/messages?before_id=${jumpId + 1}&limit=${AROUND}`), // ends with it
          api(`/chats/${chatId}/messages?after_id=${jumpId}&limit=${AROUND}`),
        ]
      : [api(`/chats/${chatId}/messages`)]
    Promise.all([api(`/chats/${chatId}`), ...pages])
      .then(([c, msgs, newer]) => {
        if (cancelled) return
        setChat(c)
        setPins(c.pinned)
        setReadState(c.read_state)
        if (jumpId) {
          setMessages([...msgs, ...newer])
          setHasOlder(msgs.length === AROUND)
          setHasNewer(newer.length === AROUND)
          stickToBottom.current = false
          pendingJump.current = jumpId
        } else {
          setMessages(msgs)
          setHasOlder(msgs.length === PAGE_SIZE)
          setHasNewer(false)
          stickToBottom.current = true
        }
      })
      .catch((err) => !cancelled && setError(err.message))
    return () => {
      cancelled = true
    }
  }, [chatId, jumpId])

  // Re-fetch the chat header (name, members) and the newest messages.
  const refreshChat = useCallback(async () => {
    try {
      const [c, latest] = await Promise.all([
        api(`/chats/${chatId}`),
        api(`/chats/${chatId}/messages`),
      ])
      setChat(c)
      setPins(c.pinned)
      setReadState(c.read_state)
      if (!hasNewerRef.current) setMessages((prev) => mergeById(prev, latest))
    } catch {
      /* ignore; the next event or reconnect retries */
    }
  }, [chatId])

  // Live updates for this chat.
  useRealtimeEvents((event) => {
    if (event.type === 'message.new' && event.message.chat_id === chatId) {
      if (hasNewerRef.current) return // older window on screen; "Load newer" brings it
      // Duplicates are dropped by id (my own sends arrive both as the HTTP reply and here).
      setMessages((prev) => mergeById(prev, [event.message]))
      if (event.message.kind === 'system') refreshChat() // members or name changed
    } else if (event.type === 'message.updated' && event.message.chat_id === chatId) {
      let updated = event.message
      if (updated.poll && updated.poll.my_votes == null) {
        // Live poll results are the same for everyone: keep my own choices from before.
        const old = messagesRef.current.find((m) => m.id === updated.id)
        updated = { ...updated, poll: { ...updated.poll, my_votes: old?.poll?.my_votes ?? [] } }
      }
      setPins((prev) => {
        const rest = prev.filter((p) => p.id !== updated.id)
        return updated.pinned_at
          ? [...rest, updated].sort((a, b) => a.pinned_at.localeCompare(b.pinned_at))
          : rest
      })
      setMessages((prev) =>
        mergeById(prev, [updated]).map((m) =>
          // Keep quotes of this message in sync (edited text / deleted).
          m.reply_to?.id === updated.id
            ? {
                ...m,
                reply_to: {
                  ...m.reply_to,
                  text: updated.deleted_at ? '' : updated.text.slice(0, 200),
                  deleted: Boolean(updated.deleted_at),
                },
              }
            : m,
        ),
      )
    } else if (event.type === 'read' && event.chat_id === chatId) {
      setReadState((prev) => {
        const others = prev.filter((r) => r.user_id !== event.user_id)
        return [...others, { user_id: event.user_id, last_read_message_id: event.message_id }]
      })
    } else if (event.type === 'chat.removed' && event.chat_id === chatId) {
      navigate('/', { replace: true })
    } else if (event.type === 'resync') {
      refreshChat()
    }
  })

  // After messages change: keep the scroll position sensible.
  useLayoutEffect(() => {
    const el = scroller.current
    if (!el) return
    const target = pendingJump.current && document.getElementById(`msg-${pendingJump.current}`)
    if (target) {
      pendingJump.current = null
      target.scrollIntoView({ block: 'center' })
      flash(Number(target.id.slice(4)))
    } else if (restoreFromBottom.current !== null) {
      el.scrollTop = el.scrollHeight - restoreFromBottom.current
      restoreFromBottom.current = null
    } else if (stickToBottom.current) {
      el.scrollTop = el.scrollHeight
    }
  }, [messages])

  // Mark messages from others as read while this chat is on screen and the tab is visible.
  const markRead = useCallback(() => {
    if (document.visibilityState !== 'visible') return
    const newest = messages.reduce(
      (max, m) => (m.sender_id !== user.id && m.id > max ? m.id : max),
      0,
    )
    if (newest > lastMarked.current) {
      lastMarked.current = newest
      api(`/chats/${chatId}/read`, { method: 'POST', body: { message_id: newest } }).catch(() => {
        lastMarked.current = 0 // retry on the next change
      })
    }
  }, [messages, chatId, user.id])

  useEffect(() => {
    markRead()
    document.addEventListener('visibilitychange', markRead)
    return () => document.removeEventListener('visibilitychange', markRead)
  }, [markRead])

  // Free the preview's memory when it's replaced or removed.
  useEffect(() => () => photo && URL.revokeObjectURL(photo.url), [photo])

  // Short-lived info messages ("Forwarded to 2 chats").
  useEffect(() => {
    if (!notice) return
    const t = setTimeout(() => setNotice(''), 2500)
    return () => clearTimeout(t)
  }, [notice])

  function onScroll() {
    const el = scroller.current
    stickToBottom.current = el.scrollHeight - el.scrollTop - el.clientHeight < 80
  }

  async function loadOlder() {
    if (!messages.length) return
    const el = scroller.current
    setLoadingOlder(true)
    try {
      const older = await api(`/chats/${chatId}/messages?before_id=${messages[0].id}`)
      restoreFromBottom.current = el.scrollHeight - el.scrollTop
      setMessages((prev) => mergeById(older, prev))
      setHasOlder(older.length === PAGE_SIZE)
    } catch (err) {
      setError(err.message)
    } finally {
      setLoadingOlder(false)
    }
  }

  async function loadNewer() {
    if (!messages.length) return
    setLoadingNewer(true)
    try {
      const newer = await api(
        `/chats/${chatId}/messages?after_id=${messages[messages.length - 1].id}&limit=${PAGE_SIZE}`,
      )
      setMessages((prev) => mergeById(prev, newer))
      setHasNewer(newer.length === PAGE_SIZE)
    } catch (err) {
      setError(err.message)
    } finally {
      setLoadingNewer(false)
    }
  }

  // Back to the newest messages (drops ?m=, which reloads the latest page).
  function goLatest() {
    if (jumpId) setParams({}, { replace: true })
    else stickToBottom.current = true
  }

  // A message I just sent: show it, unless an older window is on screen; then go to latest.
  function showSent(message) {
    stickToBottom.current = true
    if (hasNewerRef.current) goLatest()
    else setMessages((prev) => mergeById(prev, [message]))
  }

  // Tap a result of the in-chat search.
  function openHit(hit) {
    setSearchOpen(false)
    setSearchQuery('')
    if (document.getElementById(`msg-${hit.id}`)) jumpTo(hit.id)
    else setParams({ m: hit.id }, { replace: true })
  }

  async function send() {
    const body = text.trim()
    if ((!body && !photo && !attach) || sending) return
    if (attach) return sendAttachment(body)
    setSending(true)
    try {
      if (photo) {
        const form = new FormData()
        form.append('file', photo.file)
        form.append('caption', body)
        if (replyTo) form.append('reply_to_id', replyTo.id)
        const message = await api(`/chats/${chatId}/messages/image`, { method: 'POST', body: form })
        setPhoto(null)
        setText('')
        setReplyTo(null)
        showSent(message)
        setError('')
        return
      }
      if (editing) {
        const updated = await api(`/chats/${chatId}/messages/${editing.id}`, {
          method: 'PATCH',
          body: { text: body },
        })
        setMessages((prev) => mergeById(prev, [updated]))
        setEditing(null)
        setText('')
        setError('')
        return
      }
      const message = await api(`/chats/${chatId}/messages`, {
        method: 'POST',
        body: { text: body, reply_to_id: replyTo?.id ?? null },
      })
      setText('')
      setReplyTo(null)
      showSent(message)
      setError('')
      reloadChats() // move this chat to the top of the list with the new preview
    } catch (err) {
      setError(err.message)
    } finally {
      setSending(false)
      input.current?.focus()
    }
  }

  function onTextChange(e) {
    setText(e.target.value)
    // "@na" right before the cursor opens the member picker.
    const before = e.target.value.slice(0, e.target.selectionStart)
    const at = before.match(/(?:^|\s)@([A-Za-z0-9_]{0,30})$/)
    setMention(at ? { query: at[1].toLowerCase(), start: before.length - at[1].length - 1, index: 0 } : null)
    const now = Date.now()
    if (e.target.value.trim() && now - lastTypingSent.current > TYPING_SEND_EVERY_MS) {
      lastTypingSent.current = now
      sendEvent({ type: 'typing', chat_id: chatId })
    }
  }

  // Members matching what's typed after "@" (max 6, not me).
  function mentionOptions() {
    if (!mention || !chat) return []
    const q = mention.query
    return chat.members
      .filter((m) => m.id !== user.id)
      .filter((m) => !q || m.username.toLowerCase().startsWith(q) || displayName(m).toLowerCase().includes(q))
      .slice(0, 6)
  }

  function pickMention(member) {
    const end = mention.start + 1 + mention.query.length
    const next = `${text.slice(0, mention.start)}@${member.username} ${text.slice(end)}`
    setText(next)
    setMention(null)
    requestAnimationFrame(() => {
      const pos = mention.start + member.username.length + 2
      input.current?.focus()
      input.current?.setSelectionRange(pos, pos)
    })
  }

  function onKeyDown(e) {
    const options = mentionOptions()
    if (options.length) {
      if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
        e.preventDefault()
        const d = e.key === 'ArrowDown' ? 1 : -1
        setMention({ ...mention, index: (mention.index + d + options.length) % options.length })
        return
      }
      if (e.key === 'Enter' || e.key === 'Tab') {
        e.preventDefault()
        pickMention(options[mention.index] ?? options[0])
        return
      }
      if (e.key === 'Escape') {
        setMention(null)
        return
      }
    }
    // Enter sends, Shift+Enter makes a new line (isComposing: don't send mid-IME input).
    if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) {
      e.preventDefault()
      send()
    } else if (e.key === 'Escape' && (replyTo || editing)) {
      cancelCompose()
    }
  }

  // Scroll to a quoted message and flash it.
  function jumpTo(id) {
    const el = document.getElementById(`msg-${id}`)
    if (!el) {
      setNotice('That message is further back — tap “Load older messages”.')
      return
    }
    el.scrollIntoView({ behavior: 'smooth', block: 'center' })
    flash(id)
  }

  function flash(id) {
    setHighlightId(id)
    setTimeout(() => setHighlightId((h) => (h === id ? null : h)), 1500)
  }

  async function vote(m, optionIds) {
    try {
      const updated = await api(`/chats/${chatId}/polls/${m.id}/vote`, { method: 'PUT', body: { option_ids: optionIds } })
      setMessages((prev) => mergeById(prev, [updated]))
    } catch (err) {
      setError(err.message)
    }
  }

  // Tap an emoji: set it, or remove it if it's already my reaction.
  async function react(m, emoji) {
    const mine = (m.reactions ?? []).find((r) => r.user_ids.includes(user.id))?.emoji
    try {
      const updated = await api(`/chats/${chatId}/messages/${m.id}/reaction`, {
        method: mine === emoji ? 'DELETE' : 'PUT',
        body: mine === emoji ? undefined : { emoji },
      })
      setMessages((prev) => mergeById(prev, [updated]))
    } catch (err) {
      setError(err.message)
    }
  }

  function pickPhoto(file) {
    if (!file) return
    if (!file.type.startsWith('image/')) {
      setError('Only images can be attached')
      return
    }
    if (file.size > MAX_IMAGE_MB * 1024 * 1024) {
      setError(`Image must be ${MAX_IMAGE_MB} MB or smaller`)
      return
    }
    setEditing(null)
    setError('')
    setPhoto({ file, url: URL.createObjectURL(file) })
    input.current?.focus()
  }

  function openPicker(kind) {
    setAttachMenu(false)
    pickKind.current = kind
    fileInput.current.accept = kind === 'photo' ? 'image/jpeg,image/png,image/webp,image/gif' : KINDS[kind].accept
    fileInput.current.click()
  }

  function pickFile(file) {
    if (!file) return
    if (pickKind.current === 'photo') return pickPhoto(file)
    const problem = checkFile(pickKind.current, file)
    if (problem) {
      setError(problem)
      return
    }
    setEditing(null)
    setPhoto(null)
    setError('')
    setUpload(null)
    setAttach({ kind: pickKind.current, file })
    input.current?.focus()
  }

  // Upload the picked video/file straight to storage, then post it. Caption = the text box.
  async function sendAttachment(caption) {
    const controller = new AbortController()
    uploadAbort.current = controller
    setSending(true)
    setUpload({ progress: 0, error: '' })
    try {
      const message = await sendUpload(chatId, attach.kind, attach.file, {
        caption,
        replyToId: replyTo?.id,
        signal: controller.signal,
        onProgress: (progress) => setUpload({ progress, error: '' }),
      })
      setAttach(null)
      setUpload(null)
      setText('')
      setReplyTo(null)
      showSent(message)
      setError('')
      reloadChats()
    } catch (err) {
      // Cancelled: keep the file so it can be sent again; failed: show Retry.
      setUpload(err.name === 'AbortError' ? null : { progress: 0, error: err.message })
    } finally {
      uploadAbort.current = null
      setSending(false)
    }
  }

  function removeAttach() {
    uploadAbort.current?.abort()
    setAttach(null)
    setUpload(null)
  }

  // Paste a screenshot straight into the message box.
  function onPaste(e) {
    const file = [...(e.clipboardData?.files ?? [])].find((f) => f.type.startsWith('image/'))
    if (file) {
      e.preventDefault()
      pickPhoto(file)
    }
  }

  // A presigned link expired (they last 1 h): re-fetch once to get fresh links.
  function onMediaError(messageId) {
    if (refreshedFor.current.has(messageId)) return
    refreshedFor.current.add(messageId)
    refreshChat()
  }

  async function startRecording() {
    setError('')
    try {
      await voice.start()
    } catch (err) {
      setError(err.message)
    }
  }

  async function sendVoice() {
    const result = await voice.stop()
    if (!result || result.durationMs < 500) return // ignore accidental taps
    const ext = result.mimeType.includes('mp4') ? 'm4a' : result.mimeType.includes('ogg') ? 'ogg' : 'webm'
    const form = new FormData()
    form.append('file', result.blob, `voice.${ext}`)
    form.append('duration_ms', Math.max(1, Math.round(result.durationMs)))
    if (replyTo) form.append('reply_to_id', replyTo.id)
    setSending(true)
    try {
      const message = await api(`/chats/${chatId}/messages/voice`, { method: 'POST', body: form })
      setReplyTo(null)
      stickToBottom.current = true
      setMessages((prev) => mergeById(prev, [message]))
      setError('')
    } catch (err) {
      setError(err.message)
    } finally {
      setSending(false)
    }
  }

  function cancelCompose() {
    if (editing) setText('')
    setEditing(null)
    setReplyTo(null)
  }

  async function onAction(action, m) {
    if (action === 'reply') {
      setEditing(null)
      setReplyTo(m)
      input.current?.focus()
    } else if (action === 'forward') {
      setForwarding(m)
    } else if (action === 'pin' || action === 'unpin') {
      try {
        const updated = await api(`/chats/${chatId}/messages/${m.id}/pin`, { method: action === 'pin' ? 'PUT' : 'DELETE' })
        setMessages((prev) => mergeById(prev, [updated]))
      } catch (err) {
        setError(err.message)
      }
    } else if (action === 'edit') {
      setReplyTo(null)
      setEditing(m)
      setText(m.text)
      input.current?.focus()
    } else if (action === 'delete') {
      if (!window.confirm('Delete this message for everyone?')) return
      try {
        const updated = await api(`/chats/${chatId}/messages/${m.id}`, { method: 'DELETE' })
        setMessages((prev) => mergeById(prev, [updated]))
        if (editing?.id === m.id) cancelCompose()
      } catch (err) {
        setError(err.message)
      }
    }
  }

  if (!chat) {
    return (
      <div className="conversation">
        <p className={error ? 'auth-error list-error' : 'search-hint'}>{error || 'Loading…'}</p>
      </div>
    )
  }

  const other = chat.other_user
  const membersById = Object.fromEntries(chat.members.map((m) => [m.id, m]))
  const usernames = new Set(chat.members.map((m) => m.username.toLowerCase()))
  const nameOf = (id) =>
    id === user.id ? 'You' : membersById[id] ? displayName(membersById[id]) : 'Former member'
  const typingNow = typingLabel(chat, typing, user.id)
  // My message is "read" when every other member's read position has reached it.
  const othersRead = readState.filter((r) => r.user_id !== user.id)
  const isRead = (m) =>
    othersRead.length > 0 && othersRead.every((r) => (r.last_read_message_id ?? 0) >= m.id)
  const subtitle = isManaged(chat)
    ? `${chat.members.length} members` // Announcements has everyone: don't list 100 names
    : chat.is_group
    ? chat.members.map((m) => (m.id === user.id ? 'You' : displayName(m))).join(', ')
    : other && `@${other.username}`
  // Which menu items a message gets (deleted messages get none).
  const actionsFor = (m) => {
    if (m.deleted_at) return []
    const actions = [{ id: 'reply', label: 'Reply' }]
    if (m.kind !== 'poll') actions.push({ id: 'forward', label: 'Forward' })
    if (canPin(chat, user)) {
      actions.push(m.pinned_at ? { id: 'unpin', label: 'Unpin' } : { id: 'pin', label: 'Pin' })
    }
    if (m.sender_id === user.id) {
      const age = Date.now() - new Date(m.created_at).getTime()
      if (m.kind === 'text' && age < EDIT_WINDOW_MS) actions.push({ id: 'edit', label: 'Edit' })
      actions.push({ id: 'delete', label: 'Delete', danger: true })
    } else if (user.role === 'admin' && m.kind !== 'system') {
      actions.push({ id: 'delete', label: 'Delete (admin)', danger: true }) // moderation
    }
    return actions
  }

  return (
    <div className="conversation">
      <header className="topbar conversation-header">
        <Link to="/" className="icon-btn back-btn mobile-only" aria-label="Back to chats">
          ←
        </Link>
        {chat.is_group ? (
          // Groups: tap the header to open group info.
          <Link to={`/chats/${chatId}/info`} className="conversation-head-link" title="Group info">
            <Avatar user={chatAvatarUser(chat)} size={40} />
            <div className="conversation-title">
              <strong>{chatTitle(chat)}</strong>
              {typingNow ? <span className="typing-text">{typingNow}</span> : <span>{subtitle}</span>}
            </div>
          </Link>
        ) : (
          <div className="conversation-head-link">
            <Avatar user={chatAvatarUser(chat)} size={40} />
            <div className="conversation-title">
              <strong>{chatTitle(chat)}</strong>
              {typingNow ? (
                <span className="typing-text">{typingNow}</span>
              ) : (
                subtitle && <span>{subtitle}</span>
              )}
            </div>
          </div>
        )}
        {chat.kind === 'team' && chat.team_id && (
          <Link to={`/teams/${chat.team_id}`} className="icon-btn" title="Team page" aria-label="Team page">
            🏎️
          </Link>
        )}
        <button
          type="button"
          className="icon-btn conversation-search-btn"
          onClick={() => setSearchOpen((o) => !o)}
          aria-label="Search in this chat"
          aria-expanded={searchOpen}
          title="Search in this chat"
        >
          🔍
        </button>
      </header>
      {searchOpen && (
        <div className="search-box conversation-search">
          <input
            type="search"
            value={searchQuery}
            onChange={(e) => setSearchQuery(e.target.value)}
            onKeyDown={(e) => e.key === 'Escape' && setSearchOpen(false)}
            placeholder={`Search in ${chatTitle(chat)}`}
            aria-label="Search messages in this chat"
            autoFocus
            autoComplete="off"
          />
        </div>
      )}

      {pins.length > 0 && (
        <div className="pin-bar" aria-label="Pinned messages">
          {pins.map((p) => (
            <button key={p.id} type="button" className="pin-row" onClick={() => openHit(p)} title="Go to pinned message">
              <span aria-hidden="true">📌</span>
              <span className="pin-text">
                <strong>{nameOf(p.sender_id)}:</strong> {messagePreview(p)}
              </span>
            </button>
          ))}
        </div>
      )}
      <div className="messages-wrap">
      {searchOpen && searchQuery.trim() && (
        <div className="conversation-search-results">
          <MessageSearch query={searchQuery} chatId={chatId} onPick={openHit} />
        </div>
      )}
      <div className="messages" ref={scroller} onScroll={onScroll}>
        {hasOlder && (
          <button type="button" className="load-older" onClick={loadOlder} disabled={loadingOlder}>
            {loadingOlder ? 'Loading…' : 'Load older messages'}
          </button>
        )}
        {messages.length === 0 && (
          <p className="day-chip">
            <span>Say hi to {chatTitle(chat)} 👋</span>
          </p>
        )}
        {messages.map((m, i) => {
          const newDay = i === 0 || dayKey(m.created_at) !== dayKey(messages[i - 1].created_at)
          const mine = m.sender_id === user.id
          // In groups, name the sender above the first bubble of each run of their messages.
          const prev = messages[i - 1]
          const showSender =
            chat.is_group && !mine && (newDay || prev.sender_id !== m.sender_id || prev.kind === 'system')
          return (
            <Fragment key={m.id}>
              {newDay && (
                <p className="day-chip">
                  <span>{dayLabel(m.created_at)}</span>
                </p>
              )}
              {m.kind === 'system' ? (
                <p className="day-chip system-chip">
                  <span>{m.text}</span>
                </p>
              ) : (
                <MessageBubble
                  message={m}
                  mine={mine}
                  senderName={showSender ? nameOf(m.sender_id) : null}
                  read={mine && isRead(m)}
                  highlighted={highlightId === m.id}
                  actions={actionsFor(m)}
                  onAction={onAction}
                  onJumpTo={jumpTo}
                  nameOf={nameOf}
                  myId={user.id}
                  onReact={react}
                  onOpenImage={(src, alt) => setViewing({ src, alt })}
                  onMediaError={onMediaError}
                  usernames={usernames}
                  myUsername={user.username}
                  onVote={vote}
                />
              )}
            </Fragment>
          )
        })}
        {hasNewer && (
          <button type="button" className="load-older" onClick={loadNewer} disabled={loadingNewer}>
            {loadingNewer ? 'Loading…' : 'Load newer messages'}
          </button>
        )}
      </div>
      {hasNewer && (
        <button type="button" className="jump-latest" onClick={goLatest} aria-label="Jump to the latest messages">
          ↓
        </button>
      )}
      </div>

      {notice && <p className="notice" role="status">{notice}</p>}
      {error && <p className="auth-error composer-error">{error}</p>}
      {editing && (
        <div className="reply-bar editing-bar">
          <div className="reply-bar-text">
            <span className="quote-name">Editing message</span>
            <span className="quote-text">{editing.text}</span>
          </div>
          <button type="button" className="icon-btn" onClick={cancelCompose} aria-label="Cancel edit">
            ✕
          </button>
        </div>
      )}
      {replyTo && (
        <div className="reply-bar" style={{ borderColor: colorFor(replyTo.sender_id) }}>
          <div className="reply-bar-text">
            <span className="quote-name" style={{ color: colorFor(replyTo.sender_id) }}>
              Replying to {nameOf(replyTo.sender_id)}
            </span>
            <span className="quote-text">{messagePreview(replyTo)}</span>
          </div>
          <button
            type="button"
            className="icon-btn"
            onClick={() => setReplyTo(null)}
            aria-label="Cancel reply"
          >
            ✕
          </button>
        </div>
      )}
      {photo && (
        <div className="photo-preview">
          <img src={photo.url} alt="Photo to send" />
          <span>Add a caption below, then send</span>
          <button type="button" className="icon-btn" onClick={() => setPhoto(null)} aria-label="Remove photo">
            ✕
          </button>
        </div>
      )}
      {attach && (
        <div className="photo-preview attach-preview">
          <span className="attach-icon" aria-hidden="true">{attach.kind === 'video' ? '🎥' : '📎'}</span>
          <div className="attach-info">
            <strong>{attach.file.name}</strong>
            <span>
              {formatSize(attach.file.size)}
              {upload?.error ? '' : upload ? ` · uploading ${Math.round(upload.progress * 100)}%` : ' · add a caption, then send'}
            </span>
            {upload && !upload.error && (
              <progress max="1" value={upload.progress} aria-label="Upload progress" />
            )}
            {upload?.error && <span className="auth-error">{upload.error}</span>}
          </div>
          {upload?.error && (
            <button type="button" className="text-btn" onClick={() => send()}>
              Retry
            </button>
          )}
          {upload && !upload.error ? (
            <button type="button" className="text-btn" onClick={() => uploadAbort.current?.abort()}>
              Cancel
            </button>
          ) : (
            <button type="button" className="icon-btn" onClick={removeAttach} aria-label="Remove attachment">
              ✕
            </button>
          )}
        </div>
      )}
      {mentionOptions().length > 0 && (
        <ul className="mention-list" role="listbox" aria-label="Mention someone">
          {mentionOptions().map((m, i) => (
            <li key={m.id} role="option" aria-selected={i === mention.index}>
              <button
                type="button"
                className={i === mention.index ? 'active' : ''}
                onMouseDown={(e) => e.preventDefault()} // keep the textarea focused
                onClick={() => pickMention(m)}
              >
                <Avatar user={m} size={24} />
                <span>{displayName(m)}</span>
                <span className="muted">@{m.username}</span>
              </button>
            </li>
          ))}
        </ul>
      )}
      {!canPost(chat, user) ? (
        <p className="composer-locked">📣 Only organizers can post announcements.</p>
      ) : voice.recording ? (
        <div className="composer recording">
          <button type="button" className="icon-btn" onClick={voice.cancel} aria-label="Cancel recording">
            ✕
          </button>
          <span className="rec-dot" aria-hidden="true" />
          <span className="rec-time" role="timer">
            {formatDuration(voice.elapsedMs)}
          </span>
          <span className="rec-hint">Recording…</span>
          <button type="button" className="send-btn" onClick={sendVoice} aria-label="Send voice message">
            ➤
          </button>
        </div>
      ) : (
        <form
          className="composer"
          onSubmit={(e) => {
            e.preventDefault()
            send()
          }}
        >
          <div className="attach-wrap">
            <button
              type="button"
              className="icon-btn attach-btn"
              onClick={() => setAttachMenu((o) => !o)}
              disabled={Boolean(editing) || sending}
              aria-label="Attach"
              aria-haspopup="menu"
              aria-expanded={attachMenu}
              title="Attach photo, video or file"
            >
              📎
            </button>
            {attachMenu && (
              <div className="menu attach-menu" role="menu">
                <button type="button" role="menuitem" onClick={() => openPicker('photo')}>📷 Photo</button>
                <button type="button" role="menuitem" onClick={() => openPicker('video')}>🎥 Video</button>
                <button type="button" role="menuitem" onClick={() => openPicker('file')}>📄 File</button>
                {canPoll(chat, user) && (
                  <button type="button" role="menuitem" onClick={() => { setAttachMenu(false); setPollOpen(true) }}>
                    📊 Poll
                  </button>
                )}
              </div>
            )}
          </div>
          <input
            ref={fileInput}
            type="file"
            hidden
            onChange={(e) => {
              pickFile(e.target.files?.[0])
              e.target.value = ''
            }}
          />
          <textarea
            ref={input}
            value={text}
            onChange={onTextChange}
            onKeyDown={onKeyDown}
            onPaste={onPaste}
            placeholder={photo || attach ? 'Add a caption…' : 'Type a message'}
            aria-label="Message"
            rows={Math.min(5, text.split('\n').length)}
            maxLength={4000}
            autoFocus
          />
          {!text.trim() && !photo && !attach && !editing ? (
            // Empty box: the send button becomes a microphone, like WhatsApp.
            <button
              type="button"
              className="send-btn"
              onClick={startRecording}
              disabled={sending}
              aria-label="Record voice message"
              title="Record voice message"
            >
              🎤
            </button>
          ) : (
            <button
              type="submit"
              className="send-btn"
              disabled={(!text.trim() && !photo && !attach) || sending}
              aria-label={editing ? 'Save edit' : 'Send'}
              title={editing ? 'Save edit' : 'Send'}
            >
              {editing ? '✓' : '➤'}
            </button>
          )}
        </form>
      )}

      {viewing && (
        <ImageViewer src={viewing.src} alt={viewing.alt} onClose={() => setViewing(null)} />
      )}
      {pollOpen && (
        <PollDialog
          chatId={chatId}
          onClose={() => setPollOpen(false)}
          onSent={(message) => {
            setPollOpen(false)
            showSent(message)
            reloadChats()
          }}
        />
      )}
      {forwarding && (
        <ForwardDialog
          message={forwarding}
          onClose={() => setForwarding(null)}
          onDone={(n) => {
            setForwarding(null)
            setNotice(`Forwarded to ${n} chat${n === 1 ? '' : 's'}`)
          }}
        />
      )}
    </div>
  )
}
