"""Image processing for uploads (Pillow)."""
import io

from PIL import Image, ImageOps, UnidentifiedImageError

Image.MAX_IMAGE_PIXELS = 40_000_000  # refuse "decompression bombs" (huge pixel counts)

ALLOWED_FORMATS = {"JPEG", "PNG", "WEBP", "GIF"}
AVATAR_SIZE = 256


class InvalidImage(ValueError):
    pass


def make_avatar(data: bytes) -> bytes:
    """Validate an uploaded image and return a 256x256 square WebP.

    Re-encoding means we never store the user's original file: metadata such as
    GPS location is dropped, and anything that isn't a real image is rejected.
    """
    try:
        img = Image.open(io.BytesIO(data))
        if img.format not in ALLOWED_FORMATS:
            raise InvalidImage("Use a JPEG, PNG, WebP or GIF image")
        img.load()
    except (UnidentifiedImageError, Image.DecompressionBombError, OSError) as e:
        raise InvalidImage("That file is not a valid image") from e

    img = ImageOps.exif_transpose(img)  # respect phone camera rotation
    img = img.convert("RGBA" if img.mode in ("RGBA", "LA", "P") else "RGB")
    img = ImageOps.fit(img, (AVATAR_SIZE, AVATAR_SIZE), Image.Resampling.LANCZOS)

    out = io.BytesIO()
    img.save(out, format="WEBP", quality=85)
    return out.getvalue()
