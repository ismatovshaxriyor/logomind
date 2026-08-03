"""
LogoMind — root URL configuration.

All API routes live under /api/v1/. Each app exposes its own urls module
(apps.<app>.urls). OpenAPI schema + Swagger UI are served by drf-spectacular.
"""

from django.contrib import admin
from django.http import JsonResponse
from django.urls import include, path
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView


def healthcheck(_request):
    return JsonResponse({"status": "ok", "service": "logomind-api"})


api_v1 = [
    path("auth/", include("apps.accounts.urls")),
    path("content/", include("apps.content.urls")),
    path("", include("apps.children.urls")),
    path("", include("apps.progress.urls")),
    path("", include("apps.clinical.urls")),
]

urlpatterns = [
    path("admin/", admin.site.urls),
    path("health/", healthcheck, name="health"),
    path("api/v1/", include(api_v1)),
    path("api/schema/", SpectacularAPIView.as_view(), name="schema"),
    path("api/docs/", SpectacularSwaggerView.as_view(url_name="schema"), name="swagger-ui"),
]
