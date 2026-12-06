// Date/time labels in WhatsApp style. Server times are ISO strings with a timezone,
// so `new Date()` converts them to the viewer's local time.

const startOfDay = (d) => new Date(d.getFullYear(), d.getMonth(), d.getDate())
const daysAgo = (date) => Math.round((startOfDay(new Date()) - startOfDay(date)) / 86_400_000)

// 14:05
export const timeOf = (iso) =>
  new Date(iso).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })

// Same calendar day? (for date separators in a conversation)
export const dayKey = (iso) => startOfDay(new Date(iso)).getTime()

// "Today" / "Yesterday" / "Monday" / "3 March 2026"
export function dayLabel(iso) {
  const d = new Date(iso)
  const ago = daysAgo(d)
  if (ago === 0) return 'Today'
  if (ago === 1) return 'Yesterday'
  if (ago < 7) return d.toLocaleDateString('en', { weekday: 'long' })
  return d.toLocaleDateString('en', { day: 'numeric', month: 'long', year: 'numeric' })
}

// Chat list: "14:05" today, "Yesterday", weekday this week, else a short date.
export function listTime(iso) {
  const d = new Date(iso)
  const ago = daysAgo(d)
  if (ago === 0) return timeOf(iso)
  if (ago === 1) return 'Yesterday'
  if (ago < 7) return d.toLocaleDateString('en', { weekday: 'short' })
  return d.toLocaleDateString([], { day: '2-digit', month: '2-digit', year: '2-digit' })
}

// <input type="datetime-local"> works in local time without a timezone: convert both ways.
const pad = (n) => String(n).padStart(2, '0')
export function toLocalInput(iso) {
  if (!iso) return ''
  const d = new Date(iso)
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`
}
export const fromLocalInput = (v) => (v ? new Date(v).toISOString() : null)
