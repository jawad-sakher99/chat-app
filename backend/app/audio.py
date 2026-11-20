"""Voice note validation.

Browsers record in different containers: Chrome/Firefox/Android -> WebM (Opus),
Safari/iPhone -> MP4 (AAC), some Firefox versions -> Ogg (Opus). We don't re-encode
(that would need ffmpeg on the server), but we check the file's "magic bytes" so only
real audio containers are stored, and we take the content type from the bytes, never
from what the client claims.
"""

MAX_VOICE_BYTES = 5 * 1024 * 1024  # ~5 minutes of Opus at typical voice bitrates
MAX_VOICE_MS = 5 * 60 * 1000


class InvalidAudio(ValueError):
    pass


def detect_audio(data: bytes) -> tuple[str, str]:
    """Return (content_type, file_extension) for a supported recording, else raise."""
    if data[:4] == b"\x1a\x45\xdf\xa3":  # EBML header = WebM / Matroska
        return "audio/webm", "webm"
    if data[:4] == b"OggS":
        return "audio/ogg", "ogg"
    if data[4:8] == b"ftyp":  # ISO base media (MP4 / M4A)
        return "audio/mp4", "m4a"
    raise InvalidAudio("Unsupported audio format (use WebM, Ogg or MP4)")
