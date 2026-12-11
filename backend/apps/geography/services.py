"""Read-only analysis services for ward-level geography data."""
import json
import logging
import os
from dataclasses import dataclass
from typing import Literal

import requests

from .models import WardIndicator

logger = logging.getLogger(__name__)

PASTURE_INDICATORS = ("vci", "vci3", "ndvi", "rain_pon3", "rain_mm")
VEGETATION_INDICATORS = frozenset(("vci", "vci3", "ndvi"))
MAX_PASTURE_HISTORY_POINTS = 12
MAX_PASTURE_INPUT_ROWS = 5000
OPENROUTER_FREE_MODEL = "openrouter/free"
OPENROUTER_TIMEOUT_SECONDS = 6
MAX_AI_NARRATIVE_LENGTH = 200


@dataclass(frozen=True)
class PastureTrendPoint:
    month: str
    value: float
    data_coverage_percent: float | None


@dataclass(frozen=True)
class WardPastureSummary:
    status: Literal["ready", "not_enough_data"]
    ward_code: str
    series: tuple[PastureTrendPoint, ...]
    latest: PastureTrendPoint | None
    previous: PastureTrendPoint | None
    change: float | None
    direction: Literal["up", "down", "unchanged"] | None
    reason: str | None = None


def build_pasture_health_series(records):
    """Build the existing 0-100 composite from vegetation and rainfall indicators."""
    monthly = {}
    for record in records:
        month = record["period_start"].strftime("%Y-%m")
        indicator = record["indicator"]
        if indicator in PASTURE_INDICATORS:
            monthly.setdefault(month, {})[indicator] = float(record["value"])

    series = []
    for month, values in sorted(monthly.items()):
        vci = values.get("vci", values.get("vci3"))
        ndvi = values.get("ndvi")
        rain_pct = values.get("rain_pon3")
        if rain_pct is None and "rain_mm" in values:
            rain_mm = values["rain_mm"]
            rain_pct = max(0.0, min(200.0, (rain_mm / 80.0) * 100.0))

        vci_score = 50.0 if vci is None else max(0.0, min(100.0, float(vci)))
        ndvi_score = 50.0 if ndvi is None else max(0.0, min(100.0, (float(ndvi) / 0.8) * 100.0 if ndvi > 0 else 25.0))
        rain_score = 50.0 if rain_pct is None else max(0.0, min(100.0, float(rain_pct)))
        pasture_score = (0.55 * vci_score) + (0.30 * ndvi_score) + (0.15 * rain_score)
        series.append({"month": month, "value": round(max(0.0, min(100.0, pasture_score)), 4)})
    return series


def _validate_ward_code(ward_code: str) -> str:
    if not isinstance(ward_code, str) or not ward_code or ward_code != ward_code.strip() or len(ward_code) > 32:
        raise ValueError("ward_code must be a trimmed, non-empty code of at most 32 characters")
    return ward_code


def _coverage_percent(records):
    fractions = [
        float(record["valid_fraction"])
        for record in records
        if record["indicator"] in VEGETATION_INDICATORS and record["valid_fraction"] is not None
    ]
    if not fractions:
        return None
    return round(sum(fractions) / len(fractions) * 100, 1)


def get_ward_pasture_summary(ward_code: str) -> WardPastureSummary:
    """Return a recent pasture trend for exactly one validated ward code.

    At least two months with vegetation observations are required to report a
    trend. Rainfall-only months are not scored as pasture health.
    """
    ward_code = _validate_ward_code(ward_code)
    records = list(
        WardIndicator.objects.filter(
            ward_code=ward_code,
            indicator__in=PASTURE_INDICATORS,
            value__isnull=False,
        )
        .order_by("-period_start")
        .values("indicator", "period_start", "value", "valid_fraction")[:MAX_PASTURE_INPUT_ROWS]
    )
    records.reverse()

    monthly_records = {}
    for record in records:
        month = record["period_start"].strftime("%Y-%m")
        monthly_records.setdefault(month, {})[record["indicator"]] = record

    score_records = []
    coverages = {}
    for month, indicator_records in sorted(monthly_records.items()):
        if not VEGETATION_INDICATORS.intersection(indicator_records):
            continue
        score_records.extend(indicator_records.values())
        coverages[month] = _coverage_percent(list(indicator_records.values()))

    scores = build_pasture_health_series(score_records)[-MAX_PASTURE_HISTORY_POINTS:]
    points = tuple(
        PastureTrendPoint(
            month=item["month"],
            value=item["value"],
            data_coverage_percent=coverages[item["month"]],
        )
        for item in scores
    )
    latest = points[-1] if points else None
    previous = points[-2] if len(points) > 1 else None

    if previous is None:
        reason = "no_pasture_data" if latest is None else "fewer_than_two_months"
        return WardPastureSummary(
            status="not_enough_data",
            ward_code=ward_code,
            series=points,
            latest=latest,
            previous=None,
            change=None,
            direction=None,
            reason=reason,
        )

    change = round(latest.value - previous.value, 4)
    direction = "up" if change > 0 else "down" if change < 0 else "unchanged"
    return WardPastureSummary(
        status="ready",
        ward_code=ward_code,
        series=points,
        latest=latest,
        previous=previous,
        change=change,
        direction=direction,
    )


def _deterministic_pasture_summary(summary: WardPastureSummary, ward_label: str, language: str) -> str:
    if summary.status != "ready":
        if summary.latest is None:
            if language == "sw":
                return f"Terra Range: bado hakuna data ya kutosha ya malisho kwa {ward_label} kuonyesha mwenendo."
            return f"Terra Range: not enough pasture data for {ward_label} to calculate a trend yet."
        if language == "sw":
            return (
                f"Terra Range: hakuna data ya kutosha ya miezi ya malisho kwa {ward_label} "
                f"kuhesabu mwenendo. Alama ya sasa: {summary.latest.value:.1f}/100 ({summary.latest.month})."
            )
        return (
            f"Terra Range: not enough monthly pasture data for {ward_label} to calculate a trend yet. "
            f"Latest score: {summary.latest.value:.1f}/100 ({summary.latest.month})."
        )

    latest = summary.latest
    previous = summary.previous
    change_label = "improved" if summary.direction == "up" else "declined" if summary.direction == "down" else "was unchanged"
    coverage = (
        f"{latest.data_coverage_percent:.0f}%"
        if latest.data_coverage_percent is not None
        else "not available"
    )
    if language == "sw":
        return (
            f"Terra Range: mwenendo wa malisho {ward_label}. Alama ya sasa {latest.value:.1f}/100 "
            f"({latest.month}), mabadiliko {summary.change:+.1f} tangu {previous.month}; "
            f"ufunikaji wa data {coverage}. Ni kipimo cha satelaiti, si tathmini ya shambani."
        )
    return (
        f"Terra Range: pasture trend for {ward_label}. Latest score {latest.value:.1f}/100 "
        f"({latest.month}), {change_label} {abs(summary.change):.1f} points since {previous.month}; "
        f"data coverage {coverage}. Satellite signal, not a field assessment."
    )


def _openrouter_pasture_narrative(summary: WardPastureSummary, *, api_key: str, language: str, session) -> str | None:
    if not api_key or not api_key.strip():
        logger.info("OPENROUTER_API_KEY is not configured; using deterministic pasture summary")
        return None

    series = [{"month": point.month, "score": point.value} for point in summary.series]
    language_name = "Swahili" if language == "sw" else "English"
    payload = {
        "model": OPENROUTER_FREE_MODEL,
        "messages": [
            {
                "role": "system",
                "content": (
                    f"Write one short sentence in {language_name} describing the direction of the pasture score. "
                    "Use only the supplied monthly scores. Do not add causes, recommendations, locations, "
                    "or numbers. Return plain text only, at most 18 words."
                ),
            },
            {"role": "user", "content": json.dumps({"monthly_scores": series})},
        ],
        "temperature": 0.2,
        "max_tokens": 60,
    }

    try:
        response = session.post(
            "https://openrouter.ai/api/v1/chat/completions",
            headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
            json=payload,
            timeout=OPENROUTER_TIMEOUT_SECONDS,
        )
        response.raise_for_status()
    except requests.RequestException as exc:
        logger.warning("OpenRouter free pasture narrative failed: %s", type(exc).__name__)
        return None

    try:
        data = response.json()
    except ValueError:
        logger.warning("OpenRouter free pasture narrative returned invalid JSON")
        return None
    if not isinstance(data, dict):
        logger.warning("OpenRouter free pasture narrative returned an unexpected response")
        return None
    choices = data.get("choices")
    if not isinstance(choices, list) or not choices or not isinstance(choices[0], dict):
        logger.warning("OpenRouter free pasture narrative returned no choices")
        return None
    message = choices[0].get("message")
    content = message.get("content") if isinstance(message, dict) else None
    if not isinstance(content, str):
        logger.warning("OpenRouter free pasture narrative returned no text")
        return None
    narrative = content.strip()
    if not narrative or len(narrative) > MAX_AI_NARRATIVE_LENGTH or "\n" in narrative:
        logger.warning("OpenRouter free pasture narrative failed output validation")
        return None
    return narrative


def format_ward_pasture_summary(
    summary: WardPastureSummary,
    *,
    ward_label: str,
    language: str = "en",
    api_key: str | None = None,
    session=None,
) -> str:
    """Render a concise ward summary, optionally using OpenRouter's free-only router."""
    deterministic = _deterministic_pasture_summary(summary, ward_label, language)
    if summary.status != "ready":
        return deterministic

    narrative = _openrouter_pasture_narrative(
        summary,
        api_key=api_key if api_key is not None else os.environ.get("OPENROUTER_API_KEY", ""),
        language=language,
        session=session if session is not None else requests,
    )
    if not narrative:
        return deterministic

    latest = summary.latest
    previous = summary.previous
    coverage = (
        f"{latest.data_coverage_percent:.0f}%"
        if latest.data_coverage_percent is not None
        else "not available"
    )
    if language == "sw":
        return (
            f"Terra Range: mwenendo wa malisho {ward_label}. {narrative} "
            f"Alama ya sasa {latest.value:.1f}/100 ({latest.month}), mabadiliko {summary.change:+.1f} "
            f"tangu {previous.month}; ufunikaji wa data {coverage}. Ni kipimo cha satelaiti, si tathmini ya shambani."
        )
    return (
        f"Terra Range: pasture trend for {ward_label}. {narrative} "
        f"Latest score {latest.value:.1f}/100 ({latest.month}), change {summary.change:+.1f} "
        f"points since {previous.month}; data coverage {coverage}. Satellite signal, not a field assessment."
    )
