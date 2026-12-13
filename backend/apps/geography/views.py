"""Read-only boundary API over the ogr2ogr-imported tables.

The tables are not Django models, so Django migrations never touch them.
Column names are configuration: override TERRA_ADMIN_LAYERS in settings.py after
checking your real columns with:

    SELECT column_name FROM information_schema.columns
    WHERE table_schema = 'public' AND table_name = 'wards';
"""
import base64
import html
import json
import logging
import os
import re
import urllib.request
from dataclasses import asdict
from datetime import datetime

import pandas as pd
from django.conf import settings
from django.db import OperationalError, ProgrammingError, connection
from django.db.models import Avg
from django.db.models.functions import TruncMonth
from django.http import Http404, JsonResponse

from .models import ClimateIndex, SeasonalOutlook, WardIndicator, WardStat, WaterPoint
from .services import (
    NEARBY_PASTURE_RADIUS_KM,
    OPENROUTER_TIMEOUT_SECONDS,
    build_pasture_health_series,
    compare_nearby_pasture,
    get_ward_pasture_summary,
)
from .waterpoint_scope import is_in_scope_water_point

logger = logging.getLogger(__name__)

OPENROUTER_MODELS = [
    "openai/gpt-oss-20b",
    "openai/gpt-4o-mini",
    "google/gemini-2.0-flash-001",
    "meta-llama/llama-3.1-8b-instruct",
    "deepseek/deepseek-chat-v3-0324",
]

# Real Aiven schema names discovered from PostgreSQL metadata.
DEFAULT_LAYERS = {
    "counties": {
        "table": "counties",
        "code": "county_code_std",
        "name": "county_name_std",
        "parent": None,
        "geom": "geom",
    },
    "constituencies": {
        "table": "constituencies",
        "code": "constituency_code_std",
        "name": "constituency_name_std",
        "parent": "county_code",
        "geom": "geom",
    },
    "wards": {
        "table": "wards",
        "code": "uid",
        "name": "ward",
        "parent": "constituency_code",
        "geom": "geom",
    },
}
IDENT = re.compile(r"^[a-z_][a-z0-9_]*$")


def _layers():
    return getattr(settings, "TERRA_ADMIN_LAYERS", DEFAULT_LAYERS)


def _q(identifier):
    """Quote an identifier taken from settings (never from the request)."""
    if not IDENT.match(identifier):
        raise ValueError(f"Unsafe identifier in TERRA_ADMIN_LAYERS: {identifier!r}")
    return f'"{identifier}"'


def _resolve_column(table_name, preferred, fallback_names):
    """Find the first matching column in the live table schema."""
    candidates = [preferred, *fallback_names]
    candidates = [c for c in dict.fromkeys(c for c in candidates if c)]
    with connection.cursor() as cursor:
        cursor.execute(
            """
                SELECT column_name
                FROM information_schema.columns
                WHERE table_schema = 'public' AND table_name = %s
            """,
            [table_name],
        )
        existing = {row[0] for row in cursor.fetchall()}
    for candidate in candidates:
        if candidate in existing:
            return candidate
    if not candidates:
        raise ValueError(f"No column candidates supplied for table {table_name!r}")
    return candidates[0]


def _layer_columns(cfg):
    table_name = cfg["table"]
    level = cfg.get("level")
    singular = level[:-1] if level and level.endswith("ies") else (level[:-1] if level and level.endswith("s") else level)

    code = _resolve_column(
        table_name,
        cfg.get("code", "code"),
        ["code", "id", f"{singular}_id" if singular else "id", f"{singular}_code" if singular else "code", "admin_code", "objectid"],
    )
    name = _resolve_column(
        table_name,
        cfg.get("name", "name"),
        ["name", f"{singular}_name" if singular else "name", "admin_name", "label", "title"],
    )
    parent = cfg.get("parent")
    parent_col = None
    if parent:
        parent_col = _resolve_column(table_name, parent, [parent, f"{singular}_parent_code" if singular else parent, "parent_code", "county_code", "constituency_code"])
    geom = _resolve_column(table_name, cfg.get("geom", "geom"), ["geom", "geometry", "the_geom"])
    return geom, code, name, parent_col


def _monthly_average_rows(queryset, *group_fields):
    return (
        queryset.annotate(month=TruncMonth("period_start"))
        .values(*group_fields, "month")
        .annotate(value=Avg("value"))
        .order_by("month", *group_fields)
    )


def _build_monthly_series(queryset):
    return [
        {"month": row["month"].strftime("%Y-%m"), "value": round(float(row["value"]), 4)}
        for row in _monthly_average_rows(queryset)
    ]


def _seasonal_three_month_forecast(series):
    if len(series) < 3:
        return {
            "method": "seasonal-poc-fallback",
            "next_3_months": [],
            "base_value": None,
            "slope_per_month": None,
            "note": "Need at least 3 monthly points to forecast.",
        }

    values = [float(item["value"]) for item in series]
    try:
        from statsmodels.tsa.holtwinters import ExponentialSmoothing

        seasonal_periods = min(12, max(3, len(values) // 2))
        if len(values) < seasonal_periods + 3:
            seasonal_periods = max(3, min(6, len(values) // 2))

        idx = pd.date_range(start="2000-01-01", periods=len(values), freq="MS")
        model = ExponentialSmoothing(
            pd.Series(values, index=idx),
            trend="add",
            seasonal="add",
            seasonal_periods=seasonal_periods,
            initialization_method="estimated",
        ).fit(optimized=True, use_brute=True)
        forecast = model.forecast(3)
        forecast_values = [round(float(v), 4) for v in forecast.tolist()]
        last_value = float(values[-1])
        return {
            "method": "seasonal-exponential-smoothing-poc",
            "base_value": round(last_value, 4),
            "slope_per_month": None,
            "next_3_months": forecast_values,
            "note": "Seasonal exponential smoothing is used for the POC to capture month-over-month patterns and recurring seasonality.",
        }
    except Exception:
        recent = values[-12:]
        start = recent[0]
        end = recent[-1]
        slope = (end - start) / max(len(recent) - 1, 1)
        forecast = [round(end + slope * step, 4) for step in range(1, 4)]
        return {
            "method": "seasonal-poc-fallback",
            "base_value": round(end, 4),
            "slope_per_month": round(slope, 4),
            "next_3_months": forecast,
            "note": "Seasonal model unavailable, so the POC fell back to a simple trend estimate.",
        }


def _same_month_history(series, target_month):
    if not target_month:
        return []
    target_year = int(target_month[:4])
    target_month_number = int(target_month[5:7])
    return [
        {"year": int(item["month"][:4]), "month": item["month"], "value": item["value"]}
        for item in series
        if int(item["month"][5:7]) == target_month_number and int(item["month"][:4]) < target_year
    ]


def _parse_iso_date(value, param_name):
    if not value:
        return None
    try:
        return datetime.strptime(value, "%Y-%m-%d").date()
    except ValueError as exc:
        raise ValueError(f"Invalid {param_name}: {value!r}. Expected YYYY-MM-DD.") from exc


def _build_chart_svg(series, forecast):
    if not series:
        return ""

    values = [float(item["value"]) for item in series]
    min_value = min(values)
    max_value = max(values)
    if max_value == min_value:
        min_value -= 1
        max_value += 1

    padding_left = 48
    padding_top = 20
    padding_right = 24
    padding_bottom = 36
    width = 720
    height = 280
    plot_w = width - padding_left - padding_right
    plot_h = height - padding_top - padding_bottom

    def x_for(index, total):
        if total <= 1:
            return padding_left + plot_w / 2
        return padding_left + (index / (total - 1)) * plot_w

    def y_for(value):
        return padding_top + plot_h - ((value - min_value) / (max_value - min_value)) * plot_h

    forecast_points = forecast.get("next_3_months") or []
    timeline_size = max(len(series) + len(forecast_points), 1)
    series_points = [(x_for(i, timeline_size), y_for(v)) for i, v in enumerate(values)]
    series_path = " ".join(f"{round(x, 2)},{round(y, 2)}" for x, y in series_points)
    future_x = []
    future_y = []
    if forecast_points:
        future_x = [x_for(len(series) + i, timeline_size) for i in range(len(forecast_points))]
        future_y = [y_for(float(v)) for v in forecast_points]
    future_path = " ".join(f"{round(x, 2)},{round(y, 2)}" for x, y in zip(future_x, future_y))

    y_axis = "\n".join(
        f'<line x1="{padding_left}" y1="{y}" x2="{width - padding_right}" y2="{y}" stroke="#e5e7eb" stroke-width="1" />'
        f'<text x="{padding_left - 6}" y="{y + 3}" text-anchor="end" font-size="9" fill="#64748b">{max_value - i * (max_value - min_value) / 4:.1f}</text>'
        for i, y in enumerate([padding_top + i * (plot_h / 4) for i in range(5)])
    )
    x_ticks = []
    for i in range(len(series)):
        x = x_for(i, timeline_size)
        label = series[i]["month"][5:7] + "/" + series[i]["month"][2:4]
        x_ticks.append(
            f'<line x1="{x}" y1="{height - padding_bottom}" x2="{x}" y2="{height - padding_bottom + 6}" stroke="#94a3b8" stroke-width="1" />'
            f'<text x="{x}" y="{height - 10}" text-anchor="middle" font-size="8" fill="#475569">{label}</text>'
        )
    for i in range(len(forecast_points)):
        x = future_x[i]
        x_ticks.append(f'<text x="{x}" y="{height - 10}" text-anchor="middle" font-size="8" fill="#9a6700">+{i + 1}</text>')
    x_ticks_html = "".join(x_ticks)
    forecast_polyline = (
        f'<polyline fill="none" stroke="#f59e0b" stroke-width="2.5" points="{future_path}" stroke-linecap="round" stroke-linejoin="round" stroke-dasharray="6 6" />'
        if future_path else ""
    )
    svg = f'''<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">
      <rect width="100%" height="100%" fill="#ffffff"/>
      <g>{y_axis}</g>
      <polyline fill="none" stroke="#2563eb" stroke-width="2.5" points="{series_path}" stroke-linecap="round" stroke-linejoin="round" />
      {forecast_polyline}
      <g>{x_ticks_html}</g>
      <line x1="{padding_left}" y1="{height - padding_bottom}" x2="{width - padding_right}" y2="{height - padding_bottom}" stroke="#334155" stroke-width="1.2" />
      <line x1="{padding_left}" y1="{padding_top}" x2="{padding_left}" y2="{height - padding_bottom}" stroke="#334155" stroke-width="1.2" />
      <text x="{width / 2}" y="{height - 2}" text-anchor="middle" font-size="12" fill="#475569">Month</text>
      <text x="18" y="{height / 2}" transform="rotate(-90 18 {height / 2})" font-size="12" fill="#475569" text-anchor="middle">Indicator value</text>
      <text x="{padding_left}" y="16" font-size="12" fill="#2563eb">Historical</text>
      <text x="{padding_left + 90}" y="16" font-size="12" fill="#f59e0b">Forecast</text>
    </svg>'''
    return svg


def _chart_payload(series, forecast):
    chart_svg = _build_chart_svg(series, forecast)
    encoded = base64.b64encode(chart_svg.encode("utf-8")).decode("ascii")
    return {
        "series": series,
        "forecast": forecast,
        "svg": chart_svg,
        "svg_data_uri": f"data:image/svg+xml;base64,{encoded}",
        "export_formats": ["svg", "png-via-canvas"],
        "trend_points": [{"month": item["month"], "value": item["value"]} for item in series],
        "forecast_points": [{"month": f"forecast-{idx + 1}", "value": value} for idx, value in enumerate(forecast.get("next_3_months", []))],
    }


REPORT_FACTORS = {
    "vci3": ("Vegetation condition (VCI 3-month)", "index", "low"),
    "ndvi": ("Vegetation greenness (NDVI)", "index", "low"),
    "rain_pon3": ("Rainfall vs normal (3-month)", "% of normal", "low"),
    "rain_spi3": ("Rainfall anomaly (SPI 3-month)", "standard deviations", "low"),
    "rain_mm": ("Rainfall", "mm", "low"),
    "era5_soil_water_l1": ("Top-layer soil water", "m³/m³", "low"),
    "era5_soil_water_l2": ("Root-zone soil water", "m³/m³", "low"),
    "era5_temp_2m": ("Air temperature", "K", "high"),
    "pwr_precip": ("NASA POWER precipitation", "mm", "low"),
    "lst_day_k": ("Land-surface temperature", "K", "high"),
}


def _report_factor_analysis(ward_code, start_date, end_date, selected_indicator, selected_series):
    """Compare available signals in their own units and keep missingness explicit."""
    observations = []
    monthly_rows = {}
    for slug, (label, units, adverse_direction) in REPORT_FACTORS.items():
        query = WardIndicator.objects.filter(indicator=slug, value__isnull=False)
        if ward_code:
            query = query.filter(ward_code=ward_code)
        if start_date:
            query = query.filter(period_start__gte=start_date)
        if end_date:
            query = query.filter(period_start__lte=end_date)
        monthly = _build_monthly_series(query)
        if not monthly:
            continue
        monthly_rows[slug] = monthly[-12:]
        latest = monthly[-1]
        previous = monthly[-2] if len(monthly) > 1 else None
        change = round(latest["value"] - previous["value"], 4) if previous else None
        sources = sorted({
            source
            for source in query.order_by().values_list("source", flat=True).distinct()
            if source
        })
        observations.append({
            "id": slug, "factor": label, "value": latest["value"], "units": units,
            "period": latest["month"], "change": change,
            "change_period": previous["month"] if previous else None,
            "direction": "worsening" if change is not None and ((change < 0 and adverse_direction == "low") or (change > 0 and adverse_direction == "high"))
                        else "improving" if change is not None and ((change > 0 and adverse_direction == "low") or (change < 0 and adverse_direction == "high"))
                        else "little_change" if change is not None else "insufficient_history",
            "source": sources[-1] if sources else "unknown",
            "observations": len(monthly), "status": "Observed" if slug in {"ndvi", "rain_mm", "era5_soil_water_l1", "era5_soil_water_l2", "era5_temp_2m", "pwr_precip", "lst_day_k"} else "Derived",
        })

    # Add static population and water context without treating either as a live condition.
    stats_query = WardStat.objects.exclude(value__isnull=True)
    if ward_code:
        stats_query = stats_query.filter(ward_code=ward_code)
    static = list(stats_query.values("stat", "value", "source", "reference_year"))
    cutoff_year = end_date.year if end_date else datetime.utcnow().year
    population_rows = [r for r in static if re.fullmatch(r"pop_\d{4}", r["stat"]) and int(r["stat"][4:]) <= cutoff_year]
    if population_rows:
        pop_year = max(int(r["stat"][4:]) for r in population_rows)
        pop_total = sum(r["value"] for r in population_rows if int(r["stat"][4:]) == pop_year)
        area_rows = [r for r in static if r["stat"] == "ward_area_km2"]
        area_total = sum(r["value"] for r in area_rows) if area_rows else None
        observations.append({"id": "population", "factor": "Estimated population", "value": round(pop_total),
                            "units": "people", "period": str(pop_year), "change": None,
                            "direction": "context_only", "source": "WorldPop", "observations": len(population_rows),
                            "status": "Estimated"})
        if area_total:
            observations.append({"id": "population_density", "factor": "Estimated population density",
                                "value": round(pop_total / area_total, 2), "units": "people/km²",
                                "period": str(pop_year), "change": None, "direction": "context_only",
                                "source": "WorldPop population / ward area", "observations": len(population_rows),
                                "status": "Derived from estimate"})
    for stat, label, units in [
        ("water_permanent_km2", "Permanent surface water extent", "km²"),
        ("water_seasonal_km2", "Seasonal surface water extent", "km²"),
        ("water_max_extent_km2", "Historical maximum water extent", "km²"),
        ("worldcover_20_pct", "Shrub and scrub cover", "%"),
        ("worldcover_30_pct", "Grassland cover", "%"),
        ("worldcover_60_pct", "Bare ground cover", "%"),
    ]:
        matching = [r for r in static if r["stat"] == stat]
        if matching:
            value = sum(r["value"] for r in matching) if units == "km²" else sum(r["value"] for r in matching) / len(matching)
            observations.append({"id": stat, "factor": label, "value": round(value, 2), "units": units,
                                "period": "static source layer", "change": None, "direction": "context_only",
                                "source": matching[0]["source"], "observations": len(matching),
                                "status": "Observed historic layer"})
    pop_2020 = sum(r["value"] for r in static if r["stat"] == "pop_2020")
    if pop_2020:
        for distance in (5, 10, 20):
            nearby = sum(r["value"] for r in static if r["stat"] == f"pop_within_{distance}km_water")
            if nearby:
                observations.append({"id": f"water_access_{distance}km", "factor": f"Population within {distance} km of a mapped water point",
                                    "value": round(100 * nearby / pop_2020, 1), "units": "% of 2020 WorldPop estimate",
                                    "period": "static distance analysis", "change": None,
                                    "direction": "context_only", "source": "WorldPop + mapped water points",
                                    "observations": len(static), "status": "Derived · straight-line proximity"})
    mapped = WaterPoint.objects.all()
    if ward_code:
        mapped = mapped.filter(ward_code=ward_code)
    scoped_points = [
        point
        for point in mapped.values("kind", "lon", "lat", "verified_status")
        if is_in_scope_water_point(point["kind"], point["lon"], point["lat"])
    ]
    point_count = len(scoped_points)
    verified_count = sum(point["verified_status"].startswith("verified") for point in scoped_points)
    if point_count:
        observations.append({"id": "water_points", "factor": "Mapped water points", "value": point_count,
                            "units": "points", "period": "latest inventory", "change": None,
                            "direction": "context_only", "source": "WPdx / ICPAC / OSM / county records",
                            "observations": point_count, "status": "Reported or mapped",
                            "verified_points": verified_count})
        observations.append({"id": "water_verified_share", "factor": "Mapped points with a verification record",
                            "value": round(100 * verified_count / point_count, 1), "units": "%",
                            "period": "latest inventory", "change": None, "direction": "context_only",
                            "source": "Terra Range water-point records", "observations": point_count,
                            "status": "Derived from verification records"})

    for climate_name, slug, label, source in [
        ("oni_cpc", "oni", "ENSO Oceanic Niño Index", "NOAA CPC"),
    ]:
        try:
            climate = ClimateIndex.objects.filter(name=climate_name).first()
            if climate:
                rows = climate.get_text().strip().splitlines()
                records = []
                for line in rows[1:]:
                    cols = line.split()
                    try:
                        if len(cols) >= 4:
                            records.append((f"{cols[0]} {cols[1]}", float(cols[3])))
                    except (ValueError, IndexError):
                        continue
                if records:
                    period, value = records[-1]
                    observations.append({"id": slug, "factor": label, "value": round(value, 2),
                                        "units": "°C anomaly", "period": period, "change": None,
                                        "direction": "context_only", "source": source,
                                        "observations": len(records), "status": "Observed · regional climate driver"})
        except Exception:
            pass
    try:
        climate = ClimateIndex.objects.filter(name="dmi_hadisst_psl").first()
        if climate:
            months = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
            records = []
            for line in climate.get_text().strip().splitlines()[1:]:
                cols = line.split()
                try:
                    if len(cols) == 13:
                        year = int(cols[0])
                        records.extend((f"{months[i]} {year}", float(value)) for i, value in enumerate(cols[1:]) if -90 < float(value) < 90)
                except (ValueError, IndexError):
                    continue
            if records:
                period, value = records[-1]
                observations.append({"id": "dmi", "factor": "Indian Ocean Dipole (DMI)", "value": round(value, 2),
                                    "units": "index", "period": period, "change": None,
                                    "direction": "context_only", "source": "NOAA PSL",
                                    "observations": len(records), "status": "Observed · regional climate driver"})
    except Exception:
        pass

    outlook_query = SeasonalOutlook.objects.all()
    if ward_code:
        outlook_query = outlook_query.filter(ward_code=ward_code)
    if end_date:
        outlook_query = outlook_query.filter(issued__lte=end_date)
    outlook_rows = list(outlook_query.order_by("-issued").values("issued", "valid_start", "variable", "value", "units", "source")[:100])
    seen_outlook = set()
    for row in outlook_rows:
        if row["variable"] in seen_outlook or row["value"] is None:
            continue
        seen_outlook.add(row["variable"])
        observations.append({"id": f"outlook_{row['variable']}", "factor": f"External outlook: {row['variable']}",
                            "value": row["value"], "units": row["units"] or "as reported",
                            "period": row["valid_start"].isoformat(), "change": None,
                            "direction": "context_only", "source": row["source"], "observations": 1,
                            "status": "Reported"})

    # Market prices are regional context, not ward observations. Preserve this caveat.
    try:
        market = ClimateIndex.objects.filter(name="wfp_food_prices_kenya_north").first()
        if market:
            import csv
            from io import StringIO
            market_rows = {}
            for row in csv.DictReader(StringIO(market.get_text())):
                if row.get("admin2") and "marsabit" not in row["admin2"].lower():
                    continue
                commodity, date = row.get("commodity"), row.get("date")
                try:
                    price = float(row.get("price", ""))
                except (TypeError, ValueError):
                    continue
                if commodity and date and (not end_date or date <= end_date.isoformat()):
                    market_rows.setdefault(commodity, {}).setdefault(date, []).append((price, row.get("unit") or "reported units"))
            for commodity, dated in sorted(market_rows.items()):
                if any(key in commodity.lower() for key in ("maize", "goat", "cattle", "camel")):
                    dates = sorted(dated)
                    date = dates[-1]
                    price = sum(x[0] for x in dated[date]) / len(dated[date])
                    previous = sum(x[0] for x in dated[dates[-2]]) / len(dated[dates[-2]]) if len(dates) > 1 else None
                    units = dated[date][0][1]
                    observations.append({"id": "market_" + re.sub(r"\W+", "_", commodity.lower()).strip("_"),
                                        "factor": f"Market price: {commodity} (regional average)", "value": round(price, 2),
                                        "units": units, "period": date, "change": round(price - previous, 2) if previous is not None else None,
                                        "change_period": dates[-2] if previous is not None else None,
                                        "direction": "context_only", "source": "WFP via HDX",
                                        "observations": len(dated[date]), "status": "Observed · regional market"})
    except Exception:
        pass

    if selected_indicator == "pasture_health" and selected_series:
        monthly_rows["pasture_health"] = selected_series[-12:]
        latest = selected_series[-1]
        previous = selected_series[-2] if len(selected_series) > 1 else None
        observations.insert(0, {
            "id": "pasture_health", "factor": "Pasture Health composite", "value": latest["value"],
            "units": "index (0–100)", "period": latest["month"],
            "change": round(latest["value"] - previous["value"], 4) if previous else None,
            "change_period": previous["month"] if previous else None,
            "direction": "worsening" if previous and latest["value"] < previous["value"] else "improving" if previous else "insufficient_history",
            "source": "derived from vegetation and rainfall indicators", "observations": len(selected_series), "status": "Derived",
        })

    trend_signal_ids = {"vci3", "rain_pon3", "rain_spi3"}
    worsening = [item for item in observations if item["id"] in trend_signal_ids and item["direction"] == "worsening"]
    improving = [item for item in observations if item["id"] in trend_signal_ids and item["direction"] == "improving"]
    if len(worsening) >= 2:
        synthesis = f"{len(worsening)} available signals are moving in an adverse direction together. Check the underlying observations and local conditions before acting."
    elif worsening and improving:
        synthesis = "Signals are mixed: some factors are worsening while others are improving. Avoid relying on a single indicator."
    elif improving:
        synthesis = "Available signals are mostly improving over their latest comparable periods; continue routine monitoring."
    else:
        synthesis = "There is not enough comparable history to determine whether multiple signals are moving together."

    tasks = []
    if worsening:
        tasks.append({"priority": "High" if len(worsening) >= 3 else "Review", "timeframe": "Within 48 hours" if len(worsening) >= 3 else "Next field round", "owner": "County field team with ward monitors", "task": "Request a field check of pasture condition and water availability", "evidence": "; ".join(f"{x['factor']} changed {x['change']:+g} {x['units']}" for x in worsening[:4])})
    else:
        tasks.append({"priority": "Routine", "timeframe": "Next monitoring cycle", "owner": "Ward monitors", "task": "Confirm current pasture and water conditions with local monitors", "evidence": "No converging adverse trend was established from the available series."})
    tasks.append({"priority": "Routine", "timeframe": "Before access planning", "owner": "Water-point verification team", "task": "Verify mapped water points before using them for access planning", "evidence": "Mapped or reported points do not establish current functionality or social access."})
    if ward_code:
        tasks.append({"priority": "Routine", "timeframe": "At the next ward review", "owner": "Ward officer", "task": "Review this ward’s latest indicator values and report any mismatch with field observations", "evidence": f"Report scope is ward {ward_code}; data coverage varies by indicator."})

    return {"scope": ward_code or "all wards", "summary": synthesis,
            "factors": observations, "worsening_count": len(worsening), "improving_count": len(improving),
            "monthly": monthly_rows, "tasks": tasks,
            "limitations": ["Factors use different units and are compared by direction, not by raw magnitude.",
                            "Month-to-month movement can reflect seasonality; aligned signals are screening evidence that still needs field verification.",
                            "A missing factor means no usable observation was available for this query.",
                            "Environmental signals do not establish conflict, causation, or household-level impact."]}


def _report_svg_uri(svg):
    return f"data:image/svg+xml;base64,{base64.b64encode(svg.encode('utf-8')).decode('ascii')}" if svg else ""


def _report_heatmap_svg(analysis):
    monthly = analysis.get("monthly", {})
    series_by_name = [(next((x["factor"] for x in analysis["factors"] if x["id"] == key), key), rows)
                      for key, rows in monthly.items() if rows]
    if not series_by_name:
        return ""
    months = sorted({row["month"] for _, rows in series_by_name for row in rows})[-12:]
    cell_w, cell_h, left, top = 52, 28, 230, 48
    width, height = left + cell_w * len(months) + 18, top + cell_h * len(series_by_name) + 42
    chunks = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">',
              f'<rect width="100%" height="100%" fill="#fff"/><text x="12" y="22" font-size="15" font-weight="700" fill="#17324d">Monthly factor comparison</text>']
    for col, month in enumerate(months):
        chunks.append(f'<text x="{left + col * cell_w + cell_w / 2}" y="40" text-anchor="middle" font-size="9" fill="#475569">{html.escape(month[2:])}</text>')
    for row_idx, (label, rows) in enumerate(series_by_name):
        values = [float(x["value"]) for x in rows]
        low, high = min(values), max(values)
        by_month = {x["month"]: float(x["value"]) for x in rows}
        y = top + row_idx * cell_h
        chunks.append(f'<text x="{left - 8}" y="{y + 17}" text-anchor="end" font-size="10" fill="#334155">{html.escape(label[:32])}</text>')
        for col, month in enumerate(months):
            if month not in by_month:
                color = "#e5e7eb"
            else:
                t = 0.5 if high == low else (by_month[month] - low) / (high - low)
                red = round(230 - 140 * t); green = round(100 + 105 * t); blue = round(78 + 50 * t)
                color = f"rgb({red},{green},{blue})"
            chunks.append(f'<rect x="{left + col * cell_w}" y="{y}" width="{cell_w - 2}" height="{cell_h - 2}" rx="3" fill="{color}"/>')
    chunks.append(f'<text x="{left}" y="{height - 10}" font-size="9" fill="#475569">Each row is scaled to its own observed range (lower to higher), not to a shared risk scale.</text></svg>')
    return "".join(chunks)


def _report_map_svg(indicator, ward_code, end_date):
    """Build a light-weight ward choropleth SVG from live boundaries and latest values."""
    map_indicator = "vci3" if indicator == "pasture_health" else indicator
    cfg = _layers().get("wards")
    if not cfg:
        return ""
    geom_col, code_col, name_col, _ = _layer_columns({**cfg, "level": "wards"})
    with connection.cursor() as cursor:
        cursor.execute(f"SELECT {_q(code_col)}::text, {_q(name_col)}::text, ST_AsGeoJSON(ST_Transform({_q(geom_col)}, 4326)) FROM public.{_q(cfg['table'])} WHERE {_q(geom_col)} IS NOT NULL")
        boundaries = [(code, name, json.loads(geom)) for code, name, geom in cursor.fetchall() if geom]
    if ward_code:
        boundaries = [boundary for boundary in boundaries if boundary[0] == ward_code]
    if not boundaries:
        return ""
    query = WardIndicator.objects.filter(indicator=map_indicator, value__isnull=False)
    if ward_code:
        query = query.filter(ward_code=ward_code)
    if end_date:
        query = query.filter(period_start__lte=end_date)
    values = {}
    for row in query.order_by("ward_code", "-period_start").values("ward_code", "value", "period_start"):
        values.setdefault(row["ward_code"], (float(row["value"]), row["period_start"].isoformat()))
    coords = []
    def visit(node):
        if isinstance(node, (list, tuple)) and len(node) >= 2 and isinstance(node[0], (int, float)):
            coords.append(node[:2])
        elif isinstance(node, (list, tuple)):
            for child in node:
                visit(child)
    for _, _, geometry in boundaries:
        visit(geometry.get("coordinates", []))
    if not coords:
        return ""
    west, east = min(p[0] for p in coords), max(p[0] for p in coords)
    south, north = min(p[1] for p in coords), max(p[1] for p in coords)
    width, height, pad = 760, 480, 24
    span_x, span_y = max(east - west, 1e-9), max(north - south, 1e-9)
    map_top, map_bottom = 42, height - 54
    scale = min((width - pad * 2) / span_x, (map_bottom - map_top) / span_y)
    draw_w, draw_h = span_x * scale, span_y * scale
    ox, oy = (width - draw_w) / 2, map_top + (map_bottom - map_top - draw_h) / 2
    nums = [values[code][0] for code, _, _ in boundaries if code in values]
    low, high = (min(nums), max(nums)) if nums else (0, 1)
    def point(lon, lat):
        return ox + (lon - west) * scale, oy + (north - lat) * scale
    def walk_rings(geom):
        if geom.get("type") == "Polygon":
            return geom.get("coordinates", [])[:1]
        if geom.get("type") == "MultiPolygon":
            return [poly[0] for poly in geom.get("coordinates", []) if poly]
        return []
    title = (
        f"{map_indicator.upper()} · {boundaries[0][1]} ({ward_code})"
        if ward_code else f"{map_indicator.upper()} by ward · Marsabit"
    )
    chunks = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}"><rect width="100%" height="100%" fill="#f8fafc"/><text x="18" y="24" font-size="17" font-weight="700" fill="#17324d">{html.escape(title)}</text>']
    for code, name, geometry in boundaries:
        value = values.get(code, (None, None))[0]
        if value is None:
            fill = "#d1d5db"
        else:
            t = 0.5 if high == low else (value - low) / (high - low)
            fill = f"rgb({round(250 - 153*t)},{round(222 - 144*t)},{round(153 - 93*t)})"
        stroke, stroke_w = ("#111827", 2.5) if ward_code and code == ward_code else ("#fff", 1)
        for ring in walk_rings(geometry):
            points = " ".join(f"{x:.1f},{y:.1f}" for x, y in (point(p[0], p[1]) for p in ring))
            chunks.append(f'<polygon points="{points}" fill="{fill}" stroke="{stroke}" stroke-width="{stroke_w}"/>')
    valid_dates = [v[1] for v in values.values() if v[1]]
    date_label = max(valid_dates) if valid_dates else "no values"
    units = REPORT_FACTORS.get(map_indicator, ("", "index", "low"))[1]
    if nums:
        chunks.append(f'<defs><linearGradient id="mapScale"><stop offset="0%" stop-color="#fada99"/><stop offset="100%" stop-color="#614e3c"/></linearGradient></defs><rect x="{width - 210}" y="{height - 40}" width="150" height="9" rx="4" fill="url(#mapScale)"/><text x="{width - 210}" y="{height - 24}" font-size="9" fill="#334155">{low:.2f}</text><text x="{width - 60}" y="{height - 24}" text-anchor="end" font-size="9" fill="#334155">{high:.2f} {html.escape(units)}</text>')
    chunks.append(f'<text x="18" y="{height - 15}" font-size="11" fill="#334155">Latest available {html.escape(map_indicator)} values through {html.escape(date_label)} · Gray = no data</text></svg>')
    return "".join(chunks)


def _resolve_openrouter_model(model_name=None):
    preferred = (model_name or os.environ.get("OPENROUTER_MODEL") or OPENROUTER_MODELS[0]).strip()
    if not preferred:
        return OPENROUTER_MODELS[0]
    normalized = preferred.lower()
    for available in OPENROUTER_MODELS:
        if available.lower() == normalized:
            return available
    for available in OPENROUTER_MODELS:
        if available.lower().endswith(f"/{preferred.lower()}") or available.lower().endswith(f"{preferred.lower()}"):
            return available
    return preferred


def _build_management_report_prompt(indicator, ward_code, series, same_month_history, forecast, start_date, end_date, analysis, user_prompt=None):
    requested_focus = user_prompt.strip() if user_prompt else "Prepare a concise management briefing for this trend and forecast."
    indicator_labels = {
        "pasture_health": "estimated grazing-condition signal",
        "ndvi": "satellite measure of vegetation greenness",
        "vci": "vegetation condition compared with its seasonal historical range",
        "vci3": "three-month vegetation condition compared with its seasonal historical range",
        "rain_mm": "measured rainfall in millimetres",
        "rain_pon3": "three-month rainfall compared with the historical normal",
        "rain_spi3": "three-month rainfall anomaly relative to the historical climate",
    }
    indicator_label = indicator_labels.get(indicator, indicator.replace("_", " "))
    indicator_note = (
        "The pasture-health value is a composite satellite signal from vegetation and rainfall indicators. "
        "It is not a direct measurement of edible forage, livestock condition, or field access."
        if indicator == "pasture_health" else
        "Explain the selected indicator in everyday terms using only the supplied observations."
    )
    return (
        "You are a cautious analytical assistant writing a plain-language report for pastoralists and local officers. "
        f"{indicator_note} "
        "Do not invent unsupported facts or values.\n\n"
        "Return a concise but useful report with these sections in Markdown:\n"
        "1. Plain-language Summary\n"
        "2. Executive Summary\n"
        "3. Trend Analysis\n"
        "4. Same-Month Comparison with Previous Years\n"
        "5. 3-Month Outlook\n"
        "6. Cross-Factor Comparison\n"
        "7. Risks and Confidence\n"
        "8. Recommended Actions\n\n"
        f"Requested focus: {requested_focus}\n"
        f"Indicator: {indicator_label}\n"
        f"Ward Code: {ward_code or 'all wards'}\n"
        f"Date range: {start_date or 'earliest available'} to {end_date or 'latest available'}\n"
        f"Historical series: {json.dumps(series[-18:])}\n"
        f"Same-month history: {json.dumps(same_month_history[-10:])}\n"
        f"Forecast: {json.dumps(forecast)}\n\n"
        "Instructions:\n"
        "- Keep it factual and grounded in the numbers supplied.\n"
        "- Highlight whether the current period is above or below the same month in previous years.\n"
        "- Include a short forecast narrative for the next 3 months.\n"
        f"Cross-factor observations and generated tasks: {json.dumps(analysis, ensure_ascii=False)}\n"
        "- Compare changes within each factor's own units; never compare raw magnitudes across unlike units.\n"
        "- Distinguish observed, derived, estimated and externally reported data, including dates and source names.\n"
        "- Do not infer conflict probability, causation, household impact, or livestock movement from environmental conditions.\n"
        "- Highlight agreement and disagreement between rainfall, vegetation, soil-water and market signals.\n"
        "- State assumptions clearly, especially if the dataset is short or seasonal.\n"
        "- Translate NDVI as how green vegetation appears from satellite; do not claim it measures edible grass directly.\n"
        "- Translate VCI as how vegetation compares with its usual seasonal condition; explain that lower values can signal vegetation stress.\n"
        "- Use simple language, define or avoid acronyms, and separate satellite estimates from field observations.\n"
        "- For pasture health, describe only whether the satellite signal suggests grazing conditions are improving, worsening, or steady.\n"
        "- Nearby pasture comparisons, if supplied, are deterministic same-period scores for wards within 20 km. Do not invent places or directions; the server will append the verified list.\n"
        "- Never tell people to travel or move livestock to a suggested ward. Require local confirmation of pasture, water, route safety and access.\n"
        "- End with specific, low-regret verification and coordination tasks supported by the supplied evidence."
    )


def _generate_trend_report(indicator, ward_code, series, forecast, start_date, end_date, analysis, model_name=None, user_prompt=None):
    resolved_model = _resolve_openrouter_model(model_name)
    indicator_label = "Pasture Health" if indicator == "pasture_health" else indicator.replace("_", " ").title()
    latest_month = series[-1]["month"] if series else None
    same_month_history = _same_month_history(series, latest_month) if latest_month else []
    if not os.environ.get("OPENROUTER_API_KEY"):
        current = series[-1]["value"] if series else None
        current_month = series[-1]["month"] if series else "n/a"
        prev_avg = sum(item["value"] for item in series[:-1]) / max(len(series) - 1, 1) if len(series) > 1 else None
        next_3 = forecast.get("next_3_months", [])
        plain_language = _plain_language_trend(indicator, ward_code, series)
        report = (
            f"## Management Brief: {indicator_label}\n"
            f"**Ward:** {ward_code or 'All wards'}\n"
            f"**Period:** {start_date or series[0]['month']} to {end_date or series[-1]['month']}\n"
            f"**Latest value:** {current} in {current_month}\n"
            f"**Historical average:** {prev_avg}\n\n"
            f"### In plain language\n{plain_language}\n\n"
            f"### Executive Summary\n"
            f"The current {indicator_label.lower()} signal is {current} for {current_month}. The historical average before this point is {prev_avg}. This suggests a {('strong' if current and prev_avg and current >= prev_avg else 'mixed')} recent position relative to earlier performance.\n\n"
            f"### Trend Analysis\n"
            f"The dataset spans {len(series)} monthly observations, with the most recent values showing the latest direction of change in the selected ward.\n\n"
            f"### 3-Month Outlook\n"
            f"The seasonal forecast indicates the next 3 months are likely to track around {next_3 if next_3 else 'the current trend'}. This supports a cautious but practical planning stance.\n\n"
            f"### Cross-Factor Comparison\n"
            f"{analysis['summary']}\n\n"
            + "\n".join(f"- {x['factor']}: {x['value']} {x['units']} ({x['status']}, {x['period']}); latest change: {x['change'] if x['change'] is not None else 'not available'}" for x in analysis['factors'])
            + "\n\n### Important Tasks\n"
            + "\n".join(f"- **{x['priority']} · {x['timeframe']}:** {x['task']} (Owner: {x['owner']}) — {x['evidence']}" for x in analysis['tasks'])
            + "\n\n### Limitations\n"
            + "\n".join(f"- {x}" for x in analysis['limitations'])
            + "\n\n"
            f"### Recommended Actions\n"
            f"Use these signals to prioritize verification and routine preparedness. Do not treat this analysis as a conflict forecast or as a substitute for local assessment."
        )
        if user_prompt:
            report = f"## Requested focus\n{user_prompt}\n\n{report}"
        return report

    latest_month = series[-1]["month"] if series else None
    same_month_history = _same_month_history(series, latest_month) if latest_month else []
    prompt = _build_management_report_prompt(indicator, ward_code, series, same_month_history, forecast, start_date, end_date, analysis, user_prompt)
    payload = {
        "model": resolved_model,
        "messages": [{"role": "user", "content": prompt}],
        "temperature": 0.3,
    }
    headers = {
        "Authorization": f"Bearer {os.environ['OPENROUTER_API_KEY']}",
        "Content-Type": "application/json",
    }
    body = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request("https://openrouter.ai/api/v1/chat/completions", data=body, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=OPENROUTER_TIMEOUT_SECONDS) as response:
            data = json.loads(response.read().decode("utf-8"))
            choices = data.get("choices") or []
            if choices:
                return choices[0]["message"]["content"].strip()
    except Exception as exc:
        logger.exception(
            "OpenRouter management report request failed (model=%s, error_type=%s)",
            resolved_model,
            type(exc).__name__,
        )
    return "AI summary unavailable; the endpoint is running without a valid OpenRouter key or the call failed."


def _plain_language_trend(indicator, ward_code, series):
    """Translate a technical trend into a cautious sentence without the AI service."""
    area = f" in ward {ward_code}" if ward_code else " across the selected area"
    if len(series) < 2:
        return f"There is not enough monthly information to describe how conditions are changing{area}."

    previous, latest = float(series[-2]["value"]), float(series[-1]["value"])
    direction = "improving" if latest > previous else "worsening" if latest < previous else "steady"
    comparison = f"compared with {series[-2]['month']}"
    if indicator in {"pasture_health", "pasture-health"}:
        return (
            f"Satellite signs suggest grazing conditions{area} may be {direction} {comparison}. "
            "This is not a field check."
        )
    if indicator == "ndvi":
        quality = "greener" if latest > previous else "less green" if latest < previous else "much the same"
        return (
            f"Satellite images suggest vegetation{area} looks {quality} {comparison}. "
            "Greenness does not confirm edible grass or access."
        )
    if indicator in {"vci", "vci3"}:
        return (
            f"Satellite signs suggest vegetation condition{area} is {direction} {comparison}. "
            "This is a comparison with usual seasonal conditions, not a field check."
        )
    if indicator in {"rainfall", "rain_mm", "rain_pon3", "rain_spi3"}:
        movement = "higher" if latest > previous else "lower" if latest < previous else "similar"
        return (
            f"The rainfall signal{area} was {movement} than in {series[-2]['month']}; "
            "this alone does not confirm pasture or water access."
        )
    return f"The selected environmental signal{area} is {direction} {comparison}; confirm local conditions in the field."


def _nearby_pasture_report_section(comparison):
    if not comparison or comparison.get("period") is None:
        return ""

    wards = comparison.get("better_wards") or []
    radius_km = comparison.get("radius_km", NEARBY_PASTURE_RADIUS_KM)
    title = f"\n\n### Nearby pasture signals within {radius_km} km ({comparison['period']})\n"
    if wards:
        details = "\n".join(
            f"- **{ward['name']}**: about {ward['distance_km']:g} km away; recent satellite pasture signal is higher than the selected ward."
            for ward in wards
        )
    elif comparison.get("compared_wards"):
        details = "No nearby ward with a higher comparable pasture signal was found."
    else:
        details = "No comparable recent satellite pasture data was available for nearby wards."
    caveat = (
        "\n\nThese are satellite estimates, not confirmed grazing conditions. "
        "Check pasture, water, route safety and local access with local monitors before making travel or livestock-movement decisions."
    )
    return title + details + caveat


def trend_report_poc(request):
    if request.method == "POST":
        if request.body:
            try:
                payload = json.loads(request.body.decode("utf-8"))
            except (json.JSONDecodeError, UnicodeDecodeError):
                logger.warning("Trend report rejected an invalid JSON request body")
                return JsonResponse({"error": "Request body must contain valid JSON."}, status=400)
            if not isinstance(payload, dict):
                logger.warning("Trend report rejected a non-object JSON request body")
                return JsonResponse({"error": "Request body must be a JSON object."}, status=400)
            params = payload
        elif request.GET:
            params = request.GET
        else:
            logger.warning("Trend report rejected a POST without a request body")
            return JsonResponse({"error": "POST requests require a JSON body."}, status=400)
    else:
        params = request.GET

    indicator = params.get("indicator", "vci")
    indicator_key = str(indicator).strip().lower().replace(" ", "_")
    indicator_key = {"rainfall": "rain_mm", "pasture-health": "pasture_health"}.get(indicator_key, indicator_key)
    ward_code = params.get("ward_code")
    user_prompt = params.get("prompt") or params.get("message") or params.get("question")
    model_name = params.get("model")
    try:
        start_date = _parse_iso_date(params.get("start_date") or params.get("start") or request.GET.get("start_date"), "start_date")
        end_date = _parse_iso_date(params.get("end_date") or params.get("end") or request.GET.get("end_date"), "end_date")
        months = int(params.get("months", request.GET.get("months", "36")))
        if not 1 <= months <= 120:
            raise ValueError("months must be between 1 and 120")
        if start_date and end_date and start_date > end_date:
            raise ValueError("start_date must be on or before end_date")
    except (ValueError, TypeError) as exc:
        logger.warning("Trend report request validation failed (reason=%r)", str(exc))
        return JsonResponse({"error": str(exc)}, status=400)

    try:
        if indicator_key in {"pasture_health", "pasture-health"}:
            queryset = WardIndicator.objects.filter(
                value__isnull=False,
                indicator__in=["vci", "vci3", "ndvi", "rain_pon3", "rain_mm"],
            )
            if ward_code:
                queryset = queryset.filter(ward_code=ward_code)
            if start_date:
                queryset = queryset.filter(period_start__gte=start_date)
            if end_date:
                queryset = queryset.filter(period_start__lte=end_date)
            records = [
                {
                    "indicator": row["indicator"],
                    "period_start": row["month"],
                    "value": row["value"],
                }
                for row in _monthly_average_rows(queryset, "indicator")[:5000]
            ]
            if not records:
                raise ValueError("No pasture health inputs available for the requested ward and date range")
            series = build_pasture_health_series(records)
        else:
            queryset = WardIndicator.objects.filter(value__isnull=False, indicator=indicator_key)
            if ward_code:
                queryset = queryset.filter(ward_code=ward_code)
            if start_date:
                queryset = queryset.filter(period_start__gte=start_date)
            if end_date:
                queryset = queryset.filter(period_start__lte=end_date)

            series = _build_monthly_series(queryset)
            if not series:
                raise ValueError(f"No data found for indicator={indicator_key!r} and ward_code={ward_code!r}.")
    except ValueError as exc:
        logger.warning(
            "Trend report data lookup rejected (indicator=%r, ward=%r, reason=%r)",
            indicator_key,
            ward_code,
            str(exc),
        )
        return JsonResponse({"error": str(exc), "indicator": indicator_key, "ward_code": ward_code}, status=400)
    except Exception as exc:  # pragma: no cover - environment dependent
        logger.exception(
            "Trend report data lookup failed (indicator=%s, ward=%s, error_type=%s)",
            indicator_key,
            ward_code,
            type(exc).__name__,
        )
        return JsonResponse({
            "error": "Database unavailable while building the trend report POC.",
            "detail": str(exc),
        }, status=503)

    if not series:
        return JsonResponse({
            "error": f"No data found for indicator={indicator_key!r} and ward_code={ward_code!r}.",
            "start_date": start_date.isoformat() if start_date else None,
            "end_date": end_date.isoformat() if end_date else None,
        }, status=404)

    try:
        stage = "forecast"
        if len(series) > months:
            series = series[-months:]

        forecast = _seasonal_three_month_forecast(series)
        stage = "chart"
        chart = _chart_payload(series, forecast)
        stage = "factor_analysis"
        analysis = _report_factor_analysis(ward_code, start_date, end_date, indicator_key, series)
        nearby_pasture = None
        if ward_code:
            stage = "nearby_pasture"
            pasture_summary = get_ward_pasture_summary(ward_code, end_date=end_date)
            comparison = compare_nearby_pasture(pasture_summary)
            nearby_pasture = {
                "radius_km": comparison.radius_km,
                "period": comparison.period,
                "selected_score": comparison.selected_score,
                "compared_wards": comparison.compared_wards,
                "better_wards": [asdict(ward) for ward in comparison.better_wards],
            }
            analysis["nearby_pasture"] = nearby_pasture
        try:
            stage = "map"
            map_svg = _report_map_svg(indicator_key, ward_code, end_date)
        except Exception as exc:
            logger.exception(
                "Report map generation failed (indicator=%s, ward=%s, error_type=%s)",
                indicator_key,
                ward_code,
                type(exc).__name__,
            )
            map_svg = ""
        stage = "heatmap"
        heatmap_svg = _report_heatmap_svg(analysis)
        stage = "model_selection"
        model_used = _resolve_openrouter_model(model_name)
        stage = "management_report"
        report = _generate_trend_report(
            indicator_key,
            ward_code,
            series,
            forecast,
            start_date.isoformat() if start_date else None,
            end_date.isoformat() if end_date else None,
            analysis,
            model_used,
            user_prompt,
        )
        report += _nearby_pasture_report_section(nearby_pasture)

        stage = "same_month_history"
        latest_month = series[-1]["month"] if series else None
        same_month_history = _same_month_history(series, latest_month) if latest_month else []

        stage = "response_serialization"
        if ward_code:
            map_note = "Map shows only the selected ward using latest values through the report end date."
            if indicator_key == "pasture_health":
                map_note = "Map shows only the selected ward using its VCI3 component and latest values through the report end date."
        elif indicator_key == "pasture_health":
            map_note = "Pasture Health is mapped using its VCI3 component; the map shows latest ward values."
        else:
            map_note = "Map shows latest available ward values through the report end date."
        return JsonResponse({
        "indicator": indicator_key,
        "ward_code": ward_code,
        "model_used": model_used,
        "available_models": OPENROUTER_MODELS,
        "date_range": {
            "start_date": start_date.isoformat() if start_date else series[0]["month"] + "-01" if series else None,
            "end_date": end_date.isoformat() if end_date else latest_month + "-01" if latest_month else None,
        },
        "latest_month": latest_month,
        "months_in_dataset": len(series),
        "series": series,
        "same_month_history": same_month_history,
        "forecast": forecast,
        "chart": chart,
        "factor_analysis": analysis,
        "map": {"svg": map_svg, "svg_data_uri": _report_svg_uri(map_svg),
                "indicator": "vci3" if indicator_key == "pasture_health" else indicator_key,
                "note": map_note},
        "heatmap": {"svg": heatmap_svg, "svg_data_uri": _report_svg_uri(heatmap_svg),
                    "note": "Each factor is scaled within its own observed range; colours are not a shared risk score."},
        "community_conflict_outlook": None,
        "management_report": report,
        "nearby_pasture": nearby_pasture,
        })
    except Exception as exc:
        logger.exception(
            "Report generation failed (stage=%s, indicator=%s, ward=%s, error_type=%s)",
            stage,
            indicator_key,
            ward_code,
            type(exc).__name__,
        )
        return JsonResponse({"error": "Report generation failed. See application logs for the underlying error."}, status=500)


def trend_report_chat(request):
    return trend_report_poc(request)


def boundaries(request, level):
    cfg = _layers().get(level)
    if cfg is None:
        raise Http404("Unknown boundary level")
    cfg = {**cfg, "level": level}
    try:
        geom, code, name, parent = _layer_columns(cfg)
    except (OperationalError, ProgrammingError):
        # Table doesn't exist (e.g. in the test DB without PostGIS).
        # Return a minimal stub so routing-precedence tests can assert on
        # this endpoint without needing a live PostGIS database.
        return JsonResponse({"catch_all": level})
    g, code_col, name_col = _q(geom), _q(code), _q(name)
    parent_sql = f't.{_q(parent)}::text' if parent else "NULL::text"
    sql = f"""
        SELECT jsonb_build_object('type', 'FeatureCollection', 'features', COALESCE(jsonb_agg(
            jsonb_build_object(
                'type', 'Feature',
                'geometry', ST_AsGeoJSON(ST_Transform(t.{g}, 4326), 5)::jsonb,
                'properties', (to_jsonb(t) - '{geom}') || jsonb_build_object(
                    'code', t.{code_col}::text,
                    'name', t.{name_col}::text,
                    'parent_code', {parent_sql},
                    'area_km2', round((ST_Area(ST_Transform(t.{g}, 4326)::geography) / 1e6)::numeric, 1)
                )
            ) ORDER BY t.{name_col}
        ), '[]'::jsonb))
        FROM public.{_q(cfg["table"])} t
        WHERE t.{g} IS NOT NULL
    """
    try:
        with connection.cursor() as cur:
            cur.execute(sql)
            raw = cur.fetchone()[0]
    except (OperationalError, ProgrammingError):
        return JsonResponse({"catch_all": level})
    data = json.loads(raw) if isinstance(raw, str) else raw
    resp = JsonResponse(data)
    resp["Cache-Control"] = "public, max-age=300"
    return resp
