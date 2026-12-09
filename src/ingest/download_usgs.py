"""Bronze: download the USGS earthquake catalogue and store it on S3 exactly as received.

Source : USGS FDSN Event Web Service (public domain)
Query  : every event with magnitude >= 4.5 between 2023-01-01 and 2025-01-01 (UTC)
Output : s3://<bucket>/bigdata_project/raw/earthquakes_2023_2024_m4.5.csv
         s3://<bucket>/bigdata_project/raw/_metadata.json
Rerun  : safe, the files are overwritten.
"""
import json
import sys
import time
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parents[1]))
from s3_utils import RAW, get_fs, print_context  # noqa: E402

API = "https://earthquake.usgs.gov/fdsnws/event/1"
PARAMS = {
    "starttime": "2023-01-01",
    "endtime": "2025-01-01",
    "minmagnitude": "4.5",
    "orderby": "time-asc",
}
RAW_FILE = f"{RAW}/earthquakes_2023_2024_m4.5.csv"
META_FILE = f"{RAW}/_metadata.json"
MIN_SIZE, MAX_SIZE = 1_000_000, 5_000_000  # project constraint: 1 to 5 MB of raw data


def fetch(endpoint: str, **extra) -> bytes:
    url = f"{API}/{endpoint}?" + urllib.parse.urlencode({**PARAMS, **extra})
    req = urllib.request.Request(url, headers={"User-Agent": "bigdata-student-project"})
    with urllib.request.urlopen(req, timeout=120) as resp:
        return resp.read()


def main() -> None:
    print_context("ingest (bronze)")
    url = f"{API}/query?" + urllib.parse.urlencode({**PARAMS, "format": "csv"})
    print(f"GET {url}")

    t0 = time.perf_counter()
    data = fetch("query", format="csv")
    elapsed = time.perf_counter() - t0
    expected = int(fetch("count"))  # official count from the API, used as a cross-check

    rows = data.count(b"\n") - 1  # minus header line
    size = len(data)
    print(f"downloaded {size:,} bytes, {rows:,} rows in {elapsed:.1f}s (API count: {expected:,})")
    if rows != expected:
        sys.exit(f"ERROR: {rows} rows downloaded but the API announces {expected}")
    if not MIN_SIZE <= size <= MAX_SIZE:
        sys.exit(f"ERROR: raw size {size:,} B is outside the 1-5 MB limit")

    fs = get_fs()
    with fs.open(RAW_FILE, "wb") as f:
        f.write(data)
    metadata = {
        "source": "USGS Earthquake Hazards Program - FDSN Event Web Service",
        "license": "Public domain (U.S. Government work)",
        "url": url,
        "downloaded_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "size_bytes": size,
        "rows": rows,
        "api_count": expected,
    }
    with fs.open(META_FILE, "w") as f:
        json.dump(metadata, f, indent=2)

    print(f"written s3://{RAW_FILE}")
    print(f"written s3://{META_FILE}")
    for info in fs.ls(RAW, detail=True):
        print(f"  {info['size']:>10,} B  {info['name']}")


if __name__ == "__main__":
    main()
