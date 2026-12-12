import json
import logging
import math
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

from django.core.exceptions import RequestDataTooBig
from django.http import HttpResponse, JsonResponse
from django.views.decorators.http import require_POST

logger = logging.getLogger(__name__)

MAX_REQUEST_BYTES = 2_000_000
MAX_FEATURES = 1_000
MAX_BANDS = 8
MAX_COORDINATES = 200_000
MAX_PIXEL_VALUES = 1_000_000
MAX_RASTER_SIDE = 2_048
GDAL_COMMAND_TIMEOUT_SECONDS = 15
FIELD_PATTERN = re.compile(r"^v[0-7]$")


def _coordinates_bbox(coordinates, state):
    if not isinstance(coordinates, list):
        raise ValueError("Geometry coordinates must be arrays.")
    if len(coordinates) >= 2 and all(
        isinstance(value, (int, float)) and not isinstance(value, bool)
        for value in coordinates[:2]
    ):
        lon, lat = coordinates[:2]
        if not (-180 <= lon <= 180) or not (-90 <= lat <= 90) or not math.isfinite(lon) or not math.isfinite(lat):
            raise ValueError("Geometry coordinates must be valid longitude/latitude values.")
        state["count"] += 1
        if state["count"] > MAX_COORDINATES:
            raise ValueError("The map contains too many coordinates to rasterize.")
        state["west"] = min(state["west"], lon)
        state["south"] = min(state["south"], lat)
        state["east"] = max(state["east"], lon)
        state["north"] = max(state["north"], lat)
        return
    for item in coordinates:
        _coordinates_bbox(item, state)


def _parse_feature_collection(payload):
    if not isinstance(payload, dict) or payload.get("type") != "FeatureCollection":
        raise ValueError("A GeoJSON FeatureCollection is required.")
    raw_features = payload.get("features")
    if not isinstance(raw_features, list) or not 1 <= len(raw_features) <= MAX_FEATURES:
        raise ValueError(f"Provide between 1 and {MAX_FEATURES} map features.")

    raw_bands = payload.get("bands")
    if not isinstance(raw_bands, list) or not 1 <= len(raw_bands) <= MAX_BANDS:
        raise ValueError(f"Provide between 1 and {MAX_BANDS} value bands.")
    bands = []
    seen_keys = set()
    for band in raw_bands:
        if not isinstance(band, dict):
            raise ValueError("Each raster band must have a key and label.")
        key, label = band.get("key"), band.get("label")
        if not isinstance(key, str) or not FIELD_PATTERN.fullmatch(key) or key in seen_keys:
            raise ValueError("Raster band keys must be unique values from v0 to v7.")
        if not isinstance(label, str) or not label.strip() or len(label) > 80:
            raise ValueError("Raster band labels must contain 1 to 80 characters.")
        seen_keys.add(key)
        bands.append({"key": key, "label": label.strip()})

    state = {"count": 0, "west": math.inf, "south": math.inf, "east": -math.inf, "north": -math.inf}
    features = []
    for feature in raw_features:
        if not isinstance(feature, dict) or feature.get("type") != "Feature":
            raise ValueError("Every map feature must be a GeoJSON Feature.")
        geometry = feature.get("geometry")
        if not isinstance(geometry, dict) or geometry.get("type") not in {"Polygon", "MultiPolygon"}:
            raise ValueError("Only Polygon and MultiPolygon geometries can be exported.")
        _coordinates_bbox(geometry.get("coordinates"), state)
        properties = feature.get("properties")
        if not isinstance(properties, dict):
            raise ValueError("Each map feature must include value properties.")
        safe_properties = {}
        for band in bands:
            value = properties.get(band["key"])
            if value is None:
                safe_properties[band["key"]] = None
            elif isinstance(value, (int, float)) and not isinstance(value, bool):
                try:
                    number = float(value)
                except OverflowError:
                    raise ValueError(f"Values for {band['key']} must be finite numbers or null.") from None
                if not math.isfinite(number):
                    raise ValueError(f"Values for {band['key']} must be finite numbers or null.")
                safe_properties[band["key"]] = number
            else:
                raise ValueError(f"Values for {band['key']} must be finite numbers or null.")
        features.append({
            "type": "Feature",
            "geometry": {"type": geometry["type"], "coordinates": geometry["coordinates"]},
            "properties": safe_properties,
        })

    if state["west"] >= state["east"] or state["south"] >= state["north"]:
        raise ValueError("The map geometry must cover a non-zero geographic area.")
    return {"type": "FeatureCollection", "features": features}, bands, state


def _raster_dimensions(bounds, band_count):
    west, south, east, north = bounds
    span_x, span_y = east - west, north - south
    target_cells = max(1, MAX_PIXEL_VALUES // band_count)
    aspect = min(MAX_RASTER_SIDE, max(1 / MAX_RASTER_SIDE, span_x / span_y))
    width = max(1, min(MAX_RASTER_SIDE, round(math.sqrt(target_cells * aspect))))
    height = max(1, min(MAX_RASTER_SIDE, target_cells // width))
    while width * height > target_cells:
        if width >= height:
            width -= 1
        else:
            height -= 1
    return width, height


def _export_metadata(raw_metadata):
    if raw_metadata is None:
        return {}
    if not isinstance(raw_metadata, dict):
        raise ValueError("Export metadata must be an object.")
    map_mode = raw_metadata.get("map_mode")
    if map_mode is not None and (
        not isinstance(map_mode, str)
        or map_mode not in {"single", "composite", "overlay", "conflict"}
    ):
        raise ValueError("Map mode metadata is invalid.")
    period = raw_metadata.get("period")
    if period is not None and (not isinstance(period, str) or len(period) > 40):
        raise ValueError("Map period metadata is invalid.")
    visualization = raw_metadata.get("visualization")
    if visualization is not None and not isinstance(visualization, dict):
        raise ValueError("Visualization metadata must be an object.")
    try:
        visualization_json = json.dumps(visualization or {}, separators=(",", ":"), allow_nan=False)
    except (TypeError, ValueError):
        raise ValueError("Visualization metadata must contain JSON-compatible values.") from None
    if len(visualization_json) > 20_000:
        raise ValueError("Visualization metadata is too large.")
    metadata = {"MAP_VISUALIZATION": visualization_json}
    if map_mode is not None:
        metadata["MAP_MODE"] = map_mode
    if period is not None:
        metadata["MAP_PERIOD"] = period
    return metadata


@require_POST
def geotiff_export(request):
    if request.META.get("CONTENT_LENGTH", "").isdigit() and int(request.META["CONTENT_LENGTH"]) > MAX_REQUEST_BYTES:
        return JsonResponse({"error": "The map export request is too large."}, status=413)
    try:
        body = request.body
    except RequestDataTooBig:
        return JsonResponse({"error": "The map export request is too large."}, status=413)
    if len(body) > MAX_REQUEST_BYTES:
        return JsonResponse({"error": "The map export request is too large."}, status=413)
    try:
        payload = json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return JsonResponse({"error": "Request body must contain valid JSON."}, status=400)
    try:
        collection, bands, bounds_state = _parse_feature_collection(payload)
    except ValueError as exc:
        return JsonResponse({"error": str(exc)}, status=400)
    try:
        export_metadata = _export_metadata(payload.get("metadata"))
    except ValueError as exc:
        return JsonResponse({"error": str(exc)}, status=400)
    gdal_create = shutil.which("gdal_create")
    gdal_rasterize = shutil.which("gdal_rasterize")
    if not gdal_create or not gdal_rasterize:
        logger.error("GeoTIFF export unavailable because GDAL command-line tools are missing")
        return JsonResponse({"error": "GeoTIFF export is unavailable on this server."}, status=503)

    west, south, east, north = (
        bounds_state["west"],
        bounds_state["south"],
        bounds_state["east"],
        bounds_state["north"],
    )
    width, height = _raster_dimensions((west, south, east, north), len(bands))

    try:
        with tempfile.TemporaryDirectory(prefix="terra-range-export-") as directory:
            source_path = Path(directory) / "map.geojson"
            raster_path = Path(directory) / "map.tif"
            source_path.write_text(json.dumps(collection, separators=(",", ":")), encoding="utf-8")
            create_command = [
                gdal_create,
                "-of", "GTiff",
                "-outsize", str(width), str(height),
                "-bands", str(len(bands)),
                "-ot", "Float32",
                "-a_srs", "EPSG:4326",
                "-a_ullr", str(west), str(north), str(east), str(south),
                "-burn", "-9999",
                "-a_nodata", "-9999",
            ]
            for index, band in enumerate(bands, start=1):
                create_command.extend(["-mo", f"BAND_{index}={band['label']}"])
            for key, value in export_metadata.items():
                create_command.extend(["-mo", f"{key}={value}"])
            create_command.append(str(raster_path))
            subprocess.run(
                create_command,
                check=True,
                capture_output=True,
                text=True,
                timeout=GDAL_COMMAND_TIMEOUT_SECONDS,
            )

            for index, band in enumerate(bands, start=1):
                rasterize_command = [
                    gdal_rasterize,
                    "-a", band["key"],
                    "-b", str(index),
                    "-where", f"{band['key']} IS NOT NULL",
                    str(source_path),
                    str(raster_path),
                ]
                subprocess.run(
                    rasterize_command,
                    check=True,
                    capture_output=True,
                    text=True,
                    timeout=GDAL_COMMAND_TIMEOUT_SECONDS,
                )

            response = HttpResponse(raster_path.read_bytes(), content_type="image/tiff")
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired, OSError):
        logger.exception("GeoTIFF map export failed")
        return JsonResponse({"error": "GeoTIFF export failed while rasterizing the map."}, status=503)

    response["Content-Disposition"] = 'attachment; filename="terra-range-map.tif"'
    response["Cache-Control"] = "no-store"
    return response
