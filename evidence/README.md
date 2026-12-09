# Evidence

Screenshots numbered `NN_description.png`. **Each one shows the Onyxia namespace `user-s-duparc-ece` AND the date and time** (script header + Windows clock).

| File | Content |
|---|---|
| `01_s3_raw.png` | S3 listing of `raw/` (bronze): raw CSV 2,649,975 B + `_metadata.json` |
| `02_s3_processed.png` | S3 listing of `processed/` (silver): `earthquakes.parquet` + `quality_report.json` |
| `03_ingest_bronze.png` | Execution trace of `src/ingest/download_usgs.py` (14,048 rows, API count check) |
| `04_processing_silver.png` | Execution trace of `src/processing/to_silver.py` (quality report, 14,048 → 14,040 rows) |
| `05_s3_ui_raw.png` | Onyxia "Stockage de données" UI, bucket `user-s-duparc-ece`, prefix `bigdata_project/raw/` |

To do:

- [ ] gold / final layer execution trace and S3 listing
- [ ] independent check of at least one result
