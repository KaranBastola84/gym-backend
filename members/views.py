from drf_spectacular.utils import extend_schema
from rest_framework import mixins, status, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from . import selectors, services
from .models import Member
from .serializers import (
    MemberCreateSerializer,
    MemberDetailSerializer,
    MemberListSerializer,
    MemberUpdateSerializer,
)


class MemberViewSet(
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    viewsets.GenericViewSet,
):
    """Members of the signed-in user's gym. Staff and admins share these actions."""

    permission_classes = [IsAuthenticated]
    http_method_names = ['get', 'post', 'patch', 'head', 'options']

    def get_queryset(self):
        status_filter = self.request.query_params.get('status', 'active')
        if self.action == 'retrieve':
            status_filter = 'all'
        if status_filter not in selectors.STATUS_CHOICES:
            status_filter = 'active'
        return selectors.list_members(
            tenant=getattr(self.request.user, 'tenant', None),
            search=self.request.query_params.get('search'),
            status=status_filter,
        )

    def get_serializer_class(self):
        if self.action == 'list':
            return MemberListSerializer
        if self.action == 'retrieve':
            return MemberDetailSerializer
        return MemberCreateSerializer

    @extend_schema(request=MemberCreateSerializer, responses={201: MemberDetailSerializer})
    def create(self, request, *args, **kwargs):
        serializer = MemberCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        member = services.register_member(
            data=serializer.validated_data, user=request.user
        )
        return Response(
            MemberDetailSerializer(member).data, status=status.HTTP_201_CREATED
        )

    @extend_schema(request=MemberUpdateSerializer, responses=MemberDetailSerializer)
    def partial_update(self, request, *args, **kwargs):
        member = self.get_object()
        serializer = MemberUpdateSerializer(member, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        member = services.update_member(
            member=member, data=serializer.validated_data
        )
        return Response(MemberDetailSerializer(member).data)

    @extend_schema(request=None, responses=MemberDetailSerializer)
    @action(detail=True, methods=['post'])
    def archive(self, request, pk=None):
        member = services.archive_member(member=self.get_object())
        return Response(MemberDetailSerializer(member).data)
