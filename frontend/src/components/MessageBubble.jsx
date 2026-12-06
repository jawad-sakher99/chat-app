import { useEffect, useRef, useState } from 'react'
import { messagePreview } from '../chats'
import { timeOf } from '../time'
import { colorFor } from './Avatar'
import VoicePlayer from './VoicePlayer'
import PollView from './PollView'
import { extOf, formatSize } from '../upload'

const FILE_ICONS = { pdf: '📕', doc: '📝', docx: '📝', xls: '📊', xlsx: '📊', csv: '📊', ppt: '📽️', pptx: '📽️', zip: '🗜️' }

// Inline player. If this browser can't play the file (e.g. iPhone HEVC .mov on Android
// Chrome), it shows the poster and a Download link instead.
function VideoAttachment({ m, onMediaError }) {
  const [failed, setFailed] = useState(false)
  const [src, setSrc] = useState(m.media_url)
  if (src !== m.media_url) {
    // Fresh links after an expired one: try playing again.
    setSrc(m.media_url)
    setFailed(false)
  }
  const ratio = m.media_width && m.media_height ? `${m.media_width} / ${m.media_height}` : '16 / 9'
  return (
    <div className="bubble-video">
      {failed ? (
        <div className="video-fallback" style={{ aspectRatio: ratio }}>
          {m.thumb_url && <img src={m.thumb_url} alt="" />}
          <span>Can't play this video here</span>
        </div>
      ) : (
        <video
          src={m.media_url}
          poster={m.thumb_url ?? undefined}
          controls
          playsInline
          preload={m.thumb_url ? 'none' : 'metadata'}
          style={{ aspectRatio: ratio }}
          onError={() => {
            setFailed(true)
            onMediaError(m.id) // maybe only the link expired: the parent fetches fresh ones
          }}
        />
      )}
      <a className="media-download" href={m.download_url} target="_blank" rel="noopener noreferrer">
        ⬇ Download{m.media_size ? ` · ${formatSize(m.media_size)}` : ''}
      </a>
    </div>
  )
}

function FileAttachment({ m }) {
  return (
    <a className="file-card" href={m.media_url} target="_blank" rel="noopener noreferrer" title={`Download ${m.media_name}`}>
      <span className="file-icon" aria-hidden="true">{FILE_ICONS[extOf(m.media_name ?? '')] ?? '📄'}</span>
      <span className="file-meta">
        <strong>{m.media_name}</strong>
        <span>
          {extOf(m.media_name ?? '').toUpperCase()} · {formatSize(m.media_size)}
        </span>
      </span>
      <span className="file-dl" aria-hidden="true">⬇</span>
    </a>
  )
}

export const REACTIONS = ['❤️', '😂', '👍', '😮', '😢', '🙏'] // must match the backend
// Same rule as the backend's MENTION_RE (chats.py).
const MENTION = /(?<![\w@])@([A-Za-z0-9_]{3,30})(?!\w)/g

// Message text with @mentions of chat members highlighted (mine stronger).
function TextWithMentions({ text, usernames, myUsername }) {
  if (!usernames?.size || !text.includes('@')) return text
  const parts = []
  let last = 0
  for (const m of text.matchAll(MENTION)) {
    const name = m[1].toLowerCase()
    if (!usernames.has(name)) continue
    parts.push(text.slice(last, m.index))
    parts.push(
      <span key={m.index} className={`mention ${name === myUsername ? 'mention-me' : ''}`}>
        {m[0]}
      </span>,
    )
    last = m.index + m[0].length
  }
  parts.push(text.slice(last))
  return parts
}

// One chat bubble with its ⌄ action menu.
//   actions: [{ id, label }] shown in the menu; onAction(id, message) runs one
//   nameOf(userId): display name for quotes ("You" for me)
export default function MessageBubble({
  message: m,
  mine,
  senderName, // shown above the bubble in groups (null = hide)
  read,
  highlighted,
  actions,
  onAction,
  onJumpTo,
  nameOf,
  myId,
  onReact, // onReact(message, emoji): toggles my reaction
  onOpenImage, // onOpenImage(url, caption)
  onMediaError, // the presigned link expired or failed: ask the parent to refresh
  usernames, // Set of members' usernames (lowercase), for @mentions
  myUsername,
  onVote, // onVote(message, optionIds): polls
}) {
  const [menuOpen, setMenuOpen] = useState(false)
  const deleted = Boolean(m.deleted_at)
  const reactions = m.reactions ?? []
  const myReaction = reactions.find((r) => r.user_ids.includes(myId))?.emoji
  const menuRef = useRef(null)

  // Close the menu on outside click or Escape.
  useEffect(() => {
    if (!menuOpen) return
    const onDown = (e) => !menuRef.current?.contains(e.target) && setMenuOpen(false)
    const onKey = (e) => e.key === 'Escape' && setMenuOpen(false)
    document.addEventListener('mousedown', onDown)
    document.addEventListener('keydown', onKey)
    return () => {
      document.removeEventListener('mousedown', onDown)
      document.removeEventListener('keydown', onKey)
    }
  }, [menuOpen])

  return (
    <div className={`bubble-row ${mine ? 'mine' : 'theirs'}`} id={`msg-${m.id}`}>
      <div className={`bubble ${highlighted ? 'highlight' : ''} ${deleted ? 'deleted' : ''}`}>
        {actions.length > 0 && (
          <div className="bubble-menu" ref={menuRef}>
            <button
              type="button"
              className="bubble-menu-btn"
              aria-label="Message options"
              aria-haspopup="menu"
              aria-expanded={menuOpen}
              onClick={() => setMenuOpen((o) => !o)}
            >
              ⌄
            </button>
            {menuOpen && (
              <div className={`menu ${mine ? 'menu-left' : 'menu-right'}`} role="menu">
                <div className="react-bar" role="group" aria-label="React">
                  {REACTIONS.map((emoji) => (
                    <button
                      key={emoji}
                      type="button"
                      className={emoji === myReaction ? 'picked' : ''}
                      aria-label={`React ${emoji}`}
                      aria-pressed={emoji === myReaction}
                      onClick={() => {
                        setMenuOpen(false)
                        onReact(m, emoji)
                      }}
                    >
                      {emoji}
                    </button>
                  ))}
                </div>
                {actions.map((a) => (
                  <button
                    key={a.id}
                    type="button"
                    role="menuitem"
                    className={a.danger ? 'danger' : ''}
                    onClick={() => {
                      setMenuOpen(false)
                      onAction(a.id, m)
                    }}
                  >
                    {a.label}
                  </button>
                ))}
              </div>
            )}
          </div>
        )}

        {senderName && (
          <span className="bubble-sender" style={{ color: colorFor(m.sender_id) }}>
            {senderName}
          </span>
        )}
        {m.pinned_at && !deleted && <span className="bubble-forwarded">📌 Pinned</span>}
        {m.forwarded && !deleted && <span className="bubble-forwarded">↪ Forwarded</span>}
        {m.reply_to && !deleted && (
          <button
            type="button"
            className="bubble-quote"
            style={{ borderColor: colorFor(m.reply_to.sender_id) }}
            onClick={() => onJumpTo(m.reply_to.id)}
            title="Go to message"
          >
            <span className="quote-name" style={{ color: colorFor(m.reply_to.sender_id) }}>
              {nameOf(m.reply_to.sender_id)}
            </span>
            <span className={`quote-text ${m.reply_to.deleted ? 'deleted-text' : ''}`}>
              {m.reply_to.deleted ? '🚫 This message was deleted' : messagePreview(m.reply_to)}
            </span>
          </button>
        )}
        {m.kind === 'image' && m.media_url && !deleted && (
          <button
            type="button"
            className="bubble-image-btn"
            onClick={() => onOpenImage(m.media_url, m.text)}
            aria-label="Open photo"
          >
            <img
              className="bubble-image"
              src={m.media_url}
              alt={m.text || 'Photo'}
              width={m.media_width}
              height={m.media_height}
              style={{ aspectRatio: `${m.media_width} / ${m.media_height}` }}
              loading="lazy"
              onError={() => onMediaError(m.id)}
            />
          </button>
        )}
        {m.kind === 'voice' && m.media_url && !deleted && (
          <VoicePlayer
            src={m.media_url}
            durationMs={m.media_duration_ms}
            onError={() => onMediaError(m.id)}
          />
        )}
        {m.kind === 'video' && m.media_url && !deleted && <VideoAttachment m={m} onMediaError={onMediaError} />}
        {m.kind === 'file' && m.media_url && !deleted && <FileAttachment m={m} />}
        {m.kind === 'poll' && !deleted && <PollView message={m} nameOf={nameOf} onVote={onVote} />}
        {deleted ? (
          <span className="bubble-text deleted-text">
            🚫 {mine ? 'You deleted this message' : 'This message was deleted'}
          </span>
        ) : (
          m.text && m.kind !== 'poll' && (
            <span className="bubble-text">
              <TextWithMentions text={m.text} usernames={usernames} myUsername={myUsername} />
            </span>
          )
        )}
        <span className="bubble-time">
          {m.edited_at && !deleted && <span className="edited-label">edited</span>}
          {timeOf(m.created_at)}
          {mine && !deleted && (
            <span
              className={`ticks ${read ? 'read' : ''}`}
              title={read ? 'Read' : 'Sent'}
              aria-label={read ? 'Read' : 'Sent'}
            >
              {read ? '✓✓' : '✓'}
            </span>
          )}
        </span>
        {reactions.length > 0 && !deleted && (
          <div className="reactions">
            {reactions.map((r) => (
              <button
                key={r.emoji}
                type="button"
                className={`reaction-chip ${r.user_ids.includes(myId) ? 'mine' : ''}`}
                title={r.user_ids.map(nameOf).join(', ')}
                aria-label={`${r.emoji} from ${r.user_ids.map(nameOf).join(', ')}`}
                onClick={() => onReact(m, r.emoji)}
              >
                {r.emoji}
                {r.user_ids.length > 1 && <span>{r.user_ids.length}</span>}
              </button>
            ))}
          </div>
        )}
      </div>
    </div>
  )
}
