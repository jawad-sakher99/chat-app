import { useCallback, useEffect, useState } from 'react'
import { api } from '../api'
import { useRealtimeEvents } from '../realtime'

// Knockout bracket (round of 32 to the final) from JAGP Paddock, read-only. Empty until qualifying times are in.
export default function Bracket({ tier, myTeamId }) {
  const [data, setData] = useState(null)
  const load = useCallback(() => api('/race/bracket').then(setData, () => {}), [])
  useEffect(() => { load() }, [load])
  useRealtimeEvents((e) => (e.type === 'race.changed' || e.type === 'resync') && load())

  const tiers = (tier ? [tier] : ['COCKPIT', 'AUTONOMA']).filter((t) => data?.[t]?.length)
  if (!data || tiers.length === 0) return null
  return (
    <section className="race-section">
      <div className="race-section-head">
        <h3>Knockout</h3>
        <span className="tier-badge paddock-badge" title="From JAGP Paddock">PADDOCK</span>
      </div>
      {tiers.map((t) => (
        <div key={t} className="bracket">
          {!tier && <h4>{t}</h4>}
          <div className="bracket-rounds">
            {data[t].map((round) => (
              <div key={round.name} className="bracket-round">
                <span className="muted">{round.name} · {round.layout}</span>
                {round.matches.map((m) => (
                  <div key={m.key} className="bracket-match">
                    <Side side={m.a} winner={m.winner} mine={myTeamId} />
                    <Side side={m.b} winner={m.winner} mine={myTeamId} />
                  </div>
                ))}
              </div>
            ))}
          </div>
        </div>
      ))}
    </section>
  )
}

function Side({ side, winner, mine }) {
  const won = winner != null && side.team_id === winner
  const lost = winner != null && side.team_id != null && side.team_id !== winner
  const cls = ['bracket-side', won && 'won', lost && 'lost', side.team_id != null && side.team_id === mine && 'mine'].filter(Boolean).join(' ')
  return (
    <div className={cls}>
      <span className="bracket-seed">{side.seed ?? ''}</span>
      <span className="bracket-name">
        {side.team_id != null ? `${String(side.number).padStart(2, '0')} ${side.name}` : side.bye ? 'bye' : 'to be decided'}
      </span>
    </div>
  )
}
