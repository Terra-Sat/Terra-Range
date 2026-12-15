# Data handling

This repository keeps raw, immutable inputs separate from generated products.

## Rules

- Store raw data in `data/raw/` with one folder per source and acquisition date.
- Never edit or overwrite raw files in place.
- Record checksums and provenance in the associated source manifest.
- Processed outputs belong in `data/processed/` with a `manifest.json` containing run metadata, methodology version, source IDs, and row counts.
- `data/demo/` is for example data and smoke tests only.

## Land-cover data

Dynamic World annual labels are reduced to per-class pixel counts and
percentages for each ward before they are stored in the application database.
The dashboard's **Historical land cover** controls map a selected class's share
by ward. The database stores these summaries, not the 10 m source rasters. Keep
downloaded source rasters in the appropriate immutable raw-data location and
record their provenance; do not commit them to the repository.
