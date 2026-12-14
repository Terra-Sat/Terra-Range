"""Paginated read-only access to the data stored for the dashboard."""
import csv
import io
import json
import math
from datetime import date

from django.db.models import Q
from django.http import JsonResponse, StreamingHttpResponse

from apps.observations.models import ObservationSeries

from .models import (
    ClimateIndex,
    IngestRun,
    LandCoverShare,
    PixelLayer,
    SeasonalOutlook,
    WardClassShare,
    WardIndicator,
    WardStat,
    WaterPoint,
)

DEFAULT_PAGE_SIZE = 50
MAX_PAGE_SIZE = 200
MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


class _Echo:
    def write(self, value):
        return value


DATASETS = {
    "indicators": {
        "label": "Ward indicators",
        "description": "Observed and derived ward time-series values, including null rows.",
        "columns": ("indicator", "ward_code", "period_start", "period_end", "value",
                    "valid_fraction", "source", "methodology_version"),
    },
    "ward_statistics": {
        "label": "Ward statistics",
        "description": "Population, terrain, land cover and water statistics by ward.",
        "columns": ("stat", "ward_code", "value", "source", "reference_year"),
    },
    "land_cover_shares": {
        "label": "Historical land-cover class shares",
        "description": "Annual ESA CCI land-cover class percentages by ward; no source rasters are stored.",
        "columns": ("product", "year", "ward_code", "class_code", "share_pct", "pixel_count",
                    "valid_pixels", "methodology_version"),
    },
    "observations": {
        "label": "Observed measurements",
        "description": "Measured values associated with a cell and observation timestamp.",
        "columns": ("cell_id", "metric_name", "value", "observed_at"),
    },
    "market_prices": {
        "label": "Food and livestock market prices",
        "description": "Historical WFP market records; these are regional market observations, not ward-level prices.",
        "columns": ("date", "admin1", "admin2", "market", "market_id", "latitude", "longitude",
                    "category", "commodity", "commodity_id", "unit", "priceflag", "pricetype",
                    "currency", "price", "usdprice"),
    },
    "climate_indices": {
        "label": "Climate indices",
        "description": "Monthly Nino 3.4 and DMI values and seasonal ONI values.",
        "columns": ("index", "period", "year", "month", "value", "total", "units"),
    },
    "climate_files": {
        "label": "Stored source files",
        "description": "Metadata for compressed climate-index and WFP source files.",
        "columns": ("name", "provider", "source_file", "retrieved_at", "raw_bytes", "compressed_bytes"),
    },
    "water_points": {
        "label": "Public water points",
        "description": "Public mapped water points only. Restricted records are intentionally excluded.",
        "columns": ("id", "source", "source_id", "name", "kind", "lat", "lon", "ward_code",
                    "reported_status", "verified_status", "verified_at", "access_restriction"),
    },
    "seasonal_outlooks": {
        "label": "Seasonal outlooks",
        "description": "Imported external forecast records. Values retain their reported status and units.",
        "columns": ("issued", "lead", "valid_start", "valid_end", "ward_code", "variable",
                    "units", "value", "source", "methodology_version", "status"),
    },
    "pixel_layers": {
        "label": "Pixel layer metadata",
        "description": "Raster metadata; pixel imagery itself is available in the dashboard's Pixel imagery layer.",
        "columns": ("id", "indicator", "period_start", "period_end", "width", "height", "west",
                    "south", "east", "north", "encoding", "source", "methodology_version", "status", "params"),
    },
    "ward_class_shares": {
        "label": "Ward pixel class shares",
        "description": "Per-ward pixel counts, coverage and class shares for stored raster layers.",
        "columns": ("indicator", "period_start", "ward_code", "n_total", "n_valid", "coverage",
                    "pct_emergency", "pct_alarm", "pct_alert", "pct_normal", "breaks"),
    },
    "ingest_runs": {
        "label": "Ingestion runs",
        "description": "Recent data-ingestion run status and row counts.",
        "columns": ("command", "status", "started_at", "finished_at", "rows_written"),
    },
}

MARKET_FILE = "wfp_food_prices_kenya_north"
CLIMATE_FILES = {
    "oni_cpc": ("ONI (CPC)", "seasonal"),
    "nino34_anom_psl": ("Nino 3.4 anomaly", "monthly"),
    "dmi_hadisst_psl": ("Dipole Mode Index", "monthly"),
}


def _market_rows():
    source = ClimateIndex.objects.filter(name=MARKET_FILE).first()
    if source is None:
        return []
    rows = list(csv.DictReader(io.StringIO(source.get_text())))
    rows.sort(key=lambda row: (row.get("date", ""), row.get("market", ""), row.get("commodity", "")),
              reverse=True)
    return rows


def market_price_series(request):
    """Return one WFP commodity/market price series without treating it as ward data."""
    source_rows = _market_rows()
    if not source_rows:
        return JsonResponse({"error": "WFP food-price records are not loaded."}, status=503)

    records = []
    for row in source_rows:
        commodity = (row.get("commodity") or "").strip()
        market = (row.get("market") or "").strip()
        unit = (row.get("unit") or "").strip()
        currency = (row.get("currency") or "").strip()
        try:
            observed = date.fromisoformat((row.get("date") or "").strip())
            price = float(row.get("price", ""))
        except (TypeError, ValueError):
            continue
        if commodity and market and math.isfinite(price):
            records.append({
                "commodity": commodity,
                "market": market,
                "unit": unit,
                "currency": currency,
                "date": observed.isoformat(),
                "price": price,
            })
    if not records:
        return JsonResponse({"error": "No valid WFP food-price observations are available."}, status=503)

    commodities = sorted({row["commodity"] for row in records})
    commodity = request.GET.get("commodity", "").strip()
    if not commodity:
        commodity = "Maize (white)" if "Maize (white)" in commodities else commodities[0]
    if commodity not in commodities:
        return JsonResponse({"error": "Unknown commodity."}, status=400)

    options = {}
    for row in records:
        if row["commodity"] != commodity:
            continue
        key = (row["market"], row["unit"], row["currency"])
        option = options.setdefault(key, {
            "market": row["market"],
            "unit": row["unit"],
            "currency": row["currency"],
            "records": 0,
            "latest_date": row["date"],
        })
        option["records"] += 1
        option["latest_date"] = max(option["latest_date"], row["date"])
    markets = sorted(options.values(), key=lambda item: (
        item["market"].casefold(), item["unit"].casefold(), item["currency"].casefold()
    ))

    requested_market = request.GET.get("market", "").strip()
    requested_unit = request.GET.get("unit", "").strip()
    requested_currency = request.GET.get("currency", "").strip()
    if requested_market:
        candidates = [
            item for item in markets
            if item["market"] == requested_market
            and (not requested_unit or item["unit"] == requested_unit)
            and (not requested_currency or item["currency"] == requested_currency)
        ]
        if not candidates:
            return JsonResponse({"error": "Unknown market or price unit for this commodity."}, status=400)
        selected = max(candidates, key=lambda item: (item["latest_date"], item["records"]))
    else:
        selected = next((item for item in markets if item["market"].casefold() == "marsabit"), None)
        if selected is None:
            selected = max(markets, key=lambda item: (item["latest_date"], item["records"]))

    grouped = {}
    for row in records:
        if (row["commodity"], row["market"], row["unit"], row["currency"]) != (
            commodity, selected["market"], selected["unit"], selected["currency"]
        ):
            continue
        total, count = grouped.get(row["date"], (0.0, 0))
        grouped[row["date"]] = (total + row["price"], count + 1)

    series = [
        {"date": observed, "price": total / count, "observations": count}
        for observed, (total, count) in sorted(grouped.items())
    ]
    latest = series[-1]
    return JsonResponse({
        "commodities": commodities,
        "markets": markets,
        "selected": {
            "commodity": commodity,
            "market": selected["market"],
            "unit": selected["unit"],
            "currency": selected["currency"],
        },
        "series": series,
        "latest": latest,
    })


def _climate_rows():
    records = []
    for name, (label, frequency) in CLIMATE_FILES.items():
        source = ClimateIndex.objects.filter(name=name).first()
        if source is None:
            continue
        lines = source.get_text().splitlines()
        if frequency == "seasonal":
            for line in lines:
                parts = line.split()
                if len(parts) < 4:
                    continue
                try:
                    year = int(parts[1])
                    total = float(parts[2])
                    value = float(parts[3])
                except ValueError:
                    continue
                records.append({
                    "index": label,
                    "period": f"{parts[1]}-{parts[0]}",
                    "year": year,
                    "month": None,
                    "value": value,
                    "total": total,
                    "units": "°C",
                    "_order": (year, 0, parts[0]),
                })
            continue

        for line in lines:
            parts = line.split()
            if len(parts) != 13:
                continue
            try:
                year = int(parts[0])
            except ValueError:
                continue
            for month_number, text in enumerate(parts[1:], 1):
                try:
                    value = float(text)
                except ValueError:
                    value = None
                if value is not None and abs(value) >= 90:
                    value = None
                records.append({
                    "index": label,
                    "period": f"{year:04d}-{month_number:02d}",
                    "year": year,
                    "month": MONTHS[month_number - 1],
                    "value": value,
                    "total": None,
                    "units": "°C",
                    "_order": (year, month_number, ""),
                })
    records.sort(key=lambda row: row["_order"], reverse=True)
    for row in records:
        del row["_order"]
    return records


def _catalog():
    markets, climate = _market_rows(), _climate_rows()
    water_points = WaterPoint.objects.filter(access_restriction="public")
    indicator_rows = WardIndicator.objects.count()
    stats_rows = WardStat.objects.count()
    return [
        {"id": "indicators", **DATASETS["indicators"], "records": indicator_rows,
         "valid_values": WardIndicator.objects.filter(value__isnull=False).count()},
        {"id": "ward_statistics", **DATASETS["ward_statistics"], "records": stats_rows,
         "valid_values": WardStat.objects.filter(value__isnull=False).count()},
        {"id": "land_cover_shares", **DATASETS["land_cover_shares"],
         "records": LandCoverShare.objects.count()},
        {"id": "observations", **DATASETS["observations"], "records": ObservationSeries.objects.count(),
         "valid_values": ObservationSeries.objects.count()},
        {"id": "market_prices", **DATASETS["market_prices"], "records": len(markets),
         "valid_values": sum(bool(str(row.get("price") or "").strip()) for row in markets)},
        {"id": "climate_indices", **DATASETS["climate_indices"], "records": len(climate),
         "valid_values": sum(row["value"] is not None for row in climate)},
        {"id": "climate_files", **DATASETS["climate_files"], "records": ClimateIndex.objects.count()},
        {"id": "water_points", **DATASETS["water_points"], "records": water_points.count()},
        {"id": "seasonal_outlooks", **DATASETS["seasonal_outlooks"], "records": SeasonalOutlook.objects.count(),
         "valid_values": SeasonalOutlook.objects.filter(value__isnull=False).count()},
        {"id": "pixel_layers", **DATASETS["pixel_layers"], "records": PixelLayer.objects.count()},
        {"id": "ward_class_shares", **DATASETS["ward_class_shares"], "records": WardClassShare.objects.count()},
        {"id": "ingest_runs", **DATASETS["ingest_runs"], "records": IngestRun.objects.count()},
    ]


def _page_params(request):
    try:
        page = int(request.GET.get("page", "1"))
        page_size = int(request.GET.get("page_size", str(DEFAULT_PAGE_SIZE)))
    except ValueError:
        return None, None, JsonResponse({"error": "page and page_size must be integers."}, status=400)
    if page < 1 or not 1 <= page_size <= MAX_PAGE_SIZE:
        return None, None, JsonResponse(
            {"error": f"page must be positive and page_size must be between 1 and {MAX_PAGE_SIZE}."},
            status=400,
        )
    return page, page_size, None


def _search_rows(rows, query):
    if not query:
        return rows
    needle = query.casefold()
    return [row for row in rows if any(needle in str(value).casefold() for value in row.values())]


def _csv_rows(dataset, columns, rows):
    writer = csv.writer(_Echo())

    def generate():
        yield writer.writerow(columns)
        iterator = rows.iterator(chunk_size=2000) if hasattr(rows, "iterator") else iter(rows)
        for row in iterator:
            if dataset == "ward_class_shares":
                row = {
                    ("indicator" if key == "layer__indicator" else
                     "period_start" if key == "layer__period_start" else key): value
                    for key, value in row.items()
                }
            yield writer.writerow([
                json.dumps(row.get(key), separators=(",", ":"))
                if isinstance(row.get(key), (dict, list)) else row.get(key)
                for key in columns
            ])

    response = StreamingHttpResponse(generate(), content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = f'attachment; filename="{dataset}.csv"'
    return response


def _db_rows(dataset, query):
    if dataset == "indicators":
        qs = WardIndicator.objects.all()
        if query:
            qs = qs.filter(Q(indicator__icontains=query) | Q(ward_code__icontains=query) |
                           Q(source__icontains=query) | Q(methodology_version__icontains=query))
        return qs.order_by("-period_start", "indicator", "ward_code").values(*DATASETS[dataset]["columns"])
    if dataset == "ward_statistics":
        qs = WardStat.objects.all()
        if query:
            qs = qs.filter(Q(stat__icontains=query) | Q(ward_code__icontains=query) | Q(source__icontains=query))
        return qs.order_by("stat", "ward_code").values(*DATASETS[dataset]["columns"])
    if dataset == "land_cover_shares":
        qs = LandCoverShare.objects.all()
        if query:
            qs = qs.filter(
                Q(product__icontains=query) | Q(ward_code__icontains=query) |
                Q(methodology_version__icontains=query)
            )
        return qs.order_by("-year", "ward_code", "class_code").values(*DATASETS[dataset]["columns"])
    if dataset == "observations":
        qs = ObservationSeries.objects.all()
        if query:
            qs = qs.filter(Q(cell_id__icontains=query) | Q(metric_name__icontains=query))
        return qs.order_by("-observed_at", "cell_id", "metric_name").values(*DATASETS[dataset]["columns"])
    if dataset == "water_points":
        qs = WaterPoint.objects.filter(access_restriction="public")
        if query:
            qs = qs.filter(Q(name__icontains=query) | Q(kind__icontains=query) | Q(source__icontains=query) |
                           Q(source_id__icontains=query) | Q(ward_code__icontains=query))
        return qs.order_by("ward_code", "kind", "name").values(*DATASETS[dataset]["columns"])
    if dataset == "seasonal_outlooks":
        qs = SeasonalOutlook.objects.all()
        if query:
            qs = qs.filter(Q(ward_code__icontains=query) | Q(variable__icontains=query) |
                           Q(source__icontains=query) | Q(status__icontains=query))
        return qs.order_by("-issued", "lead", "ward_code").values(*DATASETS[dataset]["columns"])
    if dataset == "pixel_layers":
        qs = PixelLayer.objects.all()
        if query:
            qs = qs.filter(Q(indicator__icontains=query) | Q(source__icontains=query) |
                           Q(methodology_version__icontains=query) | Q(status__icontains=query))
        return qs.order_by("-period_start", "indicator").values(*DATASETS[dataset]["columns"])
    if dataset == "ward_class_shares":
        qs = WardClassShare.objects.select_related("layer")
        if query:
            qs = qs.filter(Q(ward_code__icontains=query) | Q(layer__indicator__icontains=query))
        return qs.order_by("-layer__period_start", "layer__indicator", "ward_code").values(
            "layer__indicator", "layer__period_start", "ward_code", "n_total", "n_valid", "coverage",
            "pct_emergency", "pct_alarm", "pct_alert", "pct_normal", "breaks"
        )
    if dataset == "climate_files":
        qs = ClimateIndex.objects.all()
        if query:
            qs = qs.filter(Q(name__icontains=query) | Q(provider__icontains=query) |
                           Q(source_file__icontains=query))
        return qs.order_by("name").values(*DATASETS[dataset]["columns"])
    if dataset == "ingest_runs":
        qs = IngestRun.objects.all()
        if query:
            qs = qs.filter(Q(command__icontains=query) | Q(status__icontains=query))
        return qs.order_by("-started_at").values(*DATASETS[dataset]["columns"])
    return None


def data_explorer(request):
    """Return a dataset catalog or a filtered page from one stored data collection."""
    dataset = request.GET.get("dataset", "").strip()
    if not dataset:
        return JsonResponse({"datasets": _catalog()})
    if dataset not in DATASETS:
        return JsonResponse({"error": f"Unknown dataset: {dataset}"}, status=400)

    output_format = request.GET.get("format", "json")
    if output_format not in {"json", "csv"}:
        return JsonResponse({"error": "format must be json or csv."}, status=400)
    if output_format == "csv":
        page, page_size = 1, DEFAULT_PAGE_SIZE
    else:
        page, page_size, error = _page_params(request)
        if error:
            return error
    query = request.GET.get("q", "").strip()

    if dataset in {"market_prices", "climate_indices"}:
        rows = _market_rows() if dataset == "market_prices" else _climate_rows()
        rows = _search_rows(rows, query)
        total = len(rows)
        if output_format == "csv":
            return _csv_rows(dataset, DATASETS[dataset]["columns"], rows)
        start = (page - 1) * page_size
        page_rows = rows[start:start + page_size]
    else:
        rows = _db_rows(dataset, query)
        if rows is None:
            return JsonResponse({"error": f"Dataset is not supported: {dataset}"}, status=400)
        total = rows.count()
        if output_format == "csv":
            return _csv_rows(dataset, DATASETS[dataset]["columns"], rows)
        start = (page - 1) * page_size
        page_rows = list(rows[start:start + page_size])
        if dataset == "ward_class_shares":
            page_rows = [
                {("indicator" if key == "layer__indicator" else "period_start" if key == "layer__period_start" else key): value
                 for key, value in row.items()}
                for row in page_rows
            ]

    columns = DATASETS[dataset]["columns"]
    return JsonResponse({
        "dataset": dataset,
        "description": DATASETS[dataset]["description"],
        "columns": list(columns),
        "rows": page_rows,
        "page": page,
        "page_size": page_size,
        "total": total,
        "total_pages": (total + page_size - 1) // page_size,
    })
