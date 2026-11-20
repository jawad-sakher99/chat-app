import { useEffect, useRef } from 'react'

// Full-screen photo viewer (native <dialog>: Esc and backdrop for free). Click to close.
export default function ImageViewer({ src, alt, onClose }) {
  const dialog = useRef(null)

  useEffect(() => {
    if (!dialog.current.open) dialog.current.showModal()
  }, [])

  return (
    <dialog ref={dialog} className="image-viewer" onClose={onClose} onClick={onClose}>
      <img src={src} alt={alt} />
      <button type="button" className="icon-btn image-viewer-close" aria-label="Close">
        ✕
      </button>
    </dialog>
  )
}
