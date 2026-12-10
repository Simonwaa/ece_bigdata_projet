# Evidence

Screenshots numbered `NN_description.png`. **Each one shows the Onyxia namespace AND the date and time** in the script header (01-05: `user-s-duparc-ece`, run by the first team member; 06-11: `user-d-tiakookassie-ece`, full pipeline rerun by the second team member).

| File | Content |
|---|---|
| `01_s3_raw.png` | S3 listing of `raw/` (bronze): raw CSV 2,649,975 B + `_metadata.json` |
| `02_s3_processed.png` | S3 listing of `processed/` (silver): `earthquakes.parquet` + `quality_report.json` |
| `03_ingest_bronze.png` | Execution trace of `src/ingest/download_usgs.py` (14,048 rows, API count check) |
| `04_processing_silver.png` | Execution trace of `src/processing/to_silver.py` (quality report, 14,048 → 14,040 rows) |
| `05_s3_ui_raw.png` | Onyxia "Stockage de données" UI, bucket `user-s-duparc-ece`, prefix `bigdata_project/raw/` |
| `06_ingest_bronze_dtiako.png` | Bronze rerun in bucket `user-d-tiakookassie-ece` (14,048 rows = API count, 2,649,975 B) |
| `07_processing_silver_dtiako.png` | Silver rerun: same quality counts, 14,048 → 14,040 rows |
| `08_processing_gold.png` | Execution trace of `src/processing/to_gold.py`: b-value all events 1.138 ± 0.013, Mw only 0.982 ± 0.027, top-10 regions, depth profile |
| `09_verification.png` | Independent check `src/verification/check_gold.py`: DuckDB on bronze + USGS count API, 5/5 checks passed |
| `10_s3_final.png` | S3 listing of `final/` (gold): 3 Parquet tables + `b_value.json` + `verification_report.json` |
| `11_s3_ui_final.png` | Onyxia "Stockage de données" UI, bucket `user-d-tiakookassie-ece`, prefix `bigdata_project/final/` (5 gold files, modified today 18:05 local time) |
