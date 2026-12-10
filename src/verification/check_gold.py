"""Independent verification of the gold results.

Two checks that do NOT reuse the pandas pipeline:
  1. Recompute from the BRONZE CSV with DuckDB SQL (other engine, other code, skips silver):
     event count, top-10 regions and the Aki-Utsu b-value, then compare with gold.
  2. Ask the USGS API itself (external source) how many earthquakes M >= 6 and M >= 7
     happened in the period, and compare with the gold cumulative counts.

Input  : s3://<bucket>/bigdata_project/raw/earthquakes_2023_2024_m4.5.csv
         s3://<bucket>/bigdata_project/final/{b_value.json, region_ranking.parquet,
                                               magnitude_frequency.parquet}
Output : s3://<bucket>/bigdata_project/final/verification_report.json
Exit   : code 1 if a check fails.
"""
import json
import sys
import tempfile
import time
import urllib.parse
import urllib.request
from pathlib import Path

import duckdb
import pandas as pd

sys.path.append(str(Path(__file__).resolve().parents[1]))
from s3_utils import FINAL, RAW, get_fs, print_context  # noqa: E402

RAW_FILE = f"{RAW}/earthquakes_2023_2024_m4.5.csv"
REPORT_FILE = f"{FINAL}/verification_report.json"
USGS_COUNT = "https://earthquake.usgs.gov/fdsnws/event/1/count"
PERIOD = {"starttime": "2023-01-01", "endtime": "2025-01-01", "eventtype": "earthquake"}
B_TOLERANCE = 0.005

SQL_CLEAN = """
CREATE TABLE eq AS
WITH dedup AS (
    SELECT *, row_number() OVER (PARTITION BY id ORDER BY updated DESC) AS rn
    FROM read_csv_auto(?, header = true)
)
SELECT id, mag, round(mag, 1) AS mag_bin,
       regexp_replace(trim(CASE WHEN place LIKE '%,%'
                                THEN regexp_extract(place, ',([^,]*)$', 1)
                                ELSE place END), '\\s+region$', '') AS region
FROM dedup
WHERE rn = 1 AND type = 'earthquake' AND mag >= 4.5
  AND time IS NOT NULL AND latitude BETWEEN -90 AND 90 AND longitude BETWEEN -180 AND 180
  AND depth IS NOT NULL
"""

SQL_B = """
SELECT count(*) AS n,
       log10(exp(1)) / (avg(mag_bin) - (? - 0.05)) AS b
FROM eq WHERE mag_bin >= ? - 1e-9
"""


def usgs_count(minmag: float) -> int:
    url = f"{USGS_COUNT}?" + urllib.parse.urlencode({**PERIOD, "minmagnitude": minmag})
    req = urllib.request.Request(url, headers={"User-Agent": "bigdata-student-project"})
    with urllib.request.urlopen(req, timeout=60) as resp:
        return int(resp.read())


def main() -> None:
    print_context("independent verification of gold (DuckDB on bronze + USGS API)")
    fs = get_fs()
    with fs.open(f"{FINAL}/b_value.json") as f:
        gold = json.load(f)
    with fs.open(f"{FINAL}/region_ranking.parquet", "rb") as f:
        gold_regions = pd.read_parquet(f)
    with fs.open(f"{FINAL}/magnitude_frequency.parquet", "rb") as f:
        gold_mf = pd.read_parquet(f)

    checks = []

    def check(name: str, gold_value, independent_value, ok: bool) -> None:
        checks.append({"check": name, "gold": gold_value, "independent": independent_value,
                       "ok": bool(ok)})
        print(f"  [{'OK ' if ok else 'FAIL'}] {name:<42} gold={gold_value}  "
              f"independent={independent_value}")

    # 1. DuckDB recomputation from bronze -------------------------------------------------
    with tempfile.TemporaryDirectory() as tmp:
        local = f"{tmp}/raw.csv"
        fs.get(RAW_FILE, local)
        t0 = time.perf_counter()
        con = duckdb.connect()
        con.execute(SQL_CLEAN, [local])
        n = con.execute("SELECT count(*) FROM eq").fetchone()[0]
        top = con.execute("SELECT region, count(*) AS n FROM eq GROUP BY region "
                          "ORDER BY n DESC, max(mag) DESC LIMIT 10").fetchdf()
        mc = gold["gutenberg_richter"]["all events"]["mc"]
        n_b, b = con.execute(SQL_B, [mc, mc]).fetchone()
        t_duck = time.perf_counter() - t0

    print(f"DuckDB on bronze CSV ({t_duck:.2f}s):")
    check("number of earthquakes", gold["input_rows"], int(n), gold["input_rows"] == n)
    g_top = gold_regions.head(10)[["region", "n_events"]].values.tolist()
    d_top = top.values.tolist()
    check("top-10 regions (name, count)", g_top[:3], d_top[:3],
          [(r, int(c)) for r, c in g_top] == [(r, int(c)) for r, c in d_top])
    g_b = gold["gutenberg_richter"]["all events"]["b_mle"]
    check(f"b-value MLE (Mc={mc})", g_b, round(b, 3), abs(g_b - b) <= B_TOLERANCE)

    # 2. External source: USGS count API -----------------------------------------------------
    print("USGS count API (external source):")
    for m in (6.0, 7.0):
        gold_n = int(gold_mf.loc[(gold_mf["mag_bin"] - m).abs() < 1e-9, "n_cumulative"].iloc[0])
        api_n = usgs_count(m)
        # small gaps are possible: mag_bin rounds 5.95-5.99 up to 6.0, and USGS updates events
        check(f"earthquakes M >= {m:.0f} (cumulative)", gold_n, api_n,
              abs(gold_n - api_n) <= max(2, 0.02 * api_n))

    report = {"checks": checks, "all_ok": all(c["ok"] for c in checks),
              "duckdb_time_s": round(t_duck, 3)}
    with fs.open(REPORT_FILE, "w") as f:
        json.dump(report, f, indent=2, ensure_ascii=False, default=str)
    print(f"{sum(c['ok'] for c in checks)}/{len(checks)} checks passed")
    print(f"written s3://{REPORT_FILE}")
    if not report["all_ok"]:
        sys.exit(1)


if __name__ == "__main__":
    main()
