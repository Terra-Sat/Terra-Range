"""Product-specific class metadata for historical annual land cover."""

PRODUCT = "esa-cci-lc"
SOURCE = "ESA CCI/C3S MRLC"
FIRST_YEAR = 2000
LAST_YEAR = 2020
METHODOLOGY_VERSION = "esa-cci-lc-1"

CLASSES = {
    10: "Cropland, rainfed",
    11: "Herbaceous crops",
    12: "Tree or shrub crops",
    20: "Cropland, irrigated or post-flooding",
    30: "Mosaic cropland and natural vegetation",
    40: "Mosaic natural vegetation and cropland",
    50: "Broadleaved evergreen tree cover",
    60: "Broadleaved deciduous tree cover",
    61: "Broadleaved deciduous, closed",
    62: "Broadleaved deciduous, open",
    70: "Needleleaved evergreen tree cover",
    71: "Needleleaved evergreen, closed",
    72: "Needleleaved evergreen, open",
    80: "Needleleaved deciduous tree cover",
    81: "Needleleaved deciduous, closed",
    82: "Needleleaved deciduous, open",
    90: "Mixed leaf-type tree cover",
    100: "Mosaic tree/shrub and herbaceous cover",
    110: "Mosaic herbaceous and tree/shrub cover",
    120: "Shrubland",
    121: "Evergreen shrubland",
    122: "Deciduous shrubland",
    130: "Grassland",
    140: "Lichens and mosses",
    150: "Sparse vegetation",
    151: "Sparse tree cover",
    152: "Sparse shrub cover",
    153: "Sparse herbaceous cover",
    160: "Flooded tree cover, fresh/brackish water",
    170: "Flooded tree cover, saline water",
    180: "Flooded shrub/herbaceous cover",
    190: "Urban areas",
    200: "Bare areas",
    201: "Consolidated bare areas",
    202: "Unconsolidated bare areas",
    210: "Water bodies",
    220: "Permanent snow and ice",
}

DYNAMIC_WORLD_PRODUCT = "dynamic-world-v1"
DYNAMIC_WORLD_SOURCE = "Google/WRI Dynamic World V1 via Google Earth Engine"
DYNAMIC_WORLD_FIRST_YEAR = 2015
DYNAMIC_WORLD_METHODOLOGY_VERSION = "dynamic-world-v1-annual-mode-1"

DYNAMIC_WORLD_CLASSES = {
    0: "Water",
    1: "Trees",
    2: "Grass",
    3: "Flooded vegetation",
    4: "Crops",
    5: "Shrub and scrub",
    6: "Built area",
    7: "Bare ground",
    8: "Snow and ice",
}

PRODUCT_INFO = {
    PRODUCT: {
        "label": SOURCE,
        "source": SOURCE,
        "classes": CLASSES,
        "first_year": FIRST_YEAR,
        "last_year": LAST_YEAR,
        "note": (
            f"ESA CCI/C3S annual land cover ({FIRST_YEAR}-{LAST_YEAR}, about 300 m). "
            "Map colors show the selected class's share of valid pixels in each ward, "
            "not pixel-level boundaries. Product generation versions vary across the "
            "series; it is not directly interchangeable with ESA WorldCover 2021. "
            "Credit: © ESA CCI Land Cover, led by UCLouvain."
        ),
    },
    DYNAMIC_WORLD_PRODUCT: {
        "label": "Dynamic World V1 (Sentinel-2)",
        "source": DYNAMIC_WORLD_SOURCE,
        "classes": DYNAMIC_WORLD_CLASSES,
        "first_year": DYNAMIC_WORLD_FIRST_YEAR,
        "note": (
            "Dynamic World V1 Sentinel-2 land cover at 10 m. Each annual map is "
            "the most frequent valid label per pixel; ward percentages are shares "
            "of valid pixels, not pixel-boundary polygons. The first year (2015) "
            "is partial, and the current year is year-to-date. Credit: Google, "
            "National Geographic Society, and World Resources Institute; contains "
            "modified Copernicus Sentinel data."
        ),
    },
}


def parse_histograms(
    features,
    classes=CLASSES,
    ignored_codes=(0,),
    histogram_property="landcover",
):
    """Convert class histograms into compact ward-level share rows."""
    rows = []
    for feature in features:
        properties = feature.get("properties", {})
        histogram = properties.get(histogram_property) or {}
        counts = {}
        for raw_code, raw_count in histogram.items():
            code = int(raw_code)
            count = int(round(float(raw_count)))
            if code in ignored_codes or count <= 0:
                continue
            if code not in classes:
                raise ValueError(f"unrecognized land-cover class code: {code}")
            counts[code] = count
        valid_pixels = sum(counts.values())
        if not valid_pixels:
            continue
        for code, count in counts.items():
            rows.append({
                "ward_code": properties["code"],
                "class_code": code,
                "share_pct": 100.0 * count / valid_pixels,
                "pixel_count": count,
                "valid_pixels": valid_pixels,
            })
    return rows
