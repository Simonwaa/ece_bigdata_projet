# Silver schema: `processed/earthquakes.parquet`

One row per earthquake (M >= 4.5, 2023-2024), cleaned and typed, no aggregation.
Produced by `src/processing/to_silver.py`; quality counts in `processed/quality_report.json`.

| Column | Type | Description |
|---|---|---|
| `event_id` | string | USGS event id (unique) |
| `time_utc` | timestamp (UTC) | origin time |
| `year`, `month` | int | derived from `time_utc` |
| `latitude`, `longitude` | float | epicentre, degrees |
| `depth_km` | float | hypocentre depth, km |
| `depth_fixed` | bool | `True` when depth = 10 km, the default USGS value when depth is not measured |
| `depth_class` | category | `shallow (<70 km)`, `intermediate (70-300 km)`, `deep (>300 km)` |
| `mag` | float | magnitude as published |
| `mag_bin` | float | magnitude rounded to 0.1 (bins for Gutenberg-Richter) |
| `mag_type` | string | USGS magnitude type (`mb`, `mww`, `mwr`, `ml`...) |
| `mag_scale` | category | family of `mag_type`: `Mw`, `mb`, `other` |
| `mag_error` | float | magnitude uncertainty (nullable) |
| `place` | string | USGS place description |
| `region` | string | country / region taken from `place` (`'Japan region'` merged into `'Japan'`) |
| `country` | string | country, US states mapped to `United States`; null when `place` has none (oceans, ridges) |
| `has_country` | bool | `place` contains a country |
| `network` | string | contributing network (`us`, `ak`...) |
| `status` | string | `reviewed` / `automatic` |
| `updated_utc` | timestamp (UTC) | last update of the event at USGS |

## Cleaning rules

| Rule | Action |
|---|---|
| duplicate `id` | dropped |
| `type` other than `earthquake` (e.g. `volcanic eruption`) | dropped |
| missing time / position / depth / magnitude | dropped |
| coordinates out of range, magnitude < 4.5 | dropped |
| magnitude with more than 1 decimal | kept, rounded in `mag_bin` |
| `'X region'` vs `'X'` | merged in `region` |
| depth fixed at 10 km | kept, flagged in `depth_fixed` |
| missing `nst`, `gap`, `dmin`, `magError`... | kept (not used by the analysis) |
