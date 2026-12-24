from drf_spectacular.utils import OpenApiParameter, extend_schema, extend_schema_view
from rest_framework import mixins, viewsets
from rest_framework.permissions import IsAuthenticated

from core.permissions import IsAdminRole
from core.query_params import date_range_params

from . import selectors
from .models import AuditLog
from .serializers import AuditLogSerializer

FILTER_Parameters = [
    OpenApiParameter("actor", str, description="Username of the staff account."),
    OpenApiParameter(
        "action",
        str,
        enum=list(AuditLog.Action.values),
        description="Only this action.",
    ),
    OpenApiParameter(
        "entity_type",
        str,
        enum=list(AuditLog.Entity.values),
        description="Only this kind of record.",
    ),
    OpenApiParameter("date_from", str, description="Inclusive start date (YYYY-MM-DD)."),
    OpenApiParameter("date_to", str, description="Inclusive end date (YYYY-MM-DD)."),
]


@extend_schema(tags=["Audit"])
@extend_schema_view(
    list=extend_schema(
        summary="List audit log",
        description="Changes to payments, memberships, prices and accounts. Admins only.",
        parameters=FILTER_Parameters,
    ),
    retrieve=extend_schema(summary="Get one audit entry"),
)
class AuditLogViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet):
    permission_classes = [IsAuthenticated, IsAdminRole]
    serializer_class = AuditLogSerializer
    http_method_names = ["get", "head", "options"]

    def get_queryset(self):
        params = self.request.query_params
        date_from, date_to = date_range_params(params)
        return selectors.list_audit_logs(
            tenant=getattr(self.request.user, "tenant", None),
            actor_username=params.get("actor"),
            action=params.get("action"),
            entity_type=params.get("entity_type"),
            date_from=date_from,
            date_to=date_to,
        )
