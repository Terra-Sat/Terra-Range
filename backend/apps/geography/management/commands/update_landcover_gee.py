"""Store annual Dynamic World class shares by ward using Earth Engine reductions."""

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from apps.geography.landcover import (
    DYNAMIC_WORLD_CLASSES,
    DYNAMIC_WORLD_FIRST_YEAR,
    DYNAMIC_WORLD_METHODOLOGY_VERSION,
    DYNAMIC_WORLD_PRODUCT,
    parse_histograms,
)
from apps.geography.models import IngestRun, LandCoverShare
from apps.geography.update_gee import get, init_ee, ward_fc, ward_geoms

DEFAULT_START_YEAR = DYNAMIC_WORLD_FIRST_YEAR
DEFAULT_END_YEAR = timezone.now().year
COLLECTION = "GOOGLE/DYNAMICWORLD/V1"
BAND = "label"
SCALE_METRES = 10
REDUCTION_CRS = "EPSG:32637"
MAX_PIXELS_PER_REGION = 1_000_000_000
WARD_BATCH_SIZE = 2


def ward_batches(ee, wards):
    ward_count = get(wards.size())
    for offset in range(0, ward_count, WARD_BATCH_SIZE):
        yield ee.FeatureCollection(wards.toList(WARD_BATCH_SIZE, offset))


def dynamic_world_year_rows(ee, wards, year):
    collection = (
        ee.ImageCollection(COLLECTION)
        .filterDate(f"{year}-01-01", f"{year + 1}-01-01")
        .filterBounds(wards.geometry())
    )
    if not get(collection.size()):
        raise CommandError(f"{COLLECTION} has no image for {year}.")

    image = collection.select(BAND).reduce(ee.Reducer.mode()).rename("landcover")
    rows = []
    for ward_batch in ward_batches(ee, wards):
        features = (
            image.reduceRegions(
                collection=ward_batch,
                reducer=ee.Reducer.frequencyHistogram(),
                scale=SCALE_METRES,
                crs=REDUCTION_CRS,
                tileScale=4,
                maxPixelsPerRegion=MAX_PIXELS_PER_REGION,
            )
            .map(lambda feature: feature.setGeometry(None))
        )
        result = get(features)
        rows.extend(
            parse_histograms(
                result["features"],
                classes=DYNAMIC_WORLD_CLASSES,
                ignored_codes=(),
                histogram_property="histogram",
            )
        )
    return rows


class Command(BaseCommand):
    help = "Summarize annual Dynamic World land-cover classes by ward using Google Earth Engine."

    def add_arguments(self, parser):
        parser.add_argument("--start-year", type=int, default=DEFAULT_START_YEAR)
        parser.add_argument("--end-year", type=int, default=DEFAULT_END_YEAR)

    def handle(self, *args, **options):
        start_year, end_year = options["start_year"], options["end_year"]
        current_year = timezone.now().year
        if (
            start_year < DYNAMIC_WORLD_FIRST_YEAR
            or end_year > current_year
            or start_year > end_year
        ):
            raise CommandError(
                f"years must be within {DYNAMIC_WORLD_FIRST_YEAR}-{current_year}, "
                "in ascending order"
            )

        ee = init_ee()
        geoms = ward_geoms()
        if not geoms:
            raise CommandError("No ward geometries are available.")
        wards = ward_fc(ee, geoms)
        run = IngestRun.objects.create(
            command="update_landcover_gee",
            params={
                "start_year": start_year,
                "end_year": end_year,
                "collection": COLLECTION,
                "band": BAND,
                "scale_m": SCALE_METRES,
                "crs": REDUCTION_CRS,
                "annual_method": "per-pixel mode of valid labels",
            },
        )
        written = 0
        try:
            for year in range(start_year, end_year + 1):
                self.stdout.write(f"{year}: reducing {COLLECTION} annual labels by ward")
                rows = dynamic_world_year_rows(ee, wards, year)
                if not rows:
                    raise CommandError(f"{COLLECTION} returned no valid class data for {year}.")
                records = [
                    LandCoverShare(
                        product=DYNAMIC_WORLD_PRODUCT,
                        year=year,
                        methodology_version=DYNAMIC_WORLD_METHODOLOGY_VERSION,
                        **row,
                    )
                    for row in rows
                ]
                with transaction.atomic():
                    LandCoverShare.objects.filter(
                        product=DYNAMIC_WORLD_PRODUCT,
                        year=year,
                    ).delete()
                    LandCoverShare.objects.bulk_create(records, batch_size=1000)
                written += len(records)
                self.stdout.write(f"{year}: stored {len(records)} class-share rows")
            run.status = "ok"
        except Exception as error:
            run.status = "failed"
            run.notes = str(error)[:500]
            raise
        finally:
            run.rows_written = written
            run.finished_at = timezone.now()
            run.save()
