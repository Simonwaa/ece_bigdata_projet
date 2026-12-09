"""Silver: clean and type the raw USGS file (one row per earthquake, no aggregation).

Input  : s3://<bucket>/bigdata_project/raw/earthquakes_2023_2024_m4.5.csv
Output : s3://<bucket>/bigdata_project/processed/earthquakes.parquet
         s3://<bucket>/bigdata_project/processed/quality_report.json
Rerun  : safe, reads bronze and overwrites silver.
Schema : see docs/silver_schema.md
"""
import json
import sys
import time
from pathlib import Path

import pandas as pd

sys.path.append(str(Path(__file__).resolve().parents[1]))
from s3_utils import PROCESSED, RAW, get_fs, print_context  # noqa: E402

RAW_FILE = f"{RAW}/earthquakes_2023_2024_m4.5.csv"
SILVER_FILE = f"{PROCESSED}/earthquakes.parquet"
REPORT_FILE = f"{PROCESSED}/quality_report.json"

USGS_DEFAULT_DEPTH_KM = 10.0  # depth fixed by USGS when it cannot be computed

US_STATES = {
    "AL", "AK", "AZ", "AR", "CA", "CO", "CT", "DE", "FL", "GA", "HI", "ID", "IL", "IN", "IA",
    "KS", "KY", "LA", "ME", "MD", "MA", "MI", "MN", "MS", "MO", "MT", "NE", "NV", "NH", "NJ",
    "NM", "NY", "NC", "ND", "OH", "OK", "OR", "PA", "RI", "SC", "SD", "TN", "TX", "UT", "VT",
    "VA", "WA", "WV", "WI", "WY", "Alabama", "Alaska", "Arizona", "Arkansas", "California",
    "Colorado", "Connecticut", "Delaware", "Florida", "Georgia", "Hawaii", "Idaho", "Illinois",
    "Indiana", "Iowa", "Kansas", "Kentucky", "Louisiana", "Maine", "Maryland", "Massachusetts",
    "Michigan", "Minnesota", "Mississippi", "Missouri", "Montana", "Nebraska", "Nevada",
    "New Hampshire", "New Jersey", "New Mexico", "New York", "North Carolina", "North Dakota",
    "Ohio", "Oklahoma", "Oregon", "Pennsylvania", "Rhode Island", "South Carolina",
    "South Dakota", "Tennessee", "Texas", "Utah", "Vermont", "Virginia", "Washington",
    "West Virginia", "Wisconsin", "Wyoming",
}


def magnitude_scale(mag_type: pd.Series) -> pd.Series:
    """Group the ~10 USGS magnitude types into 3 families (they are not the same scale)."""
    t = mag_type.str.lower()
    return pd.Series(
        pd.Categorical(
            t.map(lambda x: "Mw" if x.startswith("mw") else "mb" if x == "mb" else "other"),
            categories=["Mw", "mb", "other"],
        ),
        index=mag_type.index,
    )


def region_and_country(place: pd.Series) -> pd.DataFrame:
    """'23 km ESE of Manay, Philippines' -> region 'Philippines'.
    Places without a comma ('Scotia Sea', 'Fiji region') have no country: region = place."""
    has_country = place.str.contains(",", regex=False)
    region = place.where(~has_country, place.str.rsplit(",", n=1).str[-1]).str.strip()
    region = region.str.replace(r"\s+region$", "", regex=True)  # 'Japan region' -> 'Japan'
    country = region.where(has_country)
    country = country.where(~country.isin(US_STATES), "United States")
    return pd.DataFrame({"region": region, "country": country, "has_country": has_country})


def main() -> None:
    print_context("processing bronze -> silver (pandas)")
    fs = get_fs()
    t0 = time.perf_counter()

    with fs.open(RAW_FILE, "rb") as f:
        raw = pd.read_csv(f)
    t_read = time.perf_counter() - t0
    print(f"read {len(raw):,} rows x {raw.shape[1]} cols from s3://{RAW_FILE}")

    report = {"input_rows": len(raw), "dropped": {}, "flagged": {}, "fixed": {}}
    df = raw

    def drop(mask: pd.Series, reason: str) -> None:
        nonlocal df
        n = int(mask.sum())
        report["dropped"][reason] = n
        print(f"  drop  {n:>6,}  {reason}")
        df = df[~mask]

    # 1. Rows that cannot be used -------------------------------------------------------
    drop(df["id"].duplicated(), "duplicate event id")
    drop(df["type"] != "earthquake", "not an earthquake (type = " +
         ", ".join(sorted(df.loc[df["type"] != "earthquake", "type"].unique())) + ")")
    drop(df[["time", "latitude", "longitude", "depth", "mag"]].isna().any(axis=1),
         "missing time / position / depth / magnitude")
    drop(~df["latitude"].between(-90, 90) | ~df["longitude"].between(-180, 180),
         "coordinates out of range")
    drop(df["mag"] < 4.5, "magnitude below the 4.5 threshold")

    # 2. Typing and normalisation -------------------------------------------------------
    df = df.copy()
    df["time"] = pd.to_datetime(df["time"], utc=True, format="ISO8601")
    df["updated"] = pd.to_datetime(df["updated"], utc=True, format="ISO8601")

    over_precise = int((df["mag"].round(1) != df["mag"]).sum())
    df["mag_bin"] = (df["mag"] * 10).round().astype(int) / 10  # 0.1 bins for Gutenberg-Richter
    report["fixed"]["magnitude with more than 1 decimal (rounded in mag_bin)"] = over_precise

    df["mag_scale"] = magnitude_scale(df["magType"])
    report["flagged"]["magnitude types (heterogeneous scales)"] = (
        df["magType"].value_counts().to_dict())

    geo = region_and_country(df["place"])
    df = pd.concat([df, geo], axis=1)
    report["fixed"]["'X region' merged with 'X' (e.g. 'Japan region')"] = int(
        df["place"].str.contains(r"\bregion$", regex=True).sum())
    report["fixed"]["US state mapped to country 'United States'"] = int(
        (df["country"] == "United States").sum())
    report["flagged"]["no country in place (ocean / ridge / remote region)"] = int(
        (~df["has_country"]).sum())

    df["depth_fixed"] = df["depth"] == USGS_DEFAULT_DEPTH_KM
    report["flagged"]["depth fixed at 10 km by USGS (not measured)"] = int(df["depth_fixed"].sum())
    df["depth_class"] = pd.cut(df["depth"], bins=[-float("inf"), 70, 300, float("inf")],
                               labels=["shallow (<70 km)", "intermediate (70-300 km)",
                                       "deep (>300 km)"])

    for col in ["nst", "gap", "dmin", "rms", "horizontalError", "depthError", "magError", "magNst"]:
        n = int(df[col].isna().sum())
        if n:
            report["flagged"][f"missing {col} (kept, not used)"] = n

    # 3. Final silver schema ------------------------------------------------------------
    silver = pd.DataFrame({
        "event_id": df["id"].astype("string"),
        "time_utc": df["time"],
        "year": df["time"].dt.year.astype("int16"),
        "month": df["time"].dt.month.astype("int8"),
        "latitude": df["latitude"].astype("float64"),
        "longitude": df["longitude"].astype("float64"),
        "depth_km": df["depth"].astype("float64"),
        "depth_fixed": df["depth_fixed"],
        "depth_class": df["depth_class"],
        "mag": df["mag"].astype("float64"),
        "mag_bin": df["mag_bin"].astype("float64"),
        "mag_type": df["magType"].astype("string"),
        "mag_scale": df["mag_scale"],
        "mag_error": df["magError"].astype("float64"),
        "place": df["place"].astype("string"),
        "region": df["region"].astype("string"),
        "country": df["country"].astype("string"),
        "has_country": df["has_country"],
        "network": df["net"].astype("string"),
        "status": df["status"].astype("string"),
        "updated_utc": df["updated"],
    }).sort_values("time_utc").reset_index(drop=True)

    report["output_rows"] = len(silver)
    report["output_columns"] = list(silver.columns)

    t1 = time.perf_counter()
    with fs.open(SILVER_FILE, "wb") as f:
        silver.to_parquet(f, index=False)
    with fs.open(REPORT_FILE, "w") as f:
        json.dump(report, f, indent=2, ensure_ascii=False)
    t_write = time.perf_counter() - t1
    total = time.perf_counter() - t0
    report["timing_s"] = {"read": round(t_read, 3), "write": round(t_write, 3),
                          "total": round(total, 3)}
    with fs.open(REPORT_FILE, "w") as f:
        json.dump(report, f, indent=2, ensure_ascii=False)

    print("quality fixes / flags:")
    for section in ("fixed", "flagged"):
        for reason, n in report[section].items():
            if isinstance(n, int):
                print(f"  {section:<7} {n:>6,}  {reason}")
    print(f"{report['input_rows']:,} rows in -> {len(silver):,} rows out, "
          f"{silver.shape[1]} columns")
    print(f"timing: read {t_read:.2f}s, write {t_write:.2f}s, total {total:.2f}s")
    print(f"written s3://{SILVER_FILE}")
    print(f"written s3://{REPORT_FILE}")


if __name__ == "__main__":
    main()
