import { useCallback, useEffect, useRef, useState } from 'react'

export const MAX_VOICE_MS = 5 * 60 * 1000 // must match the backend

// Formats in order of preference. Chrome/Firefox/Android record WebM (Opus);
// Safari/iPhone only record MP4 (AAC).
const MIME_TYPES = ['audio/webm;codecs=opus', 'audio/webm', 'audio/mp4', 'audio/ogg;codecs=opus']

function pickMimeType() {
  if (typeof MediaRecorder === 'undefined') return null
  return MIME_TYPES.find((t) => MediaRecorder.isTypeSupported(t)) ?? ''
}

// Record a voice note with the browser's MediaRecorder.
//   start()  asks for the microphone and starts recording
//   stop()   resolves to { blob, durationMs, mimeType }
//   cancel() throws the recording away
export function useVoiceRecorder() {
  const [recording, setRecording] = useState(false)
  const [elapsedMs, setElapsedMs] = useState(0)
  const recorder = useRef(null)
  const chunks = useRef([])
  const startedAt = useRef(0)
  const timer = useRef(null)
  const finish = useRef(null) // resolve function of the pending stop()

  const cleanup = useCallback(() => {
    clearInterval(timer.current)
    recorder.current?.stream.getTracks().forEach((t) => t.stop()) // turn the mic off
    recorder.current = null
    setRecording(false)
    setElapsedMs(0)
  }, [])

  const stop = useCallback(
    () =>
      new Promise((resolve) => {
        const r = recorder.current
        if (!r) return resolve(null)
        finish.current = resolve
        r.stop() // "dataavailable" then "stop" fire, see start()
      }),
    [],
  )

  const start = useCallback(async () => {
    const mimeType = pickMimeType()
    if (mimeType === null) throw new Error('Voice notes are not supported in this browser')
    let stream
    try {
      stream = await navigator.mediaDevices.getUserMedia({ audio: true })
    } catch {
      throw new Error('Microphone access was blocked. Allow it in your browser settings.')
    }
    const r = new MediaRecorder(stream, mimeType ? { mimeType } : undefined)
    chunks.current = []
    r.ondataavailable = (e) => e.data.size && chunks.current.push(e.data)
    r.onstop = () => {
      const durationMs = Math.min(Date.now() - startedAt.current, MAX_VOICE_MS)
      const type = r.mimeType || mimeType || 'audio/webm'
      const blob = new Blob(chunks.current, { type })
      cleanup()
      finish.current?.({ blob, durationMs, mimeType: type })
      finish.current = null
    }
    recorder.current = r
    startedAt.current = Date.now()
    r.start()
    setRecording(true)
    timer.current = setInterval(() => {
      const ms = Date.now() - startedAt.current
      setElapsedMs(ms)
      if (ms >= MAX_VOICE_MS) r.stop() // hard limit: stop() result is still delivered
    }, 200)
  }, [cleanup])

  const cancel = useCallback(() => {
    if (!recorder.current) return
    finish.current = null
    recorder.current.onstop = cleanup // discard: don't build a blob
    recorder.current.stop()
  }, [cleanup])

  // Leaving the chat mid-recording: release the microphone.
  useEffect(() => () => cancel(), [cancel])

  return { recording, elapsedMs, start, stop, cancel }
}

// 75000 -> "1:15"
export function formatDuration(ms) {
  const total = Math.round((ms ?? 0) / 1000)
  return `${Math.floor(total / 60)}:${String(total % 60).padStart(2, '0')}`
}
