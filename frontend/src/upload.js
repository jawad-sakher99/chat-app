import { api } from './api'

// Videos and files (P10.1). Limits and the allow-list must match backend/app/media.py.
export const KINDS = {
  video: { maxMb: 50, exts: ['mp4', 'mov', 'webm'], accept: 'video/mp4,video/quicktime,video/webm,.mp4,.mov,.webm' },
  file: {
    maxMb: 25,
    exts: ['pdf', 'doc', 'docx', 'xls', 'xlsx', 'ppt', 'pptx', 'txt', 'csv', 'zip'],
    accept: '.pdf,.doc,.docx,.xls,.xlsx,.ppt,.pptx,.txt,.csv,.zip',
  },
}

export const extOf = (name) => (name.includes('.') ? name.split('.').pop().toLowerCase() : '')

// An error message, or '' if the file may be sent.
export function checkFile(kind, file) {
  const { maxMb, exts } = KINDS[kind]
  if (!exts.includes(extOf(file.name))) return `Allowed: ${exts.join(', ')}`
  if (file.size > maxMb * 1024 * 1024) return `${kind === 'video' ? 'Video' : 'File'} must be ${maxMb} MB or smaller`
  return ''
}

export function formatSize(bytes) {
  if (bytes == null) return ''
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 * 1024) return `${Math.round(bytes / 1024)} KB`
  return `${(bytes / 1024 / 1024).toFixed(1)} MB`
}

// First frame (as a small JPEG), duration and size of a video, read in the browser.
// Resolves with nulls if this browser can't decode it (e.g. HEVC .mov in Chrome).
export function videoInfo(file) {
  return new Promise((resolve) => {
    const url = URL.createObjectURL(file)
    const v = document.createElement('video')
    const done = (info) => {
      clearTimeout(timer)
      URL.revokeObjectURL(url)
      v.removeAttribute('src')
      resolve(info)
    }
    const none = { thumb: null, durationMs: null, width: null, height: null }
    const timer = setTimeout(() => done(none), 8000)
    v.muted = true
    v.playsInline = true
    v.preload = 'auto'
    v.onerror = () => done(none)
    v.onloadedmetadata = () => {
      v.currentTime = Math.min(0.1, (v.duration || 1) / 2) // frame 0 is often black
    }
    v.onseeked = () => {
      const scale = Math.min(1, 480 / Math.max(v.videoWidth, v.videoHeight, 1))
      const canvas = document.createElement('canvas')
      canvas.width = Math.round(v.videoWidth * scale)
      canvas.height = Math.round(v.videoHeight * scale)
      const info = {
        durationMs: Number.isFinite(v.duration) ? Math.round(v.duration * 1000) : null,
        width: v.videoWidth || null,
        height: v.videoHeight || null,
      }
      if (!canvas.width || !canvas.height) return done({ ...info, thumb: null })
      canvas.getContext('2d').drawImage(v, 0, 0, canvas.width, canvas.height)
      canvas.toBlob((blob) => done({ ...info, thumb: blob }), 'image/jpeg', 0.7)
    }
    v.src = url
  })
}

// PUT straight to storage (XHR: fetch can't report upload progress).
function put({ url, headers }, body, onProgress, signal) {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest()
    xhr.open('PUT', url)
    Object.entries(headers).forEach(([k, v]) => xhr.setRequestHeader(k, v))
    xhr.upload.onprogress = (e) => e.lengthComputable && onProgress?.(e.loaded / e.total)
    xhr.onload = () => (xhr.status < 300 ? resolve() : reject(new Error(`Upload failed (${xhr.status})`)))
    xhr.onerror = () => reject(new Error('Upload failed. Check your connection and retry.'))
    xhr.onabort = () => reject(new DOMException('Cancelled', 'AbortError'))
    signal?.addEventListener('abort', () => xhr.abort())
    xhr.send(body)
  })
}

// Ask the API for an upload link, upload, then create the message. Returns the message.
export async function sendUpload(chatId, kind, file, { caption, replyToId, onProgress, signal }) {
  const name = file.name || (kind === 'video' ? 'video.mp4' : 'file')
  const info = kind === 'video' ? await videoInfo(file) : {}
  const ticket = await api(`/chats/${chatId}/uploads`, {
    method: 'POST',
    body: { kind, name, size: file.size, thumb_size: info.thumb?.size ?? null },
    signal,
  })
  if (ticket.thumb && info.thumb) await put(ticket.thumb, info.thumb, null, signal)
  await put(ticket.upload, file, onProgress, signal)
  return api(`/chats/${chatId}/messages/media`, {
    method: 'POST',
    body: {
      key: ticket.key,
      name,
      caption,
      has_thumb: Boolean(ticket.thumb && info.thumb),
      duration_ms: info.durationMs,
      width: info.width,
      height: info.height,
      reply_to_id: replyToId ?? null,
    },
    signal,
  })
}
