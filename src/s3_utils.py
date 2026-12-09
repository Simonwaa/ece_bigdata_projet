"""S3 access shared by every step. Uses the credentials that Onyxia injects into the service."""
import os
import socket
from datetime import datetime, timezone

import s3fs

# Personal bucket = Onyxia user name (namespace without "user-"). Override with S3_BUCKET.
BUCKET = os.environ.get("S3_BUCKET", "s-duparc-ece")
PREFIX = f"{BUCKET}/bigdata_project"
RAW = f"{PREFIX}/raw"  # bronze: files exactly as downloaded
PROCESSED = f"{PREFIX}/processed"  # silver: cleaned, typed, one row per event
FINAL = f"{PREFIX}/final"  # gold: aggregates answering the question


def get_fs() -> s3fs.S3FileSystem:
    return s3fs.S3FileSystem(
        client_kwargs={"endpoint_url": "https://" + os.environ["AWS_S3_ENDPOINT"]},
        key=os.environ["AWS_ACCESS_KEY_ID"],
        secret=os.environ["AWS_SECRET_ACCESS_KEY"],
        token=os.environ.get("AWS_SESSION_TOKEN"),
    )


def print_context(step: str) -> None:
    """Header printed by every script, so each terminal screenshot shows namespace + date."""
    now = datetime.now(timezone.utc).astimezone()
    print("=" * 70)
    print(f"step      : {step}")
    print(f"date      : {now:%Y-%m-%d %H:%M:%S %Z}")
    print(f"namespace : {os.environ.get('KUBERNETES_NAMESPACE', 'unknown')}")
    print(f"host      : {socket.gethostname()}")
    print(f"bucket    : s3://{PREFIX}/")
    print("=" * 70)
