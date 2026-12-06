r"""Allow the web app to upload straight to the bucket (P10.1 direct uploads).

Sets the bucket's CORS rules through the S3 API (works on local Garage and Backblaze B2).
Origins come from CORS_ORIGINS (the same list the API uses). Safe to re-run.

Local:      in backend/:  .venv\Scripts\python scripts/set_cors.py
Production: set the S3_* and CORS_ORIGINS variables of the host first (see the P8 checklist).
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.config import settings  # noqa: E402
from app.storage import _s3  # noqa: E402


def main() -> None:
    rules = {
        "CORSRules": [
            {
                "AllowedOrigins": settings.cors_origins,
                "AllowedMethods": ["GET", "HEAD", "PUT"],
                "AllowedHeaders": ["*"],
                "ExposeHeaders": ["ETag"],
                "MaxAgeSeconds": 3600,
            }
        ]
    }
    _s3.put_bucket_cors(Bucket=settings.s3_bucket, CORSConfiguration=rules)
    print("CORS set on", settings.s3_bucket, "for", ", ".join(settings.cors_origins))
    print(_s3.get_bucket_cors(Bucket=settings.s3_bucket)["CORSRules"])


if __name__ == "__main__":
    main()
