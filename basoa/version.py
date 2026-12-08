import os

from django.http import JsonResponse
from django.views.decorators.http import require_safe


APP_VERSION = "v1.0"


@require_safe
def version(request):
    on_render = os.getenv("RENDER") == "true"
    if os.getenv("IS_PULL_REQUEST") == "true":
        environment = "preview"
    else:
        environment = "production" if on_render else "local"

    response = JsonResponse({
        "environment": environment,
        "app_version": APP_VERSION if on_render else "dev",
        "git_commit": os.getenv("RENDER_GIT_COMMIT") or os.getenv("BASOA_GIT_COMMIT") or None,
    })
    response["Cache-Control"] = "no-store"
    return response
