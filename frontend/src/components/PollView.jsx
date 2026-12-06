import { timeOf } from '../time'

// A poll inside a message bubble (P10.7). Tap an option to vote; tap again to take it back.
// Single choice: tapping another option moves the vote. Results show live.
export default function PollView({ message: m, nameOf, onVote }) {
  const p = m.poll
  if (!p) return null
  const mine = p.my_votes ?? []
  const closed = p.closed || (p.closes_at && new Date(p.closes_at) <= new Date())
  const max = Math.max(1, ...p.options.map((o) => o.votes))

  function toggle(id) {
    if (closed) return
    const chosen = mine.includes(id) ? mine.filter((x) => x !== id) : p.multiple ? [...mine, id] : [id]
    onVote(m, chosen)
  }

  return (
    <div className="poll">
      <strong className="poll-question">📊 {m.text}</strong>
      <span className="poll-sub">
        {p.multiple ? 'Choose one or more' : 'Choose one'}
        {p.anonymous && ' · anonymous'}
      </span>
      <ul className="poll-options">
        {p.options.map((o) => {
          const picked = mine.includes(o.id)
          return (
            <li key={o.id}>
              <button
                type="button"
                className={`poll-option ${picked ? 'picked' : ''}`}
                onClick={() => toggle(o.id)}
                disabled={closed}
                aria-pressed={picked}
              >
                <span className="poll-mark" aria-hidden="true">{picked ? (p.multiple ? '☑' : '◉') : p.multiple ? '☐' : '○'}</span>
                <span className="poll-text">{o.text}</span>
                <span className="poll-count">{o.votes}</span>
                <span className="poll-bar" style={{ width: `${(o.votes / max) * 100}%` }} aria-hidden="true" />
              </button>
              {o.voter_ids.length > 0 && <span className="poll-voters">{o.voter_ids.map(nameOf).join(', ')}</span>}
            </li>
          )
        })}
      </ul>
      <span className="poll-sub">
        {p.total_voters} {p.total_voters === 1 ? 'vote' : 'votes'}
        {closed ? ' · closed' : p.closes_at ? ` · closes ${new Date(p.closes_at).toLocaleDateString('en', { weekday: 'short' })} ${timeOf(p.closes_at)}` : ''}
      </span>
    </div>
  )
}
