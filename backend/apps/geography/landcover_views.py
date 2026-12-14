"""Read-only API for annual ward-level land-cover class shares."""

from django.http import JsonResponse
from django.views.decorators.http import require_GET

from .landcover import DYNAMIC_WORLD_PRODUCT, PRODUCT_INFO
from .models import LandCoverShare


@require_GET
def land_cover(request):
    available_products = set(
        LandCoverShare.objects.order_by()
        .values_list("product", flat=True)
        .distinct()
    )
    supported_products = {
        product_id for product_id in PRODUCT_INFO if product_id in available_products
    }
    if not supported_products:
        return JsonResponse(
            {
                "error": (
                    "Historical land cover is not loaded. Run "
                    "manage.py update_landcover_gee or update_landcover."
                ),
            },
            status=503,
        )

    raw_product = request.GET.get("product")
    if raw_product:
        if raw_product not in PRODUCT_INFO:
            return JsonResponse({"error": "Unsupported land-cover product."}, status=400)
        product = raw_product
    elif DYNAMIC_WORLD_PRODUCT in supported_products:
        product = DYNAMIC_WORLD_PRODUCT
    else:
        product = next(
            product_id
            for product_id in PRODUCT_INFO
            if product_id in supported_products
        )
    if product not in supported_products:
        return JsonResponse(
            {"error": "No data is loaded for that land-cover product."},
            status=404,
        )

    product_info = PRODUCT_INFO[product]
    years = sorted(set(
        LandCoverShare.objects.filter(product=product)
        .order_by()
        .values_list("year", flat=True)
        .distinct()
    ))

    raw_year = request.GET.get("year")
    if raw_year:
        try:
            year = int(raw_year)
        except ValueError:
            return JsonResponse({"error": "year must be an integer"}, status=400)
        if year not in years:
            return JsonResponse({"error": "No land-cover data is loaded for that year."}, status=404)
    else:
        year = max(years)

    grouped = {}
    rows = LandCoverShare.objects.filter(product=product, year=year).order_by("ward_code", "class_code")
    for row in rows:
        ward = grouped.setdefault(row.ward_code, {
            "ward_code": row.ward_code,
            "valid_pixels": row.valid_pixels,
            "shares": {},
        })
        ward["shares"][str(row.class_code)] = round(row.share_pct, 4)

    return JsonResponse({
        "product": product,
        "product_label": product_info["label"],
        "products": [
            {"id": product_id, "label": info["label"]}
            for product_id, info in PRODUCT_INFO.items()
            if product_id in supported_products
        ],
        "source": product_info["source"],
        "year": year,
        "years": years,
        "classes": [
            {"code": code, "label": label}
            for code, label in product_info["classes"].items()
        ],
        "wards": list(grouped.values()),
        "note": product_info["note"],
    })
