# Raw data

This directory is reserved for immutable source data. Each source should have its own subfolder and accompanying provenance notes.

For land cover, retain original downloaded GeoTIFFs here with their source,
year, resolution and licence details. Dynamic World processing can run directly
through Earth Engine; it stores annual class counts and percentages by ward in
the database rather than copying source rasters into the dashboard or repo.
