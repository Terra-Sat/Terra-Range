"""Summarize annual ESA CCI GeoTIFFs by ward without storing the rasters."""
import json
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from apps.geography.landcover import (
    FIRST_YEAR,
    LAST_YEAR,
    METHODOLOGY_VERSION,
    PRODUCT,
    parse_histograms,
)
from apps.geography.models import IngestRun, LandCoverShare
from apps.geography.update_gee import ward_geoms


def read_year_rows(path, geoms, band=1):
    """Read only ward windows from a source GeoTIFF and return class-share rows."""
    import numpy as np
    import rasterio
    from rasterio.errors import WindowError
    from rasterio.features import geometry_mask, geometry_window
    from rasterio.warp import transform_geom

    features = []
    with rasterio.open(path) as src:
        if src.crs is None:
            raise CommandError(f"{path} has no CRS; expected a georeferenced land-cover raster.")
        if band < 1 or band > src.count:
            raise CommandError(f"{path} has no band {band}.")
        for code, geometry_json in geoms:
            geometry = json.loads(geometry_json)
            source_geometry = transform_geom("EPSG:4326", src.crs, geometry)
            try:
                window = geometry_window(src, [source_geometry])
            except WindowError:
                continue
            raster = src.read(band, window=window, masked=True)
            inside = geometry_mask(
                [source_geometry],
                out_shape=raster.shape,
                transform=src.window_transform(window),
                invert=True,
            )
            valid = inside & ~np.ma.getmaskarray(raster) & (raster.data != 0)
            values, counts = np.unique(raster.data[valid], return_counts=True)
            if values.size:
                features.append({
                    "properties": {
                        "code": code,
                        "landcover": {str(int(value)): int(count) for value, count in zip(values, counts)},
                    },
                })
    return parse_histograms(features)


class Command(BaseCommand):
    help = "Store annual ESA CCI land-cover percentages by ward (no raster files)."

    def add_arguments(self, parser):
        source = parser.add_mutually_exclusive_group(required=True)
        source.add_argument("--tif", type=Path, help="one annual source GeoTIFF")
        source.add_argument("--input-dir", type=Path, help="directory of annual GeoTIFFs; filenames must contain the year")
        parser.add_argument("--year", type=int, help="ingest only this year")
        parser.add_argument("--start-year", type=int, default=FIRST_YEAR)
        parser.add_argument("--end-year", type=int, default=LAST_YEAR)
        parser.add_argument("--band", type=int, default=1, help="raster band containing CCI class codes")

    def handle(self, *args, **options):
        if options["tif"] and options["year"] is None:
            raise CommandError("--tif requires --year.")
        if options["year"] is not None:
            start_year = end_year = options["year"]
        else:
            start_year, end_year = options["start_year"], options["end_year"]
        if start_year < FIRST_YEAR or end_year > LAST_YEAR or start_year > end_year:
            raise CommandError(f"years must be within {FIRST_YEAR}-{LAST_YEAR}, in ascending order")
        if options["band"] < 1:
            raise CommandError("--band must be a positive integer.")
        if options["tif"] and not options["tif"].is_file():
            raise CommandError(f"GeoTIFF does not exist: {options['tif']}")
        if options["input_dir"] and not options["input_dir"].is_dir():
            raise CommandError(f"Input directory does not exist: {options['input_dir']}")

        geoms = ward_geoms()
        if not geoms:
            raise CommandError("No ward geometries are available.")
        run = IngestRun.objects.create(command="update_landcover", params={
            "start_year": start_year,
            "end_year": end_year,
            "input": str(options["tif"] or options["input_dir"]),
            "band": options["band"],
        })
        written = 0
        try:
            for year in range(start_year, end_year + 1):
                self.stdout.write(f"{year}: reading ESA CCI class shares")
                tif = options["tif"] or self._find_tif(options["input_dir"], year)
                rows = read_year_rows(tif, geoms, band=options["band"])
                if not rows:
                    raise CommandError(f"ESA CCI returned no valid class data for {year}.")
                records = [
                    LandCoverShare(
                        product=PRODUCT,
                        year=year,
                        methodology_version=METHODOLOGY_VERSION,
                        **row,
                    )
                    for row in rows
                ]
                with transaction.atomic():
                    LandCoverShare.objects.filter(product=PRODUCT, year=year).delete()
                    LandCoverShare.objects.bulk_create(records, batch_size=1000)
                written += len(records)
                self.stdout.write(f"{year}: stored {len(records)} class-share rows")
            run.status = "ok"
            run.rows_written = written
        except Exception as error:
            run.status = "failed"
            run.notes = str(error)[:500]
            raise
        finally:
            run.rows_written = written
            run.finished_at = timezone.now()
            run.save()

    @staticmethod
    def _find_tif(directory, year):
        candidates = sorted(
            path for path in directory.iterdir()
            if path.suffix.lower() in {".tif", ".tiff"} and str(year) in path.name
        )
        if len(candidates) != 1:
            raise CommandError(
                f"Expected exactly one GeoTIFF filename containing {year} in {directory}; "
                f"found {len(candidates)}."
            )
        return candidates[0]
