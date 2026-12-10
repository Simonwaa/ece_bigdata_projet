# Big Data project – Worldwide earthquakes 2023-2024 and the Gutenberg-Richter law

## Authors

- DUPARC Simon — bronze and silver layers (bucket `user-s-duparc-ece`)
- TIAKO OKASSIE Dorline — gold layer and independent verification (bucket `user-d-tiakookassie-ece`)

## Prerequisites

- An Onyxia account with S3 access (namespace `user-<onyxia-id>`, bucket `user-<onyxia-id>`)
- An Onyxia **vscode-python** (or vscode-pyspark) service, 1 CPU / 1 Gi is enough, which injects the S3 credentials (`AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, `AWS_SESSION_TOKEN`, `AWS_S3_ENDPOINT`)
- Python 3.10+ and `pip install -r requirements.txt` (pandas, pyarrow, s3fs, numpy, duckdb)
- Internet access to `earthquake.usgs.gov` (bronze download and verification)
- `export S3_BUCKET=user-<onyxia-id>` (default: `user-s-duparc-ece`)

## Dataset

| Field | Value |
|---|---|
| Name | USGS earthquake catalogue (ComCat), events M ≥ 4.5, 2023-01-01 → 2025-01-01 |
| URL | <https://earthquake.usgs.gov/fdsnws/event/1/query?starttime=2023-01-01&endtime=2025-01-01&minmagnitude=4.5&orderby=time-asc&format=csv> |
| License | Public domain (U.S. Government work, USGS) |
| Download date | 2026-12-09 (`user-s-duparc-ece`) and 2026-12-10 (`user-d-tiakookassie-ece`), same 14,048 rows; exact timestamp in `raw/_metadata.json` |
| Size (raw) | 2.65 MB, 14,048 rows × 22 columns (CSV) |

## Problem statement

Do the M ≥ 4.5 earthquakes of 2023-2024 follow the Gutenberg-Richter law with a b-value close to 1? We measure the number of earthquakes per 0.1 magnitude bin, then their distribution by country/region and depth. Expected verifiable result: the fitted b-value compared with the reference value (~1) and the ranking of the most active regions.

## S3 paths

| Layer | Data | Path |
|---|---|---|
Buckets: `user-d-tiakookassie-ece` (complete pipeline, reference for the results) and `user-s-duparc-ece` (bronze + silver, identical row counts). Same prefixes in both.

| Layer | Data | Path |
|---|---|---|
| Bronze | `earthquakes_2023_2024_m4.5.csv` + `_metadata.json` | `s3://user-d-tiakookassie-ece/bigdata_project/raw/` |
| Silver | `earthquakes.parquet` + `quality_report.json` | `s3://user-d-tiakookassie-ece/bigdata_project/processed/` |
| Gold | `magnitude_frequency`, `region_ranking`, `depth_profile` (Parquet), `b_value.json`, `verification_report.json` | `s3://user-d-tiakookassie-ece/bigdata_project/final/` |

## Reproduction

```bash
# 0. In an Onyxia vscode-python service
git clone https://github.com/Simonwaa/ece_bigdata_projet.git && cd ece_bigdata_projet
pip install -r requirements.txt
export S3_BUCKET=user-<onyxia-id>
python src/list_s3.py            # checks S3 access (empty listing on a fresh bucket)

# 1. Bronze: download from the USGS API, check row count and size, upload to S3 raw/
python src/ingest/download_usgs.py

# 2. Silver: clean and type, write Parquet + quality report to S3 processed/
python src/processing/to_silver.py

# 3. Gold: Gutenberg-Richter b-value, region ranking, depth profile -> S3 final/
python src/processing/to_gold.py

# 4. Independent check: DuckDB SQL on the bronze CSV + USGS count API (exit 1 if a check fails)
python src/verification/check_gold.py

# Listing of each layer (evidence screenshots)
python src/list_s3.py raw && python src/list_s3.py processed && python src/list_s3.py final
```

**Restart:** every step reads its input from S3 and overwrites its output, so any step can be rerun on its own (e.g. only `to_gold.py` + `check_gold.py`). The silver schema and cleaning rules are in `docs/silver_schema.md`.

**`InvalidAccessKeyId` error:** the S3 session token injected at service start has expired (it lasts about 12 h). Either start a new service, or in Onyxia open *Stockage de données* → ⚙ next to the profile → *Renouveler les jetons*, then in the same terminal `export AWS_ACCESS_KEY_ID=... AWS_SECRET_ACCESS_KEY=... AWS_SESSION_TOKEN=...` and `export AWS_S3_ENDPOINT=<endpoint without https://>`. Never commit these values.

## Repository layout

```text
├── README.md
├── docs/       # silver schema
├── evidence/   # numbered screenshots 01_..., 02_... (Onyxia ID and date visible)
├── src/        # ingest/ (bronze), processing/ (silver, gold), verification/
└── k8s/        # Kubernetes manifests, if applicable
```
