"""Videos and files (P10.1): allow-list, size limits and content checks.

The browser uploads straight to object storage with a presigned PUT whose signature
covers the exact Content-Length and Content-Type (storage rejects anything else).
After the upload, `check_upload` looks at the stored object (size, type, first bytes)
before a message may point at it.
"""
import re
import uuid
from urllib.parse import quote

from app import storage

MAX_VIDEO_BYTES = 50 * 1024 * 1024
MAX_FILE_BYTES = 25 * 1024 * 1024
MAX_THUMB_BYTES = 512 * 1024
MAX_VIDEO_MS = 60 * 60 * 1000

VIDEO_TYPES = {"mp4": "video/mp4", "mov": "video/quicktime", "webm": "video/webm"}
FILE_TYPES = {
    "pdf": "application/pdf",
    "doc": "application/msword",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "xls": "application/vnd.ms-excel",
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "ppt": "application/vnd.ms-powerpoint",
    "pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    "txt": "text/plain",
    "csv": "text/csv",
    "zip": "application/zip",
}
OLE = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"  # old Office files (doc/xls/ppt)
ZIP = (b"PK\x03\x04", b"PK\x05\x06")  # zip and the new Office files (docx/xlsx/pptx)
MP4_BOXES = (b"ftyp", b"moov", b"mdat", b"wide", b"free", b"skip")  # first box of mp4/mov


class InvalidUpload(ValueError):
    pass


def ext_of(name: str) -> str:
    return name.rsplit(".", 1)[-1].lower() if "." in name else ""


def limits(kind: str) -> tuple[dict[str, str], int]:
    """(allowed extension -> content type, max bytes) for "video" or "file"."""
    return (VIDEO_TYPES, MAX_VIDEO_BYTES) if kind == "video" else (FILE_TYPES, MAX_FILE_BYTES)


def check_new(kind: str, name: str, size: int) -> str:
    """Validate a planned upload; returns its extension."""
    types, max_bytes = limits(kind)
    ext = ext_of(name)
    if ext not in types:
        allowed = ", ".join(types)
        raise InvalidUpload(f"This file type isn't allowed (allowed: {allowed})")
    if size > max_bytes:
        raise InvalidUpload(f"{'Video' if kind == 'video' else 'File'} must be {max_bytes // 2**20} MB or smaller")
    return ext


def content_disposition(name: str) -> str:
    """attachment + the original name (ASCII fallback, full UTF-8 name for modern browsers)."""
    ascii_name = re.sub(r'[^A-Za-z0-9._ -]', "_", name)[:100] or "file"
    return f"attachment; filename=\"{ascii_name}\"; filename*=UTF-8''{quote(name[:150])}"


def safe_name(name: str, ext: str) -> str:
    """The display/download name, always ending in the checked extension (never "x.pdf.exe")."""
    name = " ".join(name.split())
    return name if ext_of(name) == ext else f"{name}.{ext}"


def new_key(chat_id: int, user_id: int, ext: str) -> str:
    # The uploader is part of the key, so nobody can attach someone else's upload.
    return f"chats/{chat_id}/{user_id}-{uuid.uuid4().hex}.{ext}"


def thumb_key(key: str) -> str:
    return key.rsplit(".", 1)[0] + ".thumb.jpg"


KEY_RE = re.compile(r"^chats/(\d+)/(\d+)-[0-9a-f]{32}\.([a-z0-9]+)$")


def kind_of_key(key: str, chat_id: int, user_id: int) -> tuple[str, str]:
    """(kind, ext) of an upload key that belongs to this chat and user, else raise."""
    m = KEY_RE.match(key)
    if not m or int(m[1]) != chat_id or int(m[2]) != user_id:
        raise InvalidUpload("Unknown upload")
    ext = m[3]
    if ext in VIDEO_TYPES:
        return "video", ext
    if ext in FILE_TYPES:
        return "file", ext
    raise InvalidUpload("Unknown upload")


def _magic_ok(ext: str, head: bytes) -> bool:
    if ext in ("mp4", "mov"):
        return head[4:8] in MP4_BOXES
    if ext == "webm":
        return head[:4] == b"\x1a\x45\xdf\xa3"
    if ext == "pdf":
        return head.startswith(b"%PDF")
    if ext in ("docx", "xlsx", "pptx", "zip"):
        return head[:4] in ZIP
    if ext in ("doc", "xls", "ppt"):
        return head.startswith(OLE)
    return b"\x00" not in head  # txt / csv: plain text has no NUL bytes


def check_upload(key: str, kind: str, ext: str) -> int:
    """Check the stored object; returns its size. Deletes it and raises if it's wrong."""
    types, max_bytes = limits(kind)
    info = storage.head(key)
    if info is None:
        raise InvalidUpload("Upload not found. Try again.")
    size, content_type = info
    head = storage.read_start(key, 4096) if size else b""
    if size == 0 or size > max_bytes or content_type != types[ext] or not _magic_ok(ext, head):
        storage.delete_object(key)
        raise InvalidUpload("The file doesn't match its type")
    return size


def check_thumb(key: str) -> bool:
    """True if a valid thumbnail JPEG was uploaded (a bad one is deleted, never fatal)."""
    info = storage.head(key)
    if info is None:
        return False
    size, content_type = info
    if size > MAX_THUMB_BYTES or content_type != "image/jpeg" or not storage.read_start(key, 3) == b"\xff\xd8\xff":
        storage.delete_object(key)
        return False
    return True
