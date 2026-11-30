"""
LogoMind — root URL configuration.

All API routes live under /api/v1/. Each app exposes its own urls module
(apps.<app>.urls). OpenAPI schema + Swagger UI are served by drf-spectacular.
"""

from django.contrib import admin
from django.urls import include, path
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView

from apps.common.views import HealthView

api_v1 = [
    path("health/", HealthView.as_view(), name="api-health"),
    path("auth/", include("apps.accounts.urls")),
    path("content/", include("apps.content.urls")),
    path("", include("apps.children.urls")),
    path("", include("apps.progress.urls")),
    path("", include("apps.clinical.urls")),
]

urlpatterns = [
    path("admin/", admin.site.urls),
    # Plain-path alias for container/platform probes.
    path("health/", HealthView.as_view(), name="health"),
    path("api/v1/", include(api_v1)),
    path("api/schema/", SpectacularAPIView.as_view(), name="schema"),
    path("api/docs/", SpectacularSwaggerView.as_view(url_name="schema"), name="swagger-ui"),
]
