from django.db.models import Count
from django.http import JsonResponse
from django.utils.text import slugify
from django.views.decorators.http import require_safe

from trails.catalogue import display_name
from trails.models import Outing


def published_outings():
    return Outing.objects.filter(trail__equivalent_to__isnull=True)


@require_safe
def trail_ids(request):
    ids = published_outings().order_by("pk").values_list("pk", flat=True)
    return JsonResponse({"ids": list(ids)})


@require_safe
def catalogue(request, group=None):
    outings = published_outings()
    provinces = (
        outings.values("trail__start_province_id", "trail__start_province__name")
        .annotate(count=Count("pk"))
        .order_by("trail__start_province__name")
    )
    groups = []
    for row in provinces:
        code = row["trail__start_province_id"]
        name = row["trail__start_province__name"]
        groups.append({
            "code": code,
            "slug": slugify(name.replace("/", "-")) if code else "other",
            "name": name or "Other trails in Spain",
            "count": row["count"],
        })

    if group is None:
        return JsonResponse({"groups": groups})

    province = next((item for item in groups if group in (item["slug"], item["code"])), None)
    if province is None:
        return JsonResponse({"detail": "Trail group not found."}, status=404)

    rows = (
        outings.filter(trail__start_province_id=province["code"])
        .order_by("name", "pk")
        .values_list("pk", "name", "trail__route_code")
    )
    return JsonResponse({
        "name": province["name"],
        "slug": province["slug"],
        "trails": [{"id": pk, "name": display_name(name), "code": code} for pk, name, code in rows],
    })
