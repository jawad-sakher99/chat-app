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
