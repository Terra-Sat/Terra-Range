import json
import tempfile
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from unittest.mock import patch

from django.core.management import call_command
from django.test import SimpleTestCase, TestCase

from .landcover import DYNAMIC_WORLD_CLASSES, DYNAMIC_WORLD_PRODUCT, parse_histograms
from .management.commands.update_landcover import read_year_rows
from .management.commands.update_landcover_gee import ward_batches
from .models import LandCoverShare


class WardBatchTests(SimpleTestCase):
    def test_wards_are_split_into_small_batches(self):
        features = list(range(5))
        offsets = []

        class FakeWardCollection:
            def size(self):
                return len(features)

            def toList(self, count, offset):
                offsets.append(offset)
                return features[offset:offset + count]

        class FakeEarthEngine:
            @staticmethod
            def FeatureCollection(batch):
                return batch

        with patch(
            "apps.geography.management.commands.update_landcover_gee.get",
            side_effect=lambda value: value,
        ):
            batches = list(ward_batches(FakeEarthEngine(), FakeWardCollection()))

        self.assertEqual(offsets, [0, 2, 4])
        self.assertEqual(batches, [[0, 1], [2, 3], [4]])


class LandCoverHistogramTests(SimpleTestCase):
    def test_histogram_shares_ignore_nodata_and_sum_to_one_hundred(self):
        rows = parse_histograms([{
            "properties": {
                "code": "W1",
                "landcover": {"0": 100, "120": 3, "130": 7},
            },
        }])

        self.assertEqual([row["class_code"] for row in rows], [120, 130])
        self.assertEqual([row["share_pct"] for row in rows], [30.0, 70.0])
        self.assertEqual({row["valid_pixels"] for row in rows}, {10})

    def test_unknown_dataset_class_fails_loudly(self):
        with self.assertRaisesRegex(ValueError, "unrecognized land-cover"):
            parse_histograms([{"properties": {"code": "W1", "landcover": {"999": 1}}}])

    def test_dynamic_world_histogram_keeps_class_zero_as_water(self):
        rows = parse_histograms(
            [{
                "properties": {
                    "code": "W1",
                    "histogram": {"0": 6, "2": 4},
                },
            }],
            classes=DYNAMIC_WORLD_CLASSES,
            ignored_codes=(),
            histogram_property="histogram",
        )

        self.assertEqual(
            [(row["class_code"], row["share_pct"]) for row in rows],
            [(0, 60.0), (2, 40.0)],
        )

    def test_geotiff_import_summarizes_only_pixels_inside_ward(self):
        import numpy as np
        import rasterio
        from rasterio.transform import from_origin

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "cci_2000.tif"
            with rasterio.open(
                path, "w", driver="GTiff", width=4, height=4, count=1, dtype="uint8",
                crs="EPSG:4326", transform=from_origin(36, 4, 0.01, 0.01), nodata=0,
            ) as raster:
                raster.write(np.array([
                    [130, 130, 120, 120],
                    [130, 130, 120, 120],
                    [0, 0, 0, 0],
                    [0, 0, 0, 0],
                ], dtype="uint8"), 1)

            geometry = {
                "type": "Polygon",
                "coordinates": [[[36, 4], [36.02, 4], [36.02, 3.98], [36, 3.98], [36, 4]]],
            }
            rows = read_year_rows(path, [("W1", json.dumps(geometry))])

        self.assertEqual([(row["class_code"], row["pixel_count"]) for row in rows], [(130, 4)])


class LandCoverApiTests(TestCase):
    def setUp(self):
        LandCoverShare.objects.create(
            product="esa-cci-lc", year=2000, ward_code="W1", class_code=130,
            share_pct=70.0, pixel_count=7, valid_pixels=10, methodology_version="test",
        )
        LandCoverShare.objects.create(
            product="esa-cci-lc", year=2000, ward_code="W1", class_code=120,
            share_pct=30.0, pixel_count=3, valid_pixels=10, methodology_version="test",
        )

    def test_land_cover_api_returns_selected_year_shares_and_class_names(self):
        response = self.client.get("/land-cover/?year=2000")

        self.assertEqual(response.status_code, 200)
        body = json.loads(response.content)
        self.assertEqual(body["year"], 2000)
        self.assertEqual(body["wards"][0]["shares"], {"120": 30.0, "130": 70.0})
        self.assertIn({"code": 130, "label": "Grassland"}, body["classes"])
        self.assertIn("not pixel-level boundaries", body["note"])

    def test_land_cover_api_serves_dynamic_world_classes(self):
        LandCoverShare.objects.create(
            product=DYNAMIC_WORLD_PRODUCT,
            year=2015,
            ward_code="W1",
            class_code=2,
            share_pct=100.0,
            pixel_count=10,
            valid_pixels=10,
            methodology_version="test-dynamic-world",
        )

        response = self.client.get(
            f"/land-cover/?product={DYNAMIC_WORLD_PRODUCT}&year=2015"
        )

        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["product"], DYNAMIC_WORLD_PRODUCT)
        self.assertIn({"code": 2, "label": "Grass"}, body["classes"])
        self.assertEqual(body["wards"][0]["shares"], {"2": 100.0})
        self.assertEqual(len(body["products"]), 2)

    def test_land_cover_api_defaults_to_dynamic_world_when_both_products_are_loaded(self):
        LandCoverShare.objects.create(
            product=DYNAMIC_WORLD_PRODUCT,
            year=2015,
            ward_code="W1",
            class_code=2,
            share_pct=100.0,
            pixel_count=10,
            valid_pixels=10,
            methodology_version="test-dynamic-world",
        )

        response = self.client.get("/land-cover/")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["product"], DYNAMIC_WORLD_PRODUCT)
        self.assertEqual(response.json()["year"], 2015)

    def test_land_cover_api_rejects_bad_or_unloaded_year(self):
        bad_year = self.client.get("/land-cover/?year=nope")
        missing_year = self.client.get("/land-cover/?year=2001")

        self.assertEqual(bad_year.status_code, 400)
        self.assertEqual(missing_year.status_code, 404)

    def test_data_explorer_lists_and_pages_land_cover_summaries(self):
        response = self.client.get("/data-explorer/?dataset=land_cover_shares")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["total"], 2)

    def test_ingestion_command_is_registered(self):
        output = StringIO()
        with redirect_stdout(output), self.assertRaises(SystemExit) as result:
            call_command("update_landcover", "--help", stdout=output)

        self.assertEqual(result.exception.code, 0)
        self.assertIn("--year", output.getvalue())

    def test_gee_command_is_registered(self):
        output = StringIO()
        with redirect_stdout(output), self.assertRaises(SystemExit) as result:
            call_command("update_landcover_gee", "--help", stdout=output)

        self.assertEqual(result.exception.code, 0)
        self.assertIn("--start-year", output.getvalue())
        self.assertIn("--end-year", output.getvalue())

    def test_gee_command_writes_dynamic_world_shares_for_a_year(self):
        output = StringIO()
        rows = [{
            "ward_code": "W1",
            "class_code": 2,
            "share_pct": 100.0,
            "pixel_count": 10,
            "valid_pixels": 10,
        }]
        command = "apps.geography.management.commands.update_landcover_gee."
        with (
            patch(f"{command}init_ee", return_value=object()),
            patch(f"{command}ward_geoms", return_value=[("W1", "{}")]),
            patch(f"{command}ward_fc", return_value=object()),
            patch(f"{command}dynamic_world_year_rows", return_value=rows),
        ):
            call_command(
                "update_landcover_gee",
                "--start-year",
                "2015",
                "--end-year",
                "2015",
                stdout=output,
            )

        share = LandCoverShare.objects.get(
            product=DYNAMIC_WORLD_PRODUCT,
            year=2015,
            ward_code="W1",
            class_code=2,
        )
        self.assertEqual(share.share_pct, 100.0)
        self.assertEqual(share.pixel_count, share.valid_pixels)

    def test_ingestion_command_writes_compact_rows_for_one_year(self):
        import numpy as np
        import rasterio
        from rasterio.transform import from_origin

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "cci_2000.tif"
            with rasterio.open(
                path, "w", driver="GTiff", width=2, height=2, count=1, dtype="uint8",
                crs="EPSG:4326", transform=from_origin(36, 4, 0.01, 0.01), nodata=0,
            ) as raster:
                raster.write(np.full((2, 2), 130, dtype="uint8"), 1)
            geometry = {
                "type": "Polygon",
                "coordinates": [[[36, 4], [36.02, 4], [36.02, 3.98], [36, 3.98], [36, 4]]],
            }
            output = StringIO()
            with patch(
                "apps.geography.management.commands.update_landcover.ward_geoms",
                return_value=[("W1", json.dumps(geometry))],
            ):
                call_command("update_landcover", "--year", "2000", "--tif", str(path), stdout=output)
                call_command("update_landcover", "--year", "2000", "--tif", str(path), stdout=output)

        share = LandCoverShare.objects.get(
            product="esa-cci-lc", year=2000, ward_code="W1", class_code=130
        )
        self.assertEqual(LandCoverShare.objects.filter(product="esa-cci-lc", year=2000).count(), 1)
        self.assertEqual(share.class_code, 130)
        self.assertEqual(share.share_pct, 100.0)
        self.assertEqual(share.pixel_count, share.valid_pixels)
