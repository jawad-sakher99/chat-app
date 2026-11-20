import { useEffect, useRef, useState } from 'react'
import { formatDuration } from '../useVoiceRecorder'

// Play/pause + seek bar for a voice note. The stored duration is used for display,
// because WebM recordings from Chrome often report no duration ("Infinity").
export default function VoicePlayer({ src, durationMs, onError }) {
  const audio = useRef(null)
  const [playing, setPlaying] = useState(false)
  const [positionMs, setPositionMs] = useState(0)

  useEffect(() => {
    const a = audio.current
    const onTime = () => setPositionMs(a.currentTime * 1000)
    const onEnd = () => {
      setPlaying(false)
      setPositionMs(0)
    }
    const onPause = () => setPlaying(false)
    const onPlay = () => setPlaying(true)
    a.addEventListener('timeupdate', onTime)
    a.addEventListener('ended', onEnd)
    a.addEventListener('pause', onPause)
    a.addEventListener('play', onPlay)
    return () => {
      a.removeEventListener('timeupdate', onTime)
      a.removeEventListener('ended', onEnd)
      a.removeEventListener('pause', onPause)
      a.removeEventListener('play', onPlay)
    }
  }, [])

  function toggle() {
    const a = audio.current
    if (a.paused) {
      // Only one voice note plays at a time.
      document.querySelectorAll('audio').forEach((other) => other !== a && other.pause())
      a.play().catch(() => onError?.())
    } else {
      a.pause()
    }
  }

  function seek(e) {
    const ms = Number(e.target.value)
    audio.current.currentTime = ms / 1000
    setPositionMs(ms)
  }

  return (
    <div className="voice-player">
      <button
        type="button"
        className="voice-play"
        onClick={toggle}
        aria-label={playing ? 'Pause voice message' : 'Play voice message'}
      >
        {playing ? '❚❚' : '▶'}
      </button>
      <input
        type="range"
        min={0}
        max={durationMs}
        step={100}
        value={Math.min(positionMs, durationMs)}
        onChange={seek}
        aria-label="Voice message position"
      />
      <span className="voice-time">
        {formatDuration(playing || positionMs ? positionMs : durationMs)}
      </span>
      <audio ref={audio} src={src} preload="metadata" onError={onError} />
    </div>
  )
}
