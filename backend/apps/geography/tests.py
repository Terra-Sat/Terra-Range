import json
import shutil
import subprocess
import tempfile
from io import StringIO
from pathlib import Path
from unittest import skipUnless
from unittest.mock import MagicMock, patch

from datetime import date

from django.core.management import call_command
from django.test import RequestFactory, SimpleTestCase, TestCase

from . import indicator_views, water_views
from .map_export_views import _parse_feature_collection, _raster_dimensions, geotiff_export
from .models import WardIndicator, WaterPoint
from .services import (
    NearbyPastureComparison,
    NearbyPastureWard,
    PastureTrendPoint,
    WardPastureSummary,
    compare_nearby_pasture,
    format_ward_pasture_summary,
    get_ward_pasture_summary,
)
from .views import (
    _build_monthly_series,
    _build_management_report_prompt,
    _generate_trend_report,
    _nearby_pasture_report_section,
    _report_factor_analysis,
    _report_map_svg,
    trend_report_poc,
)
from .waterpoint_scope import _marsabit_boundary, is_in_scope_water_point


class AggregationRegressionTests(SimpleTestCase):
    def test_ward_indicator_rows_do_not_query_boundary_geometry(self):
        mock_qs = MagicMock()
        mock_qs.filter.return_value = mock_qs
        mock_qs.values.return_value = [
            {"ward_code": "w1", "period_start": "2024-01-01", "value": 10, "valid_fraction": 1.0,
             "source": "observed", "methodology_version": "v1"},
        ]
        request = type("Req", (), {"GET": {"indicator": "npp_kgc_m2", "level": "wards", "start": "2000-01-01"}})()
        with patch("apps.geography.indicator_views.WardIndicator.objects.filter", return_value=mock_qs), \
             patch("apps.geography.indicator_views._ward_meta") as ward_meta, \
             patch("apps.geography.indicator_views._ward_hierarchy") as hierarchy:
            response = indicator_views.indicators(request)

        self.assertEqual(json.loads(response.content)["rows"][0]["value"], 10)
        ward_meta.assert_not_called()
        hierarchy.assert_not_called()

    @patch("apps.geography.indicator_views._ward_hierarchy")
    def test_county_level_rollup_uses_county_codes(self, hierarchy):
        hierarchy.return_value = {
            "w1": {"constituency": "c1", "county": "county_a", "area_km2": 5.0},
            "w2": {"constituency": "c2", "county": "county_b", "area_km2": 7.0},
            "w3": {"constituency": "c1", "county": "county_a", "area_km2": 3.0},
        }
        mock_qs = MagicMock()
        mock_qs.values.return_value = [
            {"ward_code": "w1", "period_start": "2024-01-01", "value": 10, "valid_fraction": 1.0, "source": "derived", "methodology_version": "v1"},
            {"ward_code": "w2", "period_start": "2024-01-01", "value": 20, "valid_fraction": 1.0, "source": "derived", "methodology_version": "v1"},
            {"ward_code": "w3", "period_start": "2024-01-01", "value": 30, "valid_fraction": 1.0, "source": "derived", "methodology_version": "v1"},
        ]
        mock_qs.filter.return_value = mock_qs
        mock_qs.order_by.return_value = mock_qs
        mock_qs.values_list.return_value.first.return_value = "2024-01-01"
        with patch("apps.geography.indicator_views.WardIndicator.objects.filter", return_value=mock_qs):
            resp = indicator_views.indicators(type("Req", (), {"GET": {"indicator": "vci3", "level": "counties"}})())
        body = json.loads(resp.content)
        codes = {row["code"] for row in body["rows"]}
        self.assertEqual(codes, {"county_a", "county_b"})


class DashboardViewTests(TestCase):
    def test_dashboard_root_serves_frontend_template(self):
        response = self.client.get("/")

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Marsabit boundaries")
        self.assertIn("csrftoken", response.cookies)


class WaterPointViewTests(TestCase):
    def test_water_points_api_returns_feature_collection(self):
        response = self.client.get("/api/v1/water/points/")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["type"], "FeatureCollection")
        self.assertIn("features", response.json())

    def test_out_of_county_wells_and_boreholes_are_excluded_from_points_api(self):
        inside = _marsabit_boundary().representative_point()
        included = WaterPoint.objects.create(
            source="test", source_id="inside", kind="borehole", lat=inside.y, lon=inside.x
        )
        WaterPoint.objects.create(
            source="test", source_id="outside", kind="well", lat=0, lon=0
        )

        response = self.client.get("/water/points/")

        self.assertEqual([feature["properties"]["id"] for feature in response.json()["features"]], [included.id])

    def test_out_of_county_wells_are_excluded_from_water_summary(self):
        inside = _marsabit_boundary().representative_point()
        WaterPoint.objects.create(
            source="test", source_id="inside", kind="well", lat=inside.y, lon=inside.x, ward_code="W1"
        )
        WaterPoint.objects.create(
            source="test", source_id="outside", kind="well", lat=0, lon=0, ward_code="W1"
        )
        with patch("apps.geography.water_views._ward_meta", return_value={"W1": ("C1", 10.0)}), \
             patch("apps.geography.water_views._ward_hierarchy", return_value={"W1": {"constituency": "C1", "county": "M1"}}):
            response = self.client.get("/water/summary/")

        self.assertEqual(response.json()["rows"][0]["total"], 1)

    def test_only_wells_and_boreholes_are_scoped_to_marsabit(self):
        inside = _marsabit_boundary().representative_point()

        self.assertTrue(is_in_scope_water_point("well", inside.x, inside.y))
        self.assertFalse(is_in_scope_water_point("borehole", 0, 0))
        self.assertTrue(is_in_scope_water_point("spring", 0, 0))

    def test_open_data_ingestion_discards_out_of_county_boreholes(self):
        from .management.commands.ingest_open_data import load_icpac_water

        inside = _marsabit_boundary().representative_point()
        features = [
            {
                "id": "inside",
                "geometry": {"type": "Point", "coordinates": [inside.x, inside.y]},
                "properties": {"DNPTTYPETX": "borehole"},
            },
            {
                "id": "outside",
                "geometry": {"type": "Point", "coordinates": [0, 0]},
                "properties": {"DNPTTYPETX": "borehole"},
            },
        ]
        with tempfile.TemporaryDirectory() as directory:
            path = f"{directory}/points.geojson"
            with open(path, "w", encoding="utf-8") as file:
                json.dump({"features": features}, file)
            with patch("apps.geography.management.commands.ingest_open_data.WaterPoint.objects.bulk_create") as bulk_create:
                result = load_icpac_water(Path(path), lambda _: None)

        self.assertEqual(result, 1)
        self.assertEqual([point.source_id for point in bulk_create.call_args.args[0]], ["inside"])

    def test_import_water_command_is_registered(self):
        out = StringIO()
        call_command("import_water", "--help", stdout=out)

        self.assertIn("Import water points", out.getvalue())


class MapExportTests(SimpleTestCase):
    def test_geotiff_export_rejects_invalid_visualization_metadata(self):
        payload = {
            "type": "FeatureCollection",
            "bands": [{"key": "v0", "label": "Value"}],
            "features": [{
                "type": "Feature",
                "geometry": {
                    "type": "Polygon",
                    "coordinates": [[[36.0, 2.0], [36.1, 2.0], [36.1, 2.1], [36.0, 2.1], [36.0, 2.0]]],
                },
                "properties": {"v0": 42.0},
            }],
            "metadata": {"map_mode": []},
        }
        request = RequestFactory().post(
            "/api/v1/boundaries/map-export/geotiff/",
            data=json.dumps(payload),
            content_type="application/json",
        )

        response = geotiff_export(request)

        self.assertEqual(response.status_code, 400)
        self.assertIn("Map mode metadata is invalid", json.loads(response.content)["error"])

    @skipUnless(
        all(shutil.which(tool) for tool in ("gdal_create", "gdal_rasterize", "gdalinfo")),
        "GDAL CLI tools are unavailable",
    )
    def test_geotiff_export_returns_a_real_multiband_georeferenced_tiff(self):
        payload = {
            "type": "FeatureCollection",
            "bands": [
                {"key": "v0", "label": "VCI"},
                {"key": "v1", "label": "Rainfall"},
            ],
            "features": [{
                "type": "Feature",
                "geometry": {
                    "type": "Polygon",
                    "coordinates": [[[36.0, 2.0], [36.1, 2.0], [36.1, 2.1], [36.0, 2.1], [36.0, 2.0]]],
                },
                "properties": {"v0": 42.0, "v1": 80.0},
            }],
            "metadata": {
                "map_mode": "overlay",
                "period": "2025-01-01",
                "visualization": {
                    "no_data_color": "#8f9894",
                    "layers": [{"label": "VCI", "min": 0, "max": 100, "stops": [[0, "#a63603"], [100, "#1a9641"]]}],
                },
            },
        }
        request = RequestFactory().post(
            "/api/v1/boundaries/map-export/geotiff/",
            data=json.dumps(payload),
            content_type="application/json",
        )

        response = geotiff_export(request)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "image/tiff")
        self.assertIn(response.content[:4], (b"II*\x00", b"MM\x00*"))
        with tempfile.NamedTemporaryFile(suffix=".tif") as raster_file:
            raster_file.write(response.content)
            raster_file.flush()
            info = subprocess.run(
                ["gdalinfo", raster_file.name],
                check=True,
                capture_output=True,
                text=True,
            ).stdout
        self.assertIn("Band 2", info)
        self.assertIn("WGS 84", info)
        self.assertIn("MAP_VISUALIZATION", info)
        self.assertIn("MAP_MODE=overlay", info)

    def test_geotiff_request_is_validated_and_rasterized(self):
        payload = {
            "type": "FeatureCollection",
            "bands": [{"key": "v0", "label": "Relative index"}],
            "features": [{
                "type": "Feature",
                "geometry": {
                    "type": "Polygon",
                    "coordinates": [[[36.0, 2.0], [36.1, 2.0], [36.1, 2.1], [36.0, 2.1], [36.0, 2.0]]],
                },
                "properties": {"v0": 42.0},
            }],
        }
        request = RequestFactory().post(
            "/api/v1/boundaries/map-export/geotiff/",
            data=json.dumps(payload),
            content_type="application/json",
        )

        def fake_run(command, **kwargs):
            if command[0] == "/usr/bin/gdal_create":
                from pathlib import Path

                Path(command[-1]).write_bytes(b"test-geotiff")

        with patch("apps.geography.map_export_views.shutil.which", side_effect=lambda name: f"/usr/bin/{name}"), \
             patch("apps.geography.map_export_views.subprocess.run", side_effect=fake_run) as run:
            response = geotiff_export(request)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "image/tiff")
        self.assertEqual(response.content, b"test-geotiff")
        rasterize_command = run.call_args_list[1].args[0]
        self.assertIn("v0", rasterize_command)
        self.assertIn("1", rasterize_command)

    def test_geotiff_rejects_unsafe_band_fields(self):
        payload = {
            "type": "FeatureCollection",
            "bands": [{"key": "value;drop_table", "label": "Bad field"}],
            "features": [{
                "type": "Feature",
                "geometry": {
                    "type": "Polygon",
                    "coordinates": [[[36.0, 2.0], [36.1, 2.0], [36.1, 2.1], [36.0, 2.1], [36.0, 2.0]]],
                },
                "properties": {},
            }],
        }

        with self.assertRaisesMessage(ValueError, "Raster band keys must be unique values from v0 to v7."):
            _parse_feature_collection(payload)

    def test_geotiff_dimensions_respect_total_pixel_budget(self):
        width, height = _raster_dimensions((36.0, 2.0, 36.5, 2.2), 8)

        self.assertLessEqual(width * height * 8, 1_000_000)


class ReportFactorAnalysisTests(TestCase):
    def test_missing_source_is_reported_as_unknown(self):
        WardIndicator.objects.create(
            ward_code="w1",
            indicator="ndvi",
            period_start=date(2023, 1, 1),
            value=10.0,
            source="",
            methodology_version="test",
        )
        stats = MagicMock()
        stats.values.return_value = []
        water_points = MagicMock()
        water_points.count.return_value = 0
        outlook = MagicMock()
        outlook.order_by.return_value.values.return_value = []
        climate = MagicMock()
        climate.first.return_value = None

        with patch("apps.geography.views.REPORT_FACTORS", {"ndvi": ("NDVI", "index", "low")}), \
             patch("apps.geography.views.WardStat.objects.exclude", return_value=stats), \
             patch("apps.geography.views.WaterPoint.objects.all", return_value=water_points), \
             patch("apps.geography.views.SeasonalOutlook.objects.all", return_value=outlook), \
             patch("apps.geography.views.ClimateIndex.objects.filter", return_value=climate):
            analysis = _report_factor_analysis(None, None, None, "ndvi", [])

        self.assertEqual(analysis["factors"][0]["source"], "unknown")


class ReportMonthlyAggregationTests(TestCase):
    def test_monthly_series_averages_records_in_database(self):
        for ward_code, period_start, value in (
            ("w1", date(2023, 1, 1), 10.0),
            ("w2", date(2023, 1, 1), 20.0),
            ("w1", date(2023, 2, 1), 25.0),
        ):
            WardIndicator.objects.create(
                ward_code=ward_code,
                indicator="ndvi",
                period_start=period_start,
                value=value,
                source="test",
                methodology_version="test",
            )

        series = _build_monthly_series(WardIndicator.objects.filter(indicator="ndvi"))

        self.assertEqual(
            series,
            [
                {"month": "2023-01", "value": 15.0},
                {"month": "2023-02", "value": 25.0},
            ],
        )


class OpenRouterReportTests(SimpleTestCase):
    def test_management_prompt_is_a_compact_plain_language_template_brief(self):
        prompt = _build_management_report_prompt(
            "vci",
            "WARD-A",
            [{"month": "2024-01", "value": 40.0}],
            [],
            {},
            None,
            None,
            {"nearby_pasture": {"better_wards": [{"name": "Maikona"}]}},
        )

        self.assertIn("vegetation condition compared with its seasonal historical range", prompt)
        self.assertIn("one paragraph of at most 65 words", prompt)
        self.assertIn("fixed report template", prompt)
        self.assertIn("explain VCI", prompt)
        self.assertIn("Never tell people to travel or move livestock", prompt)
        self.assertIn("server will append the verified list", prompt)

    def test_management_prompt_bounds_context_and_excludes_template_sections(self):
        prompt = _build_management_report_prompt(
            "ndvi",
            "WARD-A",
            [{"month": f"2024-{month:02d}", "value": float(month)} for month in range(1, 13)],
            [{"month": f"2023-{month:02d}", "value": float(month)} for month in range(1, 13)],
            {"next_3_months": [1, 2, 3, 4]},
            None,
            None,
            {
                "summary": "x" * 1000,
                "factors": [{"factor": f"factor-{index}", "value": index} for index in range(7)],
                "tasks": [{"task": "Do not send task details to the model."}],
                "limitations": ["Do not send limitations to the model."],
            },
            user_prompt="  Focus   " + ("f" * 1000),
        )

        self.assertIn('"month":"2024-12"', prompt)
        self.assertNotIn('"month":"2024-01"', prompt)
        self.assertIn("factor-4", prompt)
        self.assertNotIn("factor-5", prompt)
        self.assertNotIn("Do not send task details", prompt)
        self.assertNotIn("Do not send limitations", prompt)
        self.assertLess(len(prompt), 4000)

    def test_fallback_management_report_is_a_short_plain_language_interpretation(self):
        series = [
            {"month": "2024-01", "value": 65.0},
            {"month": "2024-02", "value": 48.0},
        ]

        with patch.dict("os.environ", {"OPENROUTER_API_KEY": ""}):
            report = _generate_trend_report(
                "pasture_health",
                "WARD-A",
                series,
                {},
                "2024-01-01",
                "2024-02-29",
                {"summary": "Mixed signals.", "factors": [], "tasks": [], "limitations": []},
            )

        self.assertIn("grazing conditions in ward WARD-A may be worsening", report)
        self.assertIn("This is not a field check.", report)
        self.assertNotIn("#", report)
        self.assertLess(len(report.split()), 40)

    def test_slow_provider_logs_timeout_and_returns_fallback_report(self):
        series = [{"month": "2023-01", "value": 10.0}]

        with patch.dict("os.environ", {"OPENROUTER_API_KEY": "test-key"}), \
             patch(
                 "apps.geography.views.urllib.request.urlopen",
                 side_effect=TimeoutError("provider timed out"),
             ) as urlopen, \
             self.assertLogs("apps.geography.views", level="ERROR") as logs:
            report = _generate_trend_report(
                "ndvi", None, series, {}, None, None, {"factors": []}
            )

        self.assertIn("not enough monthly information", report)
        request_payload = json.loads(urlopen.call_args.args[0].data.decode("utf-8"))
        self.assertEqual(request_payload["max_tokens"], 120)
        self.assertLess(urlopen.call_args.kwargs["timeout"], 30)
        self.assertIn("TimeoutError", logs.output[0])
        self.assertIsNotNone(logs.records[0].exc_info)


class TrendReportMapScopeTests(SimpleTestCase):
    def test_selected_ward_map_contains_only_the_selected_boundary(self):
        selected_geometry = {
            "type": "Polygon",
            "coordinates": [[[0, 0], [1, 0], [1, 1], [0, 1], [0, 0]]],
        }
        other_geometry = {
            "type": "Polygon",
            "coordinates": [[[2, 0], [3, 0], [3, 1], [2, 1], [2, 0]]],
        }
        cursor = MagicMock()
        cursor.fetchall.return_value = [
            ("W1", "Selected Ward", json.dumps(selected_geometry)),
            ("W2", "Other Ward", json.dumps(other_geometry)),
        ]
        cursor_context = MagicMock()
        cursor_context.__enter__.return_value = cursor
        connection_mock = MagicMock()
        connection_mock.cursor.return_value = cursor_context
        query = MagicMock()
        query.filter.return_value = query
        query.order_by.return_value.values.return_value = [
            {"ward_code": "W1", "value": 42.0, "period_start": date(2026, 1, 1)},
        ]

        with patch("apps.geography.views._layers", return_value={"wards": {"table": "wards"}}), \
             patch("apps.geography.views._layer_columns", return_value=("geom", "code", "name", None)), \
             patch("apps.geography.views.connection", connection_mock), \
             patch("apps.geography.views.WardIndicator.objects.filter", return_value=query):
            svg = _report_map_svg("ndvi", "W1", None)

        self.assertIn("Selected Ward", svg)
        self.assertNotIn("Other Ward", svg)
        self.assertEqual(svg.count("<polygon"), 1)
        query.filter.assert_called_once_with(ward_code="W1")


class TrendReportContractTests(TestCase):
    def test_report_contains_deterministic_nearby_wards(self):
        request = RequestFactory().get(
            "/api/v1/boundaries/trend-report/?indicator=pasture_health&ward_code=WARD-A"
            "&start_date=2024-01-01&end_date=2024-02-29&months=12"
        )
        for month, vci in ((1, 50.0), (2, 60.0)):
            period = date(2024, month, 1)
            WardIndicator.objects.create(
                ward_code="WARD-A",
                indicator="vci",
                period_start=period,
                value=vci,
                source="test",
                methodology_version="test",
            )
            WardIndicator.objects.create(
                ward_code="WARD-A",
                indicator="ndvi",
                period_start=period,
                value=0.6,
                source="test",
                methodology_version="test",
            )
            WardIndicator.objects.create(
                ward_code="WARD-A",
                indicator="rain_pon3",
                period_start=period,
                value=100.0,
                source="test",
                methodology_version="test",
            )
        for indicator, value in (("vci", 80.0), ("ndvi", 0.8), ("rain_pon3", 100.0)):
            WardIndicator.objects.create(
                ward_code="WARD-B",
                indicator=indicator,
                period_start=date(2024, 2, 1),
                value=value,
                source="test",
                methodology_version="test",
            )

        with patch(
            "apps.geography.services._nearby_ward_boundaries",
            return_value=[("WARD-B", "Maikona", 7.4)],
        ), patch("apps.geography.views._generate_trend_report", return_value="Plain report"), \
             patch("apps.geography.views._report_map_svg", return_value=""):
            response = trend_report_poc(request)

        self.assertEqual(response.status_code, 200)
        body = json.loads(response.content)
        self.assertEqual(body["nearby_pasture"]["better_wards"][0]["name"], "Maikona")
        self.assertIn("Maikona", body["management_report"])
        self.assertIn("Check pasture, water, route safety and local access", body["management_report"])

    def test_nearby_pasture_report_section_is_explicit_and_cautious(self):
        section = _nearby_pasture_report_section({
            "period": "2024-03",
            "compared_wards": 1,
            "better_wards": [{"name": "Maikona", "distance_km": 7.4}],
        })

        self.assertIn("Maikona", section)
        self.assertIn("within 20 km", section)
        self.assertIn("not confirmed grazing conditions", section)
        self.assertIn("route safety and local access", section)

    def test_post_without_body_returns_actionable_error_and_logs_warning(self):
        req = RequestFactory().generic(
            "POST",
            "/api/v1/boundaries/trend-report-chat/",
            data=b"",
            content_type="application/json",
        )

        with self.assertLogs("apps.geography.views", level="WARNING") as logs:
            response = trend_report_poc(req)

        self.assertEqual(response.status_code, 400)
        self.assertEqual(json.loads(response.content)["error"], "POST requests require a JSON body.")
        self.assertIn("without a request body", logs.output[0])

    def test_post_with_invalid_json_returns_actionable_error(self):
        req = RequestFactory().generic(
            "POST",
            "/api/v1/boundaries/trend-report-chat/",
            data=b"not-json",
            content_type="application/json",
        )

        response = trend_report_poc(req)

        self.assertEqual(response.status_code, 400)
        self.assertEqual(json.loads(response.content)["error"], "Request body must contain valid JSON.")

    def test_missing_indicator_data_logs_specific_rejection(self):
        req = RequestFactory().get("/api/v1/boundaries/trend-report/?indicator=ndvi")

        mock_qs = MagicMock()

        with patch("apps.geography.views.WardIndicator.objects.filter", return_value=mock_qs), \
             patch("apps.geography.views._build_monthly_series", return_value=[]), \
             self.assertLogs("apps.geography.views", level="WARNING") as logs:
            response = trend_report_poc(req)

        self.assertEqual(response.status_code, 400)
        self.assertIn("No data found for indicator='ndvi'", logs.output[0])

    def test_report_generation_errors_log_stage_and_traceback(self):
        req = RequestFactory().get(
            "/api/v1/boundaries/trend-report/?indicator=ndvi&months=5"
        )

        mock_qs = MagicMock()

        with patch("apps.geography.views.WardIndicator.objects.filter", return_value=mock_qs), \
             patch(
                 "apps.geography.views._build_monthly_series",
                 return_value=[
                     {"month": "2023-01", "value": 10.0},
                     {"month": "2023-02", "value": 12.0},
                     {"month": "2023-03", "value": 14.0},
                 ],
             ), \
             patch("apps.geography.views._seasonal_three_month_forecast", side_effect=ValueError("forecast failed")), \
             self.assertLogs("apps.geography.views", level="ERROR") as logs:
            response = trend_report_poc(req)

        self.assertEqual(response.status_code, 500)
        self.assertIn("stage=forecast", logs.output[0])
        self.assertIn("ValueError", logs.output[0])
        self.assertIsNotNone(logs.records[0].exc_info)

    def test_trend_report_accepts_model_selector_and_prompt(self):
        req = RequestFactory().get(
            "/api/v1/boundaries/trend-report/?indicator=ndvi&ward_code=demo-ward&start_date=2023-01-01&end_date=2023-05-31&months=5&model=openai/gpt-4o-mini&prompt=Summarise%20the%20trend%20and%20forecast"
        )

        for month, value in enumerate((10.0, 12.0, 14.0, 16.0, 18.0), start=1):
            WardIndicator.objects.create(
                ward_code="demo-ward",
                indicator="ndvi",
                period_start=date(2023, month, 1),
                value=value,
                source="test",
                methodology_version="test",
            )

        with patch(
            "apps.geography.views._generate_trend_report",
            return_value="Management brief",
        ):
            response = trend_report_poc(req)

        self.assertEqual(response.status_code, 200)
        body = json.loads(response.content)
        self.assertEqual(body["model_used"], "openai/gpt-4o-mini")
        self.assertIn("openai/gpt-4o-mini", body["available_models"])
        self.assertIn("chart", body)
        self.assertIn("community_conflict_outlook", body)
        self.assertIn("management_report", body)
        self.assertEqual(body["management_summary"], "Management brief")

    def test_pasture_health_indicator_uses_composite_series(self):
        req = RequestFactory().get(
            "/api/v1/boundaries/trend-report/?indicator=pasture_health&start_date=2024-01-01&end_date=2024-05-31&months=5"
        )

        records = [
            {"indicator": "vci", "period_start": date(2024, 1, 1), "value": 45.0},
            {"indicator": "ndvi", "period_start": date(2024, 1, 1), "value": 0.42},
            {"indicator": "rain_pon3", "period_start": date(2024, 1, 1), "value": 90.0},
            {"indicator": "vci", "period_start": date(2024, 2, 1), "value": 50.0},
            {"indicator": "ndvi", "period_start": date(2024, 2, 1), "value": 0.48},
            {"indicator": "rain_pon3", "period_start": date(2024, 2, 1), "value": 110.0},
            {"indicator": "vci", "period_start": date(2024, 3, 1), "value": 58.0},
            {"indicator": "ndvi", "period_start": date(2024, 3, 1), "value": 0.52},
            {"indicator": "rain_pon3", "period_start": date(2024, 3, 1), "value": 120.0},
            {"indicator": "vci", "period_start": date(2024, 4, 1), "value": 62.0},
            {"indicator": "ndvi", "period_start": date(2024, 4, 1), "value": 0.6},
            {"indicator": "rain_pon3", "period_start": date(2024, 4, 1), "value": 130.0},
            {"indicator": "vci", "period_start": date(2024, 5, 1), "value": 68.0},
            {"indicator": "ndvi", "period_start": date(2024, 5, 1), "value": 0.65},
            {"indicator": "rain_pon3", "period_start": date(2024, 5, 1), "value": 140.0},
        ]
        for row in records:
            WardIndicator.objects.create(
                ward_code="ward-1",
                indicator=row["indicator"],
                period_start=row["period_start"],
                value=row["value"],
                source="test",
                methodology_version="test",
            )
        WardIndicator.objects.create(
            ward_code="ward-2",
            indicator="vci",
            period_start=date(2024, 1, 1),
            value=55.0,
            source="test",
            methodology_version="test",
        )

        with patch("apps.geography.views._generate_trend_report", return_value="Pasture health management brief"):
            response = trend_report_poc(req)

        self.assertEqual(response.status_code, 200)
        body = json.loads(response.content)
        self.assertEqual(body["indicator"], "pasture_health")
        self.assertEqual(body["management_report"], "Pasture health management brief")
        self.assertEqual(body["management_summary"], "Pasture health management brief")
        self.assertGreater(len(body["series"]), 0)
        self.assertEqual(body["series"][0]["value"], 56.75)
        self.assertLess(body["series"][0]["value"], 100)


class WardPastureSummaryTests(TestCase):
    def add_indicator(self, ward_code, indicator, period_start, value, valid_fraction=None):
        return WardIndicator.objects.create(
            ward_code=ward_code,
            indicator=indicator,
            period_start=period_start,
            value=value,
            valid_fraction=valid_fraction,
            source="test",
            methodology_version="test",
        )

    def test_summary_is_scoped_to_one_ward_and_returns_change_and_coverage(self):
        for month, vci, ndvi, rain in (
            (1, 40.0, 0.4, 80.0),
            (2, 50.0, 0.5, 100.0),
            (3, 60.0, 0.6, 120.0),
        ):
            period = date(2024, month, 1)
            self.add_indicator("WARD-A", "vci", period, vci, 0.8)
            self.add_indicator("WARD-A", "ndvi", period, ndvi, 0.6)
            self.add_indicator("WARD-A", "rain_pon3", period, rain)
        self.add_indicator("WARD-B", "vci", date(2024, 3, 1), 0.0, 1.0)
        self.add_indicator("WARD-A", "rain_spi3", date(2024, 3, 1), 10000.0)

        result = get_ward_pasture_summary("WARD-A")

        self.assertEqual(result.status, "ready")
        self.assertEqual(result.ward_code, "WARD-A")
        self.assertEqual([point.month for point in result.series], ["2024-01", "2024-02", "2024-03"])
        self.assertEqual(result.latest.month, "2024-03")
        self.assertEqual(result.latest.value, 70.5)
        self.assertEqual(result.previous.month, "2024-02")
        self.assertEqual(result.change, 9.25)
        self.assertEqual(result.direction, "up")
        self.assertEqual(result.latest.data_coverage_percent, 70.0)

    def test_summary_end_date_excludes_future_observations(self):
        self.add_indicator("WARD-A", "vci", date(2024, 1, 1), 55.0)
        self.add_indicator("WARD-A", "vci", date(2024, 2, 1), 65.0)

        result = get_ward_pasture_summary("WARD-A", end_date=date(2024, 1, 31))

        self.assertEqual([point.month for point in result.series], ["2024-01"])
        self.assertEqual(result.latest.value, 52.75)

    @patch("apps.geography.services._nearby_ward_boundaries")
    def test_nearby_recommendations_compare_only_same_month_scores(self, boundaries):
        boundaries.return_value = [
            ("WARD-B", "Better ward", 4.2),
            ("WARD-C", "Lower ward", 9.0),
            ("WARD-D", "No data ward", 12.0),
            ("WARD-E", "Incomplete data ward", 14.0),
        ]
        for month, vci in ((1, 50.0), (2, 60.0)):
            period = date(2024, month, 1)
            self.add_indicator("WARD-A", "vci", period, vci, 0.8)
            self.add_indicator("WARD-A", "ndvi", period, 0.6, 0.8)
            self.add_indicator("WARD-A", "rain_pon3", period, 100.0)
        self.add_indicator("WARD-B", "vci", date(2024, 1, 1), 100.0)
        self.add_indicator("WARD-B", "vci", date(2024, 2, 1), 80.0)
        self.add_indicator("WARD-B", "ndvi", date(2024, 2, 1), 0.8)
        self.add_indicator("WARD-B", "rain_pon3", date(2024, 2, 1), 100.0)
        self.add_indicator("WARD-C", "vci", date(2024, 2, 1), 40.0)
        self.add_indicator("WARD-C", "ndvi", date(2024, 2, 1), 0.3)
        self.add_indicator("WARD-C", "rain_pon3", date(2024, 2, 1), 50.0)
        self.add_indicator("WARD-E", "vci", date(2024, 2, 1), 100.0)

        selected = get_ward_pasture_summary("WARD-A")
        comparison = compare_nearby_pasture(selected)

        self.assertEqual(comparison.period, "2024-02")
        self.assertEqual(comparison.compared_wards, 2)
        self.assertEqual([ward.ward_code for ward in comparison.better_wards], ["WARD-B"])
        self.assertEqual(comparison.better_wards[0].distance_km, 4.2)

    def test_no_rows_for_the_selected_ward_does_not_fall_back_to_other_wards(self):
        self.add_indicator("WARD-B", "vci", date(2024, 3, 1), 70.0, 0.9)
        self.add_indicator("WARD-B", "vci", date(2024, 4, 1), 75.0, 0.9)

        result = get_ward_pasture_summary("WARD-A")

        self.assertEqual(result.status, "not_enough_data")
        self.assertEqual(result.reason, "no_pasture_data")
        self.assertEqual(result.series, ())
        self.assertIsNone(result.latest)

    def test_one_month_is_not_reported_as_a_trend_and_rainfall_only_month_is_ignored(self):
        self.add_indicator("WARD-A", "vci", date(2024, 1, 1), 55.0, 0.8)
        self.add_indicator("WARD-A", "rain_pon3", date(2024, 2, 1), 120.0)

        result = get_ward_pasture_summary("WARD-A")

        self.assertEqual(result.status, "not_enough_data")
        self.assertEqual(result.reason, "fewer_than_two_months")
        self.assertEqual([point.month for point in result.series], ["2024-01"])
        self.assertIsNone(result.change)

    def test_rainfall_only_data_is_not_treated_as_a_pasture_score(self):
        self.add_indicator("WARD-A", "rain_mm", date(2024, 1, 1), 80.0)
        self.add_indicator("WARD-A", "rain_mm", date(2024, 2, 1), 100.0)

        result = get_ward_pasture_summary("WARD-A")

        self.assertEqual(result.status, "not_enough_data")
        self.assertEqual(result.reason, "no_pasture_data")
        self.assertEqual(result.series, ())

    def test_invalid_ward_codes_are_rejected(self):
        for ward_code in ("", " WARD-A", "WARD-A ", "X" * 33, None):
            with self.subTest(ward_code=ward_code), self.assertRaises(ValueError):
                get_ward_pasture_summary(ward_code)


class PastureSummaryFormattingTests(SimpleTestCase):
    def setUp(self):
        self.previous = PastureTrendPoint("2024-02", 61.25, 70.0)
        self.latest = PastureTrendPoint("2024-03", 70.5, 70.0)
        self.summary = WardPastureSummary(
            status="ready",
            ward_code="WARD-A",
            series=(self.previous, self.latest),
            latest=self.latest,
            previous=self.previous,
            change=9.25,
            direction="up",
        )

    def test_free_router_is_used_and_metrics_remain_server_formatted(self):
        response = MagicMock()
        response.json.return_value = {
            "choices": [{"message": {"content": "The pasture signal is improving over recent months."}}]
        }
        session = MagicMock()
        session.post.return_value = response

        text = format_ward_pasture_summary(
            self.summary,
            ward_label="Dukana",
            api_key="test-key",
            session=session,
        )

        call = session.post.call_args
        self.assertEqual(call.args[0], "https://openrouter.ai/api/v1/chat/completions")
        self.assertEqual(call.kwargs["json"]["model"], "openrouter/free")
        self.assertIn("The pasture signal is improving over recent months.", text)
        self.assertIn("not a field assessment.", text)
        self.assertNotIn("Latest score", text)

    def test_free_router_prompt_uses_selected_whatsapp_language(self):
        response = MagicMock()
        response.json.return_value = {
            "choices": [{"message": {"content": "የግጦሽ ምልክቱ እየተሻሻለ ነው።"}}]
        }
        session = MagicMock()
        session.post.return_value = response

        format_ward_pasture_summary(
            self.summary,
            ward_label="Dukana",
            language="am",
            api_key="test-key",
            session=session,
        )

        prompt = session.post.call_args.kwargs["json"]["messages"][0]["content"]
        self.assertIn("plain Amharic", prompt)

    def test_missing_key_uses_deterministic_text_without_calling_openrouter(self):
        session = MagicMock()

        text = format_ward_pasture_summary(
            self.summary,
            ward_label="Dukana",
            api_key="",
            session=session,
        )

        session.post.assert_not_called()
        self.assertIn("may be improving", text)
        self.assertIn("not a field assessment", text)

    def test_selected_languages_use_localized_deterministic_summaries(self):
        for language, expected in (("ar", "ملاحظات"), ("am", "የሳተላይት መረጃ")):
            with self.subTest(language=language):
                text = format_ward_pasture_summary(
                    self.summary,
                    ward_label="Dukana",
                    language=language,
                    api_key="",
                )

                self.assertIn(expected, text)
                self.assertNotIn("satellite observations suggest", text)

    def test_openrouter_failure_falls_back_to_deterministic_text(self):
        import requests

        session = MagicMock()
        session.post.side_effect = requests.Timeout()

        with self.assertLogs("apps.geography.services", level="WARNING"):
            text = format_ward_pasture_summary(
                self.summary,
                ward_label="Dukana",
                api_key="test-key",
                session=session,
            )

        self.assertIn("grazing conditions in Dukana may be improving", text)
        self.assertIn("not a field assessment", text)

    def test_insufficient_data_never_calls_openrouter(self):
        session = MagicMock()
        summary = WardPastureSummary(
            status="not_enough_data",
            ward_code="WARD-A",
            series=(self.latest,),
            latest=self.latest,
            previous=None,
            change=None,
            direction=None,
            reason="fewer_than_two_months",
        )

        text = format_ward_pasture_summary(
            summary,
            ward_label="Dukana",
            api_key="test-key",
            session=session,
        )

        session.post.assert_not_called()
        self.assertIn("only one month of satellite observations", text)

    def test_plain_summary_names_only_data_supported_nearby_wards(self):
        comparison = NearbyPastureComparison(
            radius_km=20,
            period="2024-03",
            selected_score=70.5,
            compared_wards=2,
            better_wards=(NearbyPastureWard("W2", "Maikona", 7.4, 82.0),),
        )

        text = format_ward_pasture_summary(
            self.summary,
            ward_label="Dukana",
            nearby=comparison,
            api_key="",
        )

        self.assertIn("grazing conditions in Dukana may be improving", text)
        self.assertIn("Maikona (about 7.4 km)", text)
        self.assertIn("Check pasture, water and route access locally", text)
