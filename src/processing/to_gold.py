"""Gold: aggregates that answer the research question (Gutenberg-Richter b-value, regions, depth).

Input  : s3://<bucket>/bigdata_project/processed/earthquakes.parquet   (silver)
Output : s3://<bucket>/bigdata_project/final/magnitude_frequency.parquet
         s3://<bucket>/bigdata_project/final/region_ranking.parquet
         s3://<bucket>/bigdata_project/final/depth_profile.parquet
         s3://<bucket>/bigdata_project/final/b_value.json
Rerun  : safe, reads silver and overwrites gold.

b-value method
  * Magnitude of completeness Mc: maximum curvature (most frequent 0.1 bin) + 0.2,
    the usual correction (Woessner & Wiemer 2005). Mc is never below the 4.5 threshold.
  * b (main estimate): Aki-Utsu maximum likelihood, b = log10(e) / (mean(M) - (Mc - dM/2)),
    uncertainty from Shi & Bolt (1982).
  * b (cross-check): least squares on log10 N(>=M) for the bins M >= Mc with N >= 10.
  * Computed on every event and on the Mw-only subset, because mb saturates and mixing
    magnitude scales biases b.
"""
import json
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.append(str(Path(__file__).resolve().parents[1]))
from s3_utils import FINAL, PROCESSED, get_fs, print_context  # noqa: E402

SILVER_FILE = f"{PROCESSED}/earthquakes.parquet"
MAGFREQ_FILE = f"{FINAL}/magnitude_frequency.parquet"
REGION_FILE = f"{FINAL}/region_ranking.parquet"
DEPTH_FILE = f"{FINAL}/depth_profile.parquet"
BVALUE_FILE = f"{FINAL}/b_value.json"

DM = 0.1  # magnitude bin width
THRESHOLD = 4.5  # catalogue lower limit
B_REFERENCE = 1.0  # expected b-value for tectonic seismicity
MIN_BIN_COUNT_LSQ = 10  # bins with fewer events are too noisy for the least-squares fit


def completeness(mag_bin: pd.Series) -> float:
    """Maximum-curvature Mc + 0.2, never below the catalogue threshold."""
    mode = float(mag_bin.value_counts().idxmax())
    return round(max(THRESHOLD, mode + 0.2), 1)


def b_value(mag_bin: pd.Series) -> dict:
    mc = completeness(mag_bin)
    m = mag_bin[mag_bin >= mc - 1e-9].to_numpy()
    n = len(m)
    mean = m.mean()
    b = np.log10(np.e) / (mean - (mc - DM / 2))
    sigma = 2.3 * b**2 * np.sqrt(((m - mean) ** 2).sum() / (n * (n - 1)))
    a = np.log10(n) + b * mc  # log10 N(>=M) = a - b M

    # least-squares cross-check on the cumulative curve
    bins = np.round(np.arange(mc, m.max() + DM / 2, DM), 1)
    cum = np.array([(m >= x - 1e-9).sum() for x in bins])
    keep = cum >= MIN_BIN_COUNT_LSQ
    slope, intercept = np.polyfit(bins[keep], np.log10(cum[keep]), 1)
    pred = intercept + slope * bins[keep]
    obs = np.log10(cum[keep])
    r2 = 1 - ((obs - pred) ** 2).sum() / ((obs - obs.mean()) ** 2).sum()

    return {
        "n_events_used": int(n),
        "mc": mc,
        "b_mle": round(float(b), 3),
        "b_mle_sigma": round(float(sigma), 3),
        "a_mle": round(float(a), 3),
        "b_lsq": round(float(-slope), 3),
        "r2_lsq": round(float(r2), 4),
        "lsq_bins": f"{bins[keep][0]:.1f}-{bins[keep][-1]:.1f}",
        "b_minus_reference": round(float(b - B_REFERENCE), 3),
        "within_2_sigma_of_1": bool(abs(b - B_REFERENCE) <= 2 * sigma),
    }


def magnitude_frequency(df: pd.DataFrame, fit: dict) -> pd.DataFrame:
    """One row per 0.1 bin: non-cumulative and cumulative counts + the fitted G-R line."""
    counts = df.groupby("mag_bin").size()
    full = np.round(np.arange(counts.index.min(), counts.index.max() + DM / 2, DM), 1)
    counts = counts.reindex(full, fill_value=0)
    out = pd.DataFrame({"mag_bin": full, "n_events": counts.to_numpy()})
    out["n_cumulative"] = out["n_events"][::-1].cumsum()[::-1]
    out["log10_n_cumulative"] = np.log10(out["n_cumulative"])
    out["log10_n_gr_fit"] = fit["a_mle"] - fit["b_mle"] * out["mag_bin"]
    out["above_mc"] = out["mag_bin"] >= fit["mc"] - 1e-9
    return out


def region_ranking(df: pd.DataFrame) -> pd.DataFrame:
    g = df.groupby("region", observed=True)
    out = pd.DataFrame({
        "n_events": g.size(),
        "n_m6_plus": g["mag"].apply(lambda s: int((s >= 6).sum())),
        "max_mag": g["mag"].max(),
        "mean_mag": g["mag"].mean().round(2),
        "median_depth_km": g["depth_km"].median().round(1),
        "has_country": g["has_country"].first(),
    }).sort_values(["n_events", "max_mag"], ascending=False).reset_index()
    out["share_pct"] = (100 * out["n_events"] / len(df)).round(2)
    out.insert(0, "rank", np.arange(1, len(out) + 1))
    return out


def depth_profile(df: pd.DataFrame) -> pd.DataFrame:
    g = df.groupby("depth_class", observed=True)
    out = pd.DataFrame({
        "n_events": g.size(),
        "n_depth_fixed_10km": g["depth_fixed"].sum(),
        "mean_mag": g["mag"].mean().round(2),
        "n_m6_plus": g["mag"].apply(lambda s: int((s >= 6).sum())),
    }).reset_index()
    out["share_pct"] = (100 * out["n_events"] / len(df)).round(2)
    out["depth_class"] = out["depth_class"].astype(str)
    return out


def main() -> None:
    print_context("processing silver -> gold (pandas)")
    fs = get_fs()
    t0 = time.perf_counter()
    with fs.open(SILVER_FILE, "rb") as f:
        df = pd.read_parquet(f)
    t_read = time.perf_counter() - t0
    print(f"read {len(df):,} rows x {df.shape[1]} cols from s3://{SILVER_FILE}")

    t1 = time.perf_counter()
    fits = {
        "all events": b_value(df["mag_bin"]),
        "Mw only": b_value(df.loc[df["mag_scale"] == "Mw", "mag_bin"]),
    }
    magfreq = magnitude_frequency(df, fits["all events"])
    regions = region_ranking(df)
    depth = depth_profile(df)
    t_compute = time.perf_counter() - t1

    t2 = time.perf_counter()
    for table, path in ((magfreq, MAGFREQ_FILE), (regions, REGION_FILE), (depth, DEPTH_FILE)):
        with fs.open(path, "wb") as f:
            table.to_parquet(f, index=False)
    t_write = time.perf_counter() - t2
    total = time.perf_counter() - t0

    result = {
        "input_rows": len(df),
        "period": f"{df['time_utc'].min():%Y-%m-%d} -> {df['time_utc'].max():%Y-%m-%d}",
        "b_reference": B_REFERENCE,
        "gutenberg_richter": fits,
        "top10_regions": regions.head(10)[["rank", "region", "n_events", "share_pct"]]
        .to_dict(orient="records"),
        "timing_s": {"read": round(t_read, 3), "compute": round(t_compute, 3),
                     "write": round(t_write, 3), "total": round(total, 3)},
    }
    with fs.open(BVALUE_FILE, "w") as f:
        json.dump(result, f, indent=2, ensure_ascii=False)

    print("Gutenberg-Richter fit (log10 N(>=M) = a - b M):")
    for name, r in fits.items():
        print(f"  {name:<10} n={r['n_events_used']:>6,}  Mc={r['mc']:.1f}  "
              f"b_MLE={r['b_mle']:.3f} ± {r['b_mle_sigma']:.3f}  b_LSQ={r['b_lsq']:.3f} "
              f"(R²={r['r2_lsq']:.3f})  |b-1|<=2σ: {r['within_2_sigma_of_1']}")
    print("top 10 regions:")
    for r in result["top10_regions"]:
        print(f"  {r['rank']:>2}. {r['region']:<28} {r['n_events']:>5,}  ({r['share_pct']:.1f} %)")
    print("depth profile:")
    for r in depth.itertuples():
        print(f"  {r.depth_class:<26} {r.n_events:>6,}  ({r.share_pct:.1f} %)  "
              f"mean M {r.mean_mag:.2f}")
    print(f"{len(df):,} rows in -> {len(magfreq)} magnitude bins, {len(regions)} regions, "
          f"{len(depth)} depth classes")
    print(f"timing: read {t_read:.2f}s, compute {t_compute:.2f}s, write {t_write:.2f}s, "
          f"total {total:.2f}s")
    for path in (MAGFREQ_FILE, REGION_FILE, DEPTH_FILE, BVALUE_FILE):
        print(f"written s3://{path}")


if __name__ == "__main__":
    main()
