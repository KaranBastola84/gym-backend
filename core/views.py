from django.db import connection
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import status
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from reports.serializers import BSDateSerializer


@extend_schema(tags=["Health"], responses={200: dict, 503: dict})
class HealthView(APIView):
    """Public readiness probe: checks that the database answers."""

    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_classes = []

    def get(self, request):
        try:
            with connection.cursor() as cursor:
                cursor.execute("SELECT 1")
                cursor.fetchone()
        except Exception:
            return Response(
                {"status": "unavailable"}, status=status.HTTP_503_SERVICE_UNAVAILABLE
            )
        return Response({"status": "ok"})


class BSDateView(APIView):
    """Convert an AD date to Bikram Sambat (FR-72). Signed-in users only."""

    permission_classes = [IsAuthenticated]

    @extend_schema(
        tags=["Reports"],
        summary="Convert an AD date to BS",
        parameters=[
            OpenApiParameter("date", str, description="AD date as YYYY-MM-DD. Defaults to today.")
        ],
        responses=BSDateSerializer,
    )
    def get(self, request):
        from django.utils import timezone

        from core.bs_date import ad_to_bs
        from core.query_params import parse_date_param

        date = parse_date_param(request.query_params.get("date"), "date") or timezone.localdate()
        converted = ad_to_bs(date) or {}
        data = {
            "ad": date,
            "bs": converted.get("bs"),
            "bs_year": converted.get("bs_year"),
            "bs_month": converted.get("bs_month"),
            "bs_day": converted.get("bs_day"),
        }
        return Response(BSDateSerializer(data).data)
