"""Read-only analysis services for ward-level geography data."""
import json
import logging
import os
from dataclasses import dataclass
from datetime import date
from typing import Literal

import requests
from django.db import DatabaseError, connection

from .models import WardIndicator

logger = logging.getLogger(__name__)

PASTURE_INDICATORS = ("vci", "vci3", "ndvi", "rain_pon3", "rain_mm")
VEGETATION_INDICATORS = frozenset(("vci", "vci3", "ndvi"))
MAX_PASTURE_HISTORY_POINTS = 12
MAX_PASTURE_INPUT_ROWS = 5000
OPENROUTER_FREE_MODEL = "openrouter/free"
OPENROUTER_TIMEOUT_SECONDS = 6
MAX_AI_NARRATIVE_LENGTH = 200
NEARBY_PASTURE_RADIUS_KM = 20
MAX_NEARBY_PASTURE_WARDS = 3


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


@dataclass(frozen=True)
class NearbyPastureWard:
    ward_code: str
    name: str
    distance_km: float
    score: float


@dataclass(frozen=True)
class NearbyPastureComparison:
    radius_km: int
    period: str | None
    selected_score: float | None
    compared_wards: int
    better_wards: tuple[NearbyPastureWard, ...]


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


def _pasture_components(records):
    indicators = {row["indicator"] for row in records}
    components = set()
    if {"vci", "vci3"} & indicators:
        components.add("vegetation")
    if "ndvi" in indicators:
        components.add("greenness")
    if {"rain_pon3", "rain_mm"} & indicators:
        components.add("rainfall")
    return components


def get_ward_pasture_summary(ward_code: str, *, end_date: date | None = None) -> WardPastureSummary:
    """Return a recent pasture trend for exactly one validated ward code.

    At least two months with vegetation observations are required to report a
    trend. Rainfall-only months are not scored as pasture health.
    """
    ward_code = _validate_ward_code(ward_code)
    query = WardIndicator.objects.filter(
        ward_code=ward_code,
        indicator__in=PASTURE_INDICATORS,
        value__isnull=False,
    )
    if end_date is not None:
        query = query.filter(period_start__lte=end_date)
    records = list(
        query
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


def _nearby_ward_boundaries(ward_code: str, radius_km: int) -> list[tuple[str, str, float]]:
    """Return other ward polygons within the requested boundary-to-boundary distance."""
    try:
        from .views import _layer_columns, _layers, _q

        layer = _layers().get("wards")
        if not layer:
            logger.warning("nearby pasture lookup skipped: ward boundary layer is not configured")
            return []

        config = {**layer, "level": "wards"}
        geometry, code, name, _ = _layer_columns(config)
        table = f"public.{_q(config['table'])}"
        geometry_col, code_col, name_col = _q(geometry), _q(code), _q(name)
        target_geometry = f"ST_Transform(target.{geometry_col}, 4326)::geography"
        other_geometry = f"ST_Transform(other.{geometry_col}, 4326)::geography"
        distance = f"ST_Distance({target_geometry}, {other_geometry})"

        with connection.cursor() as cursor:
            cursor.execute(
                f"""
                SELECT other.{code_col}::text, other.{name_col}::text,
                       {distance} / 1000.0
                FROM {table} AS target
                JOIN {table} AS other ON other.{geometry_col} IS NOT NULL
                WHERE target.{code_col}::text = %s
                  AND target.{geometry_col} IS NOT NULL
                  AND other.{code_col}::text <> %s
                  AND ST_DWithin({target_geometry}, {other_geometry}, %s)
                ORDER BY {distance}, other.{name_col}
                """,
                [ward_code, ward_code, radius_km * 1000],
            )
            return [
                (str(code_value), str(name_value), round(float(distance_km), 1))
                for code_value, name_value, distance_km in cursor.fetchall()
            ]
    except DatabaseError as exc:
        logger.warning("nearby pasture boundary lookup failed: %s", type(exc).__name__)
        return []


def compare_nearby_pasture(
    summary: WardPastureSummary,
    *,
    radius_km: int = NEARBY_PASTURE_RADIUS_KM,
) -> NearbyPastureComparison:
    """Find up to three nearby wards with a higher pasture score in the same month."""
    latest = summary.latest
    if latest is None:
        return NearbyPastureComparison(radius_km, None, None, 0, ())

    neighbors = _nearby_ward_boundaries(summary.ward_code, radius_km)
    codes = [summary.ward_code, *(code for code, _, _ in neighbors)]
    rows = WardIndicator.objects.filter(
        ward_code__in=codes,
        period_start__year=int(latest.month[:4]),
        period_start__month=int(latest.month[5:7]),
        indicator__in=PASTURE_INDICATORS,
        value__isnull=False,
    ).order_by("ward_code", "period_start", "indicator").values(
        "ward_code", "indicator", "period_start", "value", "valid_fraction"
    )
    records_by_ward = {}
    for row in rows:
        records_by_ward.setdefault(row["ward_code"], []).append(row)

    selected_components = _pasture_components(records_by_ward.get(summary.ward_code, []))
    if not selected_components:
        return NearbyPastureComparison(radius_km, latest.month, latest.value, 0, ())

    better = []
    compared = 0
    for code, name, distance_km in neighbors:
        records = records_by_ward.get(code, [])
        if _pasture_components(records) != selected_components:
            continue
        scores = build_pasture_health_series(records)
        if not scores:
            continue
        compared += 1
        score = scores[-1]["value"]
        if score > latest.value:
            better.append(NearbyPastureWard(code, name, distance_km, score))

    better.sort(key=lambda ward: (-ward.score, ward.distance_km, ward.name))
    return NearbyPastureComparison(
        radius_km=radius_km,
        period=latest.month,
        selected_score=latest.value,
        compared_wards=compared,
        better_wards=tuple(better[:MAX_NEARBY_PASTURE_WARDS]),
    )


def _deterministic_pasture_summary(summary: WardPastureSummary, ward_label: str, language: str) -> str:
    templates = {
        "en": {
            "insufficient": "Terra Range: not enough recent satellite observations to tell whether grazing conditions in {ward} are changing.",
            "one_month": "Terra Range: we have only one month of satellite observations for {ward}; at least two months are needed to tell whether grazing conditions are changing.",
            "ready": "Terra Range: satellite observations suggest grazing conditions in {ward} {trend} compared with {month}. This is not a field assessment.",
            "trends": {"up": "may be improving", "down": "may be getting worse", "unchanged": "have changed little"},
        },
        "sw": {
            "insufficient": "Terra Range: bado hatuna taarifa za kutosha za satelaiti kujua kama hali ya malisho {ward} inabadilika.",
            "one_month": "Terra Range: tuna mwezi mmoja tu wa taarifa za satelaiti kwa {ward}; tunahitaji miezi miwili au zaidi ili kuona kama hali ya malisho inabadilika.",
            "ready": "Terra Range: taarifa za satelaiti zinaonyesha hali ya malisho {ward} {trend} ikilinganishwa na {month}. Haya si matokeo yaliyothibitishwa shambani.",
            "trends": {"up": "zinaonekana kuimarika", "down": "zinaonekana kuzorota", "unchanged": "zimebadilika kidogo"},
        },
        "ar": {
            "insufficient": "Terra Range: لا توجد ملاحظات حديثة كافية من الأقمار الصناعية لمعرفة ما إذا كانت ظروف الرعي في {ward} تتغير.",
            "one_month": "Terra Range: لدينا شهر واحد فقط من ملاحظات الأقمار الصناعية في {ward}؛ نحتاج إلى شهرين على الأقل لمعرفة التغير.",
            "ready": "Terra Range: تشير ملاحظات الأقمار الصناعية إلى أن ظروف الرعي في {ward} {trend} مقارنةً بـ{month}. هذا ليس تقييمًا ميدانيًا.",
            "trends": {"up": "قد تتحسن", "down": "قد تسوء", "unchanged": "لم تتغير كثيرًا"},
        },
        "am": {
            "insufficient": "Terra Range: በ{ward} የግጦሽ ሁኔታ እየተቀየረ መሆኑን ለማወቅ በቂ የቅርብ ጊዜ የሳተላይት መረጃ የለም።",
            "one_month": "Terra Range: ለ{ward} የአንድ ወር የሳተላይት መረጃ ብቻ አለን፤ ለለውጥ ለመገምገም ቢያንስ የሁለት ወር መረጃ ያስፈልጋል።",
            "ready": "Terra Range: የሳተላይት መረጃ በ{ward} የግጦሽ ሁኔታ {trend} እንደሚሆን ያመለክታል፤ ከ{month} ጋር ሲነጻጸር። ይህ የመስክ ግምገማ አይደለም።",
            "trends": {"up": "እየተሻሻለ ሊሆን ይችላል", "down": "እየተባባሰ ሊሆን ይችላል", "unchanged": "ብዙም አልተቀየረም"},
        },
        "so": {
            "insufficient": "Terra Range: xogta dayax-gacmeedka ee dhow kuma filna in lagu ogaado in xaaladda daaqa ee {ward} isbeddelayso.",
            "one_month": "Terra Range: {ward} waxaan u haynaa hal bil oo keliya oo xog dayax-gacmeed ah; ugu yaraan laba bilood ayaa loo baahan yahay.",
            "ready": "Terra Range: xogta dayax-gacmeedku waxay muujinaysaa in xaaladda daaqa ee {ward} {trend} marka loo eego {month}. Tani ma aha qiimayn goob.",
            "trends": {"up": "laga yaabo inay soo hagaagayso", "down": "laga yaabo inay ka sii darayso", "unchanged": "wax badan isma beddelin"},
        },
        "om": {
            "insufficient": "Terra Range: haalli dheeraa {ward} jijjiiramaa jiraachuu isaa beekuuf odeeffannoon saatalaayitii dhihoo gahaan hin jiru.",
            "one_month": "Terra Range: {ward} irratti odeeffannoo saatalaayitii ji'a tokkoo qofa qabna; jijjiirama ilaaluuf yoo xiqqaate ji'a lama barbaachisa.",
            "ready": "Terra Range: odeeffannoon saatalaayitii haalli dheeraa {ward} {trend} akka ta'e agarsiisa; {month} waliin yoo wal bira qabame. Kun qorannoo dirree miti.",
            "trends": {"up": "fooyya'aa jiraachuu danda'a", "down": "hammaataa jiraachuu danda'a", "unchanged": "baay'ee hin jijjiiramne"},
        },
    }
    text = templates.get(language) or templates["en"]
    if summary.status != "ready":
        if summary.latest is None:
            return text["insufficient"].format(ward=ward_label)
        return text["one_month"].format(ward=ward_label)

    return text["ready"].format(
        ward=ward_label,
        trend=text["trends"][summary.direction],
        month=summary.previous.month,
    )


def _openrouter_pasture_narrative(
    summary: WardPastureSummary,
    *,
    ward_label: str,
    api_key: str,
    language: str,
    session,
) -> str | None:
    if not api_key or not api_key.strip():
        logger.info("OPENROUTER_API_KEY is not configured; using deterministic pasture summary")
        return None

    language_name = {
        "sw": "Swahili",
        "ar": "Arabic",
        "am": "Amharic",
        "so": "Somali",
        "om": "Oromo",
    }.get(language, "English")
    payload = {
        "model": OPENROUTER_FREE_MODEL,
        "messages": [
            {
                "role": "system",
                "content": (
                    f"Write one short sentence in plain {language_name} for a pastoralist. "
                    "Explain whether satellite signs suggest grazing conditions are improving, worsening, "
                    "or steady. Do not use GIS acronyms, invent causes, claim field verification, "
                    "or make travel recommendations. Return plain text only, at most 25 words."
                ),
            },
            {
                "role": "user",
                "content": json.dumps({
                    "ward": ward_label,
                    "monthly_scores": [
                        {"month": point.month, "pasture_signal_score": point.value}
                        for point in summary.series
                    ],
                    "direction": summary.direction,
                }),
            },
        ],
        "temperature": 0.2,
        "max_tokens": 80,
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
    nearby: NearbyPastureComparison | None = None,
    whatsapp: bool = False,
    api_key: str | None = None,
    session=None,
) -> str:
    """Render a plain-language ward summary with evidence-based nearby comparisons."""
    deterministic = _deterministic_pasture_summary(summary, ward_label, language)
    narrative = None
    if summary.status == "ready":
        narrative = _openrouter_pasture_narrative(
            summary,
            ward_label=ward_label,
            api_key=api_key if api_key is not None else os.environ.get("OPENROUTER_API_KEY", ""),
            language=language,
            session=session if session is not None else requests,
        )
    if narrative:
        caveat = {
            "sw": "Hii ni ishara ya satelaiti, si tathmini ya shambani.",
            "ar": "هذه إشارة من الأقمار الصناعية وليست تقييمًا ميدانيًا.",
            "am": "ይህ የሳተላይት ምልክት ነው፣ የመስክ ግምገማ አይደለም።",
            "so": "Tani waa calaamad dayax-gacmeed, mana aha qiimayn goob.",
            "om": "Kun mallattoo saatalaayitii ti; qorannoo dirree miti.",
        }.get(language, "This is a satellite signal, not a field assessment.")
        text = f"Terra Range: {narrative} {caveat}"
    else:
        text = deterministic
    if nearby is None or nearby.period is None:
        return _format_whatsapp_pasture_summary(text, summary, ward_label, language) if whatsapp else text

    if nearby.better_wards:
        places = ", ".join(
            f"{ward.name} (about {ward.distance_km:g} km)"
            for ward in nearby.better_wards
        )
        nearby_text = {
            "sw": f"{text} Maeneo ya karibu yenye ishara bora ya satelaiti ({nearby.period}): {places}. Thibitisha hali ya malisho, maji na njia na wenyeji kabla ya safari.",
            "ar": f"{text} مناطق قريبة ذات إشارة أقوى للمراعي ضمن {nearby.radius_km} كم ({nearby.period}): {places}. تحقق محليًا من المراعي والمياه وإمكانية الوصول قبل التحرك.",
            "am": f"{text} በ{nearby.radius_km} ኪ.ሜ. ውስጥ የተሻለ የግጦሽ ምልክት ያላቸው አቅራቢያ ወረዳዎች ({nearby.period}): {places}. ከመንቀሳቀስዎ በፊት የግጦሽ፣ የውሃና የመንገድ ሁኔታን በአካባቢው ያረጋግጡ።",
            "so": f"{text} Waaxyo dhow oo leh calaamad daaq oo ka xoog badan gudaha {nearby.radius_km} km ({nearby.period}): {places}. Xaqiiji daaqa, biyaha iyo marin-u-helka deegaanka ka hor dhaqaaq.",
            "om": f"{text} Gandoota dhihoo kiilomeetira {nearby.radius_km} keessatti mallattoo dheeraa cimaa qaban ({nearby.period}): {places}. Socho'uu dura dheera, bishaanii fi karaa naannoo irratti mirkaneessaa.",
        }.get(language)
        if nearby_text:
            text = nearby_text
        else:
            text = (
            f"{text} Nearby wards within {nearby.radius_km} km with a stronger satellite pasture signal ({nearby.period}): {places}. "
            "Check pasture, water and route access locally before travelling."
            )
        return _format_whatsapp_pasture_summary(text, summary, ward_label, language) if whatsapp else text

    if nearby.compared_wards:
        text = {
            "sw": f"{text} Hakuna wadi ya karibu yenye ishara bora kati ya maeneo yenye data inayolinganishwa.",
            "ar": f"{text} لم يُعثر على حي قريب بإشارة أقوى بين المناطق ذات البيانات القابلة للمقارنة.",
            "am": f"{text} ሊነጻጸሩ ከሚችሉ መረጃዎች መካከል የተሻለ ምልክት ያለው ቅርብ ወረዳ አልተገኘም።",
            "so": f"{text} Lama helin waax dhow oo leh calaamad ka xoog badan meelaha xogtooda la barbar dhigi karo.",
            "om": f"{text} Odeeffannoo wal bira qabamuu danda'u keessaa gandi dhihoo mallattoo cimaa qabu hin argamne.",
        }.get(language, f"{text} No nearby ward with a stronger signal was found among the wards with comparable data.")
        return _format_whatsapp_pasture_summary(text, summary, ward_label, language) if whatsapp else text
    text = {
        "sw": f"{text} Hakuna data ya satelaiti inayolinganishwa ya malisho kwa maeneo ya karibu.",
        "ar": f"{text} لا تتوفر بيانات حديثة قابلة للمقارنة عن المراعي في المناطق القريبة.",
        "am": f"{text} ለአቅራቢያ አካባቢዎች ሊነጻጸር የሚችል የቅርብ ጊዜ የግጦሽ መረጃ የለም።",
        "so": f"{text} Xog daaq oo dhow oo la barbar dhigi karo lama hayo.",
        "om": f"{text} Naannolee dhihoo keessatti odeeffannoon dheeraa wal bira qabamuu danda'u hin jiru.",
    }.get(language, f"{text} Comparable recent satellite pasture data is not available for nearby wards.")
    return _format_whatsapp_pasture_summary(text, summary, ward_label, language) if whatsapp else text


def _format_whatsapp_pasture_summary(text, summary, ward_label, language):
    """Give WhatsApp trend replies a ward-specific heading and compact evidence block."""
    labels = {
        "en": ("PASTURE UPDATE", "Latest data", "Compared with", "Coverage"),
        "sw": ("TAARIFA YA MALISHO", "Data ya karibuni", "Ikilinganishwa na", "Ufunikaji wa data"),
        "ar": ("تحديث المراعي", "أحدث بيانات", "مقارنةً بـ", "تغطية البيانات"),
        "am": ("የግጦሽ ዝመና", "የቅርብ መረጃ", "ከዚህ ጋር ሲነጻጸር", "የመረጃ ሽፋን"),
        "so": ("CUSBOONAYSIINTA DAAQA", "Xogtii ugu dambaysay", "Marka loo eego", "Daboolka xogta"),
        "om": ("ODEEFFANNOO DHEERAA", "Odeeffannoo dhumaa", "Yeroo ... waliin wal bira qabamu", "Uwwisa odeeffannoo"),
    }
    heading, latest_label, previous_label, coverage_label = labels.get(language, labels["en"])
    lines = [f"*{heading} · {ward_label}*", "", text]
    if summary.latest:
        period = f"📅 *{latest_label}:* {summary.latest.month}"
        if summary.previous:
            period += f"  ·  *{previous_label}:* {summary.previous.month}"
        lines.extend(["", period])
        if summary.latest.data_coverage_percent is not None:
            lines.append(f"📊 *{coverage_label}:* {summary.latest.data_coverage_percent:g}%")
    return "\n".join(lines)
