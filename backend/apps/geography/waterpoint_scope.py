"""Study-area scope for well and borehole records."""
import json
import math
from functools import lru_cache
from pathlib import Path

from shapely.geometry import Point, shape
from shapely.ops import unary_union


_SCOPED_KINDS = frozenset({"well", "borehole"})


@lru_cache(maxsize=1)
def _marsabit_boundary():
    path = Path(__file__).resolve().parents[2] / "data" / "wards.geojson"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise RuntimeError(f"Unable to load Marsabit County boundary from {path}") from exc

    geometries = [
        shape(feature["geometry"])
        for feature in data.get("features", [])
        if (feature.get("properties") or {}).get("county", "").strip().casefold() == "marsabit"
        and feature.get("geometry")
    ]
    if not geometries:
        raise RuntimeError(f"No Marsabit County ward geometries found in {path}")

    boundary = unary_union(geometries)
    if boundary.is_empty or not boundary.is_valid:
        raise RuntimeError(f"Marsabit County boundary in {path} is empty or invalid")
    return boundary


def is_in_scope_water_point(kind, lon, lat):
    """Keep non-well categories unchanged; constrain wells and boreholes to Marsabit."""
    if str(kind).strip().casefold() not in _SCOPED_KINDS:
        return True
    try:
        lon, lat = float(lon), float(lat)
    except (TypeError, ValueError):
        return False
    if not math.isfinite(lon) or not math.isfinite(lat):
        return False
    return _marsabit_boundary().covers(Point(lon, lat))
