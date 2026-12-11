"""Where recordings and photos are kept.

On your own computer they're files in uploads/. Online they can go in an
S3-compatible bucket (Cloudflare R2, Backblaze B2, Amazon S3) instead, so they
survive restarts on a host without a disk: set the STORAGE_ settings in .env.

Files are named by memories.save_upload, a random name like "Xb3...Qk.jpg",
and never change once saved.
"""

import mimetypes
import os
import shutil
from functools import cache
from pathlib import Path

UPLOAD_DIR = Path(os.environ.get("UPLOAD_DIR") or Path(__file__).with_name("uploads"))

BUCKET = os.environ.get("STORAGE_BUCKET")
ENDPOINT = os.environ.get("STORAGE_ENDPOINT")
# how long a link to a recording or photo works once the family's page hands it out
LINK_SECONDS = 60 * 60

# files the bucket is known to have, so pages don't ask it about the same photo every time
_seen = set()


def in_bucket():
    return bool(BUCKET)


@cache
def _client():
    import boto3
    from botocore.config import Config
    return boto3.client(
        "s3",
        endpoint_url=ENDPOINT,
        aws_access_key_id=os.environ.get("STORAGE_KEY_ID"),
        aws_secret_access_key=os.environ.get("STORAGE_SECRET"),
        region_name=os.environ.get("STORAGE_REGION") or "auto",
        # links look like ENDPOINT/bucket/name, so the page's security policy only has to allow ENDPOINT
        config=Config(signature_version="s3v4", s3={"addressing_style": "path"}),
    )


def _missing(error):
    return error.response.get("Error", {}).get("Code") in ("404", "NoSuchKey", "NotFound")


def save(name, file):
    """Keep an uploaded file (a Werkzeug FileStorage) under this name."""
    if in_bucket():
        file.stream.seek(0)
        kind = mimetypes.guess_type(name)[0] or "application/octet-stream"
        _client().upload_fileobj(file.stream, BUCKET, name, ExtraArgs={"ContentType": kind})
        _seen.add(name)
    else:
        UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
        file.save(UPLOAD_DIR / name)


def exists(name):
    if not in_bucket():
        return (UPLOAD_DIR / name).is_file()
    if name in _seen:
        return True
    from botocore.exceptions import ClientError
    try:
        _client().head_object(Bucket=BUCKET, Key=name)
    except ClientError as error:
        if _missing(error):
            return False
        raise
    _seen.add(name)
    return True


def first_bytes(name, count=16):
    """The start of a file, to check what kind it really is, or None if it's gone."""
    if not in_bucket():
        found = UPLOAD_DIR / name
        if not found.is_file():
            return None
        with found.open("rb") as f:
            return f.read(count)
    from botocore.exceptions import ClientError
    try:
        reply = _client().get_object(Bucket=BUCKET, Key=name, Range=f"bytes=0-{count - 1}")
    except ClientError as error:
        if _missing(error):
            return None
        raise
    return reply["Body"].read()


def copy_to(name, out):
    """Write a file into an open file (like one inside a zip). False if it's gone missing."""
    if not in_bucket():
        found = UPLOAD_DIR / name
        if not found.is_file():
            return False
        with found.open("rb") as f:
            shutil.copyfileobj(f, out)
        return True
    from botocore.exceptions import ClientError
    try:
        _client().download_fileobj(BUCKET, name, out)
    except ClientError as error:
        if _missing(error):
            return False
        raise
    return True


def delete(name):
    _seen.discard(name)
    if in_bucket():
        _client().delete_object(Bucket=BUCKET, Key=name)
    else:
        (UPLOAD_DIR / name).unlink(missing_ok=True)


def link(name):
    """A short-lived link straight to the bucket, for someone who's allowed to see the file."""
    return _client().generate_presigned_url("get_object", Params={"Bucket": BUCKET, "Key": name},
                                            ExpiresIn=LINK_SECONDS)
