import { useCallback, useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { api } from '../api'
import { formatSize } from '../upload'
import { useAuth } from '../auth'
import { displayName } from '../components/Avatar'

// Admin page (/admin, admins only): teams + invite codes, users, broadcast, stats.
// Every action is checked again by the server (/admin/* requires the admin role).
const TABS = ['Teams', 'Users', 'Groups', 'Broadcast', 'Stats']
const ROLES = ['participant', 'organizer', 'admin']
const formatCode = (c) => (c ? `${c.slice(0, 4)}-${c.slice(4)}` : '')

export default function Admin() {
  const { user } = useAuth()
  const [tab, setTab] = useState('Teams')

  if (user.role !== 'admin') {
    return (
      <div className="conversation">
        <p className="search-hint">Only admins can open this page.</p>
      </div>
    )
  }
  return (
    <div className="conversation admin-page">
      <header className="topbar conversation-header">
        <Link to="/" className="icon-btn back-btn mobile-only" aria-label="Back to chats">
          ←
        </Link>
        <strong>Admin</strong>
      </header>
      <nav className="admin-tabs" role="tablist">
        {TABS.map((t) => (
          <button
            key={t}
            type="button"
            role="tab"
            aria-selected={tab === t}
            className={tab === t ? 'active' : ''}
            onClick={() => setTab(t)}
          >
            {t}
          </button>
        ))}
      </nav>
      <div className="admin-body">
        {tab === 'Teams' && <TeamsTab />}
        {tab === 'Users' && <UsersTab me={user} />}
        {tab === 'Groups' && <GroupsTab />}
        {tab === 'Broadcast' && <BroadcastTab />}
        {tab === 'Stats' && <StatsTab />}
      </div>
    </div>
  )
}

// Runs an API call with busy/error state; returns the result or undefined on error.
function useAction() {
  const [busy, setBusy] = useState(null)
  const [error, setError] = useState('')
  const run = useCallback(async (key, fn) => {
    setBusy(key)
    setError('')
    try {
      return await fn()
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(null)
    }
  }, [])
  return { busy, error, run }
}

function CopyButton({ text }) {
  const [copied, setCopied] = useState(false)
  async function copy() {
    try {
      await navigator.clipboard.writeText(text)
      setCopied(true)
      setTimeout(() => setCopied(false), 1500)
    } catch {
      window.prompt('Copy this code:', text) // clipboard blocked (e.g. http): let them copy by hand
    }
  }
  return (
    <button type="button" className="text-btn" onClick={copy}>
      {copied ? 'Copied ✓' : 'Copy'}
    </button>
  )
}

function TeamsTab() {
  const [teams, setTeams] = useState(null)
  const [users, setUsers] = useState([])
  const [orgCode, setOrgCode] = useState('')
  const [friendCode, setFriendCode] = useState('')
  const [open, setOpen] = useState(null) // team id whose members are shown
  const [form, setForm] = useState({ name: '', number: '', tier: 'COCKPIT' })
  const { busy, error, run } = useAction()

  const load = useCallback(
    () =>
      run('load', async () => {
        const [t, u, o, f] = await Promise.all([
          api('/admin/teams'),
          api('/admin/users'),
          api('/admin/organizer-code'),
          api('/admin/friend-code'),
        ])
        setTeams(t)
        setUsers(u)
        setOrgCode(o.invite_code)
        setFriendCode(f.invite_code)
      }),
    [run],
  )
  useEffect(() => {
    load()
  }, [load])

  const replace = (team) => team && setTeams((ts) => ts.map((t) => (t.id === team.id ? team : t)))

  async function create(e) {
    e.preventDefault()
    const team = await run('create', () =>
      api('/admin/teams', { method: 'POST', body: { ...form, number: Number(form.number) } }),
    )
    if (team) {
      setTeams((ts) => [...ts, team].sort((a, b) => a.number - b.number))
      setForm({ name: '', number: '', tier: form.tier })
    }
  }

  async function edit(team) {
    const name = window.prompt('Team name', team.name)
    if (name === null) return
    const number = window.prompt('Team number', team.number)
    if (number === null) return
    const tier = window.prompt('Tier: COCKPIT or AUTONOMA', team.tier)
    if (tier === null) return
    replace(
      await run(team.id, () =>
        api(`/admin/teams/${team.id}`, {
          method: 'PATCH',
          body: { name, number: Number(number), tier: tier.trim().toUpperCase() },
        }),
      ),
    )
  }

  async function newCode(team) {
    if (!window.confirm(`New code for ${team.name}? The old code stops working.`)) return
    replace(await run(team.id, () => api(`/admin/teams/${team.id}/invite-code`, { method: 'POST' })))
  }

  async function remove(team) {
    if (!window.confirm(`Delete ${team.name} and its group chat? Members keep their accounts.`))
      return
    const done = await run(team.id, () => api(`/admin/teams/${team.id}`, { method: 'DELETE' }).then(() => true))
    if (done) setTeams((ts) => ts.filter((t) => t.id !== team.id))
  }

  async function newOrgCode() {
    if (!window.confirm('New organizer code? The old code stops working.')) return
    const res = await run('org', () => api('/admin/organizer-code', { method: 'POST' }))
    if (res) setOrgCode(res.invite_code)
  }

  async function newFriendCode() {
    if (!window.confirm('New friends code? The old code stops working.')) return
    const res = await run('friend', () => api('/admin/friend-code', { method: 'POST' }))
    if (res) setFriendCode(res.invite_code)
  }

  return (
    <>
      {error && <p className="auth-error">{error}</p>}

      <section className="admin-card">
        <h3>Organizer invite code</h3>
        <p className="muted">Gives the organizer role. Share it only with organizers and mentors.</p>
        <div className="code-row">
          <code className="invite-code">{formatCode(orgCode)}</code>
          <CopyButton text={formatCode(orgCode)} />
          <button type="button" className="text-btn" onClick={newOrgCode} disabled={busy !== null}>
            New code
          </button>
        </div>
      </section>

      <section className="admin-card">
        <h3>Friends invite code</h3>
        <p className="muted">Gives a normal account with no team. Share it with friends, not with teams.</p>
        <div className="code-row">
          <code className="invite-code">{formatCode(friendCode)}</code>
          <CopyButton text={formatCode(friendCode)} />
          <button type="button" className="text-btn" onClick={newFriendCode} disabled={busy !== null}>
            New code
          </button>
        </div>
      </section>

      <section className="admin-card">
        <h3>New team</h3>
        <form className="admin-form" onSubmit={create}>
          <input
            placeholder="Team name"
            value={form.name}
            onChange={(e) => setForm({ ...form, name: e.target.value })}
            maxLength={50}
            required
          />
          <input
            placeholder="No."
            type="number"
            min={0}
            max={9999}
            value={form.number}
            onChange={(e) => setForm({ ...form, number: e.target.value })}
            required
          />
          <select value={form.tier} onChange={(e) => setForm({ ...form, tier: e.target.value })}>
            <option>COCKPIT</option>
            <option>AUTONOMA</option>
          </select>
          <button type="submit" className="primary-btn" disabled={busy !== null}>
            {busy === 'create' ? 'Creating…' : 'Create'}
          </button>
        </form>
      </section>

      {teams === null ? (
        <p className="search-hint">Loading…</p>
      ) : teams.length === 0 ? (
        <p className="search-hint">No teams yet.</p>
      ) : (
        <ul className="admin-list">
          {teams.map((t) => (
            <li key={t.id} className="admin-card">
              <div className="admin-row-head">
                <strong>
                  #{t.number} {t.name}
                </strong>
                <span className={`tier-badge tier-${t.tier.toLowerCase()}`}>{t.tier}</span>
              </div>
              <div className="code-row">
                <code className="invite-code">{formatCode(t.invite_code)}</code>
                <CopyButton text={formatCode(t.invite_code)} />
              </div>
              <div className="admin-actions">
                <button type="button" className="text-btn" onClick={() => setOpen(open === t.id ? null : t.id)}>
                  {t.member_count} {t.member_count === 1 ? 'member' : 'members'} {open === t.id ? '▲' : '▼'}
                </button>
                <Link to={`/teams/${t.id}`} className="text-btn">
                  Page
                </Link>
                <button type="button" className="text-btn" onClick={() => edit(t)} disabled={busy !== null}>
                  Edit
                </button>
                <button type="button" className="text-btn" onClick={() => newCode(t)} disabled={busy !== null}>
                  New code
                </button>
                <button type="button" className="text-btn danger-text" onClick={() => remove(t)} disabled={busy !== null}>
                  Delete
                </button>
              </div>
              {open === t.id && (
                <ul className="admin-members">
                  {users.filter((u) => u.team_id === t.id).map((u) => (
                    <li key={u.id}>
                      {displayName(u)} <span className="muted">@{u.username}</span>
                    </li>
                  ))}
                  {t.member_count === 0 && <li className="muted">Nobody yet. Send them the code.</li>}
                </ul>
              )}
            </li>
          ))}
        </ul>
      )}
    </>
  )
}

function UsersTab({ me }) {
  const [users, setUsers] = useState(null)
  const [teams, setTeams] = useState({})
  const [query, setQuery] = useState('')
  const { busy, error, run } = useAction()

  useEffect(() => {
    run('load', async () => {
      const [u, t] = await Promise.all([api('/admin/users'), api('/admin/teams')])
      setUsers(u)
      setTeams(Object.fromEntries(t.map((x) => [x.id, x.name])))
    })
  }, [run])

  const update = async (u, body) => {
    const updated = await run(u.id, () => api(`/admin/users/${u.id}`, { method: 'PATCH', body }))
    if (updated) setUsers((us) => us.map((x) => (x.id === u.id ? updated : x)))
  }

  async function ban(u) {
    const verb = u.is_banned ? 'Unban' : 'Ban'
    if (!window.confirm(`${verb} ${displayName(u)}?`)) return
    update(u, { is_banned: !u.is_banned })
  }

  async function remove(u) {
    if (!window.confirm(`Delete ${displayName(u)} and ALL their messages? This can't be undone.`))
      return
    const done = await run(u.id, () => api(`/admin/users/${u.id}`, { method: 'DELETE' }).then(() => true))
    if (done) setUsers((us) => us.filter((x) => x.id !== u.id))
  }

  const q = query.trim().toLowerCase()
  const shown = (users ?? []).filter(
    (u) =>
      !q ||
      [u.username, u.display_name, u.email, teams[u.team_id]].some((s) => s?.toLowerCase().includes(q)),
  )

  return (
    <>
      {error && <p className="auth-error">{error}</p>}
      <input
        className="admin-search"
        placeholder="Search name, email or team"
        value={query}
        onChange={(e) => setQuery(e.target.value)}
      />
      {users === null ? (
        <p className="search-hint">Loading…</p>
      ) : (
        <ul className="admin-list">
          {shown.map((u) => (
            <li key={u.id} className={`admin-card ${u.is_banned ? 'banned' : ''}`}>
              <div className="admin-row-head">
                <strong>{displayName(u)}</strong>
                <span className="muted">@{u.username}</span>
                {u.is_banned && <span className="tier-badge banned-badge">BANNED</span>}
                {u.push_enabled && <span title="Notifications on">🔔</span>}
              </div>
              <div className="muted admin-sub">
                {u.email} · {u.team_id ? teams[u.team_id] : 'no team'}
              </div>
              {u.id === me.id ? (
                <div className="muted admin-sub">This is you.</div>
              ) : (
                <div className="admin-actions">
                  <select
                    value={u.role}
                    onChange={(e) => update(u, { role: e.target.value })}
                    disabled={busy !== null}
                    aria-label={`Role of ${displayName(u)}`}
                  >
                    {ROLES.map((r) => (
                      <option key={r}>{r}</option>
                    ))}
                  </select>
                  <button type="button" className="text-btn" onClick={() => ban(u)} disabled={busy !== null}>
                    {u.is_banned ? 'Unban' : 'Ban'}
                  </button>
                  <button type="button" className="text-btn danger-text" onClick={() => remove(u)} disabled={busy !== null}>
                    Delete
                  </button>
                </div>
              )}
            </li>
          ))}
        </ul>
      )}
    </>
  )
}

function BroadcastTab() {
  const [text, setText] = useState('')
  const [result, setResult] = useState('')
  const { busy, error, run } = useAction()

  async function send(e) {
    e.preventDefault()
    if (!window.confirm('Send this to EVERYONE as an announcement + notification?')) return
    const res = await run('send', () => api('/admin/broadcast', { method: 'POST', body: { text } }))
    if (res) {
      setResult(`Sent to ${res.recipients} people.`)
      setText('')
    }
  }

  return (
    <section className="admin-card">
      <h3>Broadcast</h3>
      <p className="muted">
        Posted in Announcements and sent as a notification to everyone, even if the app is open.
      </p>
      <form className="admin-broadcast" onSubmit={send}>
        <textarea
          value={text}
          onChange={(e) => setText(e.target.value)}
          maxLength={2000}
          rows={4}
          placeholder="e.g. Lights out in 10 minutes – all teams to the pit lane"
          required
        />
        {error && <p className="auth-error">{error}</p>}
        {result && <p className="auth-notice">{result}</p>}
        <button type="submit" className="primary-btn" disabled={busy !== null || !text.trim()}>
          {busy === 'send' ? 'Sending…' : 'Send to everyone'}
        </button>
      </form>
    </section>
  )
}

function StatsTab() {
  const [s, setS] = useState(null)
  const { error, run } = useAction()
  useEffect(() => {
    run('load', async () => setS(await api('/admin/stats')))
  }, [run])

  if (error) return <p className="auth-error">{error}</p>
  if (!s) return <p className="search-hint">Loading…</p>
  const maxDay = Math.max(1, ...s.messages_per_day.map((d) => d.messages))
  const tiles = [
    ['Users', s.users_total],
    ['Active today', s.active_today],
    ['Notifications on', s.push_enabled_users],
    ['Banned', s.users_banned],
    ['Storage used', s.storage_bytes == null ? '–' : formatSize(s.storage_bytes)],
  ]
  return (
    <>
      <div className="stat-grid">
        {tiles.map(([label, value]) => (
          <div key={label} className="stat-tile">
            <span className="stat-value">{value}</span>
            <span className="stat-label">{label}</span>
          </div>
        ))}
      </div>
      <section className="admin-card">
        <h3>By role</h3>
        <ul className="stat-list">
          {ROLES.map((r) => (
            <li key={r}>
              <span>{r}</span>
              <span className="stat-num">{s.users_by_role[r] ?? 0}</span>
            </li>
          ))}
        </ul>
      </section>
      <section className="admin-card">
        <h3>By team</h3>
        <ul className="stat-list">
          {s.users_by_team.map((t) => (
            <li key={t.team}>
              <span>
                {t.team} <span className="muted">{t.tier}</span>
              </span>
              <span className="stat-num">{t.users}</span>
            </li>
          ))}
          {s.users_by_team.length === 0 && <li className="muted">No teams yet.</li>}
        </ul>
      </section>
      <section className="admin-card">
        <h3>Messages per day (last 14 days)</h3>
        <ul className="stat-bars">
          {s.messages_per_day.map((d) => (
            <li key={d.day}>
              <span className="stat-day">{d.day.slice(5)}</span>
              <span className="stat-bar" style={{ width: `${(d.messages / maxDay) * 100}%` }} />
              <span className="stat-num">{d.messages}</span>
            </li>
          ))}
          {s.messages_per_day.length === 0 && <li className="muted">No messages yet.</li>}
        </ul>
      </section>
    </>
  )
}

// Shared groups for people from JAGP Paddock: pick who joins each group automatically. Everyone it fits joins now,
// and newcomers join the next time they open Diwan from Paddock. Turning it off removes nobody.
const PADDOCK_AUDIENCES = [
  ['', 'Not shared'],
  ['all', 'Everyone from Paddock'],
  ['organizers', 'Organizers from Paddock'],
  ['participants', 'Team members from Paddock'],
  ['COCKPIT', 'COCKPIT teams'],
  ['AUTONOMA', 'AUTONOMA teams'],
]

function GroupsTab() {
  const [groups, setGroups] = useState(null)
  const { busy, error, run } = useAction()

  const load = useCallback(async () => {
    const res = await run('load', () => api('/admin/groups'))
    if (res) setGroups(res)
  }, [run])
  useEffect(() => {
    load()
  }, [load])

  async function share(g, audience) {
    const res = await run(g.id, () =>
      api(`/admin/groups/${g.id}/paddock`, { method: 'PUT', body: { paddock_audience: audience || null } }),
    )
    if (res) setGroups((prev) => prev.map((x) => (x.id === res.id ? res : x)))
  }

  return (
    <>
      {error && <p className="auth-error">{error}</p>}
      <section className="admin-card">
        <h3>Shared with JAGP Paddock</h3>
        <p className="muted">
          People who sign in with their Paddock account join the groups you share with them here. Make a group first
          (New group in the chat list), then pick who it is for.
        </p>
      </section>
      {groups === null ? (
        <p className="search-hint">Loading…</p>
      ) : groups.length === 0 ? (
        <p className="search-hint">No groups yet.</p>
      ) : (
        <ul className="admin-list">
          {groups.map((g) => (
            <li key={g.id} className="admin-card">
              <div className="admin-row-head">
                <strong>{g.name || 'Group'}</strong>
                <span className="muted admin-sub">
                  {g.members} {g.members === 1 ? 'member' : 'members'}
                </span>
              </div>
              <div className="admin-actions">
                <select
                  value={g.paddock_audience || ''}
                  onChange={(e) => share(g, e.target.value)}
                  disabled={busy !== null}
                  aria-label={`Who from Paddock joins ${g.name || 'this group'}`}
                >
                  {PADDOCK_AUDIENCES.map(([v, label]) => (
                    <option key={v} value={v}>
                      {label}
                    </option>
                  ))}
                </select>
              </div>
            </li>
          ))}
        </ul>
      )}
    </>
  )
}
