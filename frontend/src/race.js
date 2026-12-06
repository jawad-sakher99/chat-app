import { useCallback, useEffect, useState } from 'react'
import { api } from './api'
import { useRealtimeEvents } from './realtime'

export const FLAGS = {
  GREEN: { label: 'GREEN FLAG', text: 'Track is running', icon: '🟢' },
  YELLOW: { label: 'YELLOW FLAG', text: 'Caution', icon: '🟡' },
  RED: { label: 'RED FLAG', text: 'Session stopped', icon: '🔴' },
  CHEQUERED: { label: 'CHEQUERED FLAG', text: 'Session over', icon: '🏁' },
}

// Current track flag, kept live by the "flag" WebSocket event (P10.2).
export function useTrackFlag() {
  const [flag, setFlag] = useState(null)
  const load = useCallback(() => {
    api('/race/flag').then(setFlag, () => {})
  }, [])
  useEffect(load, [load])
  useRealtimeEvents((e) => {
    if (e.type === 'flag') setFlag(e.flag)
    else if (e.type === 'resync') load()
  })
  return flag
}

export const SLOT_LABELS = { waiting: 'Waiting', called: 'Called', on_track: 'On track', done: 'Done', skipped: 'Skipped' }
export const teamLabel = (e) => `#${String(e.team_number).padStart(2, '0')} ${e.team_name}`

// Race sessions with their run order; re-fetched on every "race.changed" event.
export function useRaceSessions() {
  const [sessions, setSessions] = useState(null)
  const [error, setError] = useState('')
  const load = useCallback(() => {
    api('/race/sessions').then(
      (s) => {
        setSessions(s)
        setError('')
      },
      (err) => setError(err.message),
    )
  }, [])
  useEffect(load, [load])
  useRealtimeEvents((e) => (e.type === 'race.changed' || e.type === 'resync') && load())
  return { sessions, error, reload: load }
}

// 83456 -> "1:23.456"
export const formatLap = (ms) => {
  if (ms == null) return '–'
  const m = Math.floor(ms / 60000)
  const s = ((ms % 60000) / 1000).toFixed(3).padStart(6, '0')
  return `${m}:${s}`
}
