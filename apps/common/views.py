from django.db import connection
from drf_spectacular.utils import OpenApiTypes, extend_schema
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView


@extend_schema(tags=["System"], responses=OpenApiTypes.OBJECT, auth=[])
class HealthView(APIView):
    """Liveness + database reachability. Public, no throttling cost worth
    mentioning, never returns anything about users."""

    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_classes = []

    def get(self, request):
        try:
            with connection.cursor() as cursor:
                cursor.execute("SELECT 1")
        except Exception:
            return Response({"status": "error", "database": "down"}, status=503)
        return Response({"status": "ok", "service": "logomind-api", "database": "up"})
