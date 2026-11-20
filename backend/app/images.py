"""Image processing for uploads (Pillow)."""
import io

from PIL import Image, ImageOps, UnidentifiedImageError

Image.MAX_IMAGE_PIXELS = 40_000_000  # refuse "decompression bombs" (huge pixel counts)

ALLOWED_FORMATS = {"JPEG", "PNG", "WEBP", "GIF"}
AVATAR_SIZE = 256
CHAT_IMAGE_MAX_SIDE = 1600  # big enough for a phone screen, small enough to load fast


class InvalidImage(ValueError):
    pass


def _open(data: bytes) -> Image.Image:
    """Open and fully decode an upload; reject anything that isn't a real image.

    Re-encoding afterwards means we never store the user's original file: metadata
    such as GPS location is dropped, and odd file contents can't sneak through.
    """
    try:
        img = Image.open(io.BytesIO(data))
        if img.format not in ALLOWED_FORMATS:
            raise InvalidImage("Use a JPEG, PNG, WebP or GIF image")
        img.load()  # animated GIFs: only the first frame is kept
    except (UnidentifiedImageError, Image.DecompressionBombError, OSError) as e:
        raise InvalidImage("That file is not a valid image") from e
    img = ImageOps.exif_transpose(img)  # respect phone camera rotation
    return img.convert("RGBA" if img.mode in ("RGBA", "LA", "P") else "RGB")


def make_avatar(data: bytes) -> bytes:
    """Validate an uploaded image and return a 256x256 square WebP."""
    img = ImageOps.fit(_open(data), (AVATAR_SIZE, AVATAR_SIZE), Image.Resampling.LANCZOS)
    out = io.BytesIO()
    img.save(out, format="WEBP", quality=85)
    return out.getvalue()


def make_chat_image(data: bytes) -> tuple[bytes, int, int]:
    """Validate a chat photo; return (WebP bytes, width, height), longest side <= 1600 px."""
    img = _open(data)
    img.thumbnail((CHAT_IMAGE_MAX_SIDE, CHAT_IMAGE_MAX_SIDE), Image.Resampling.LANCZOS)
    out = io.BytesIO()
    img.save(out, format="WEBP", quality=80)
    return out.getvalue(), img.width, img.height
