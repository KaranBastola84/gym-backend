from django.db.models import Count, Q

from core.exceptions import DomainError
from members.models import Member

from .models import Attendance, Group, GroupMember, StaffAttendance


def resolve_member(*, tenant, member_id=None, member_code=None, phone=None, name=None) -> Member:
    """Find one member for check-in by id, code, phone or name (FR-25)."""
    base = Member.all_objects.filter(tenant=tenant, archived_at__isnull=True)
    if member_id is not None:
        member = base.filter(pk=member_id).first()
    elif member_code:
        member = base.filter(member_code__iexact=member_code.strip()).first()
    elif phone:
        matches = list(base.filter(phone=phone.strip())[:2])
        if len(matches) > 1:
            raise DomainError(
                "More than one member has this phone number. Pick the member by id.",
                code="ambiguous_member",
            )
        member = matches[0] if matches else None
    elif name:
        matches = list(base.filter(full_name__iexact=name.strip())[:2])
        if len(matches) > 1:
            raise DomainError(
                "More than one member has this name. Pick the member by id.",
                code="ambiguous_member",
            )
        member = matches[0] if matches else None
    else:
        member = None
    if member is None:
        raise DomainError("Member not found.", code="member_not_found", status_code=404)
    return member


def list_attendance(
    *,
    tenant,
    member_id=None,
    date=None,
    date_from=None,
    date_to=None,
    method=None,
    search=None,
):
    queryset = Attendance.all_objects.filter(tenant=tenant).select_related("member", "recorded_by")
    if member_id:
        queryset = queryset.filter(member_id=member_id)
    if date:
        queryset = queryset.filter(date=date)
    if date_from:
        queryset = queryset.filter(date__gte=date_from)
    if date_to:
        queryset = queryset.filter(date__lte=date_to)
    if method in Attendance.Method.values:
        queryset = queryset.filter(method=method)
    if search:
        text = search.strip()
        queryset = queryset.filter(
            Q(member__full_name__icontains=text)
            | Q(member__phone__icontains=text)
            | Q(member__member_code__icontains=text)
        )
    return queryset.order_by("-date", "-check_in_at", "-id")


def list_member_attendance(*, member):
    return (
        Attendance.all_objects.filter(tenant=member.tenant, member=member)
        .select_related("recorded_by")
        .order_by("-date", "-check_in_at", "-id")
    )


def count_check_ins(*, tenant, date_from=None, date_to=None):
    queryset = Attendance.all_objects.filter(tenant=tenant)
    if date_from:
        queryset = queryset.filter(date__gte=date_from)
    if date_to:
        queryset = queryset.filter(date__lte=date_to)
    return queryset.count()


def list_staff_attendance(*, tenant, user_id=None, date=None, date_from=None, date_to=None):
    queryset = StaffAttendance.all_objects.filter(tenant=tenant).select_related(
        "user", "recorded_by"
    )
    if user_id:
        queryset = queryset.filter(user_id=user_id)
    if date:
        queryset = queryset.filter(date=date)
    if date_from:
        queryset = queryset.filter(date__gte=date_from)
    if date_to:
        queryset = queryset.filter(date__lte=date_to)
    return queryset.order_by("-date", "-check_in_at", "-id")


def list_groups(*, tenant, active_only=False):
    queryset = Group.all_objects.filter(tenant=tenant).prefetch_related("members")
    if active_only:
        queryset = queryset.filter(is_active=True)
    return queryset.order_by("name", "id")


def list_group_members(*, tenant, group):
    return (
        GroupMember.all_objects.filter(tenant=tenant, group=group)
        .select_related("member")
        .order_by("member__full_name", "id")
    )


def get_leaderboard(*, tenant, date_from, date_to, limit=10):
    """Monthly visit leaderboard; opted-out and archived members are left out (FR-76)."""
    rows = (
        Attendance.all_objects.filter(tenant=tenant, date__range=(date_from, date_to))
        .exclude(member__archived_at__isnull=False)
        .exclude(member__leaderboard_opt_out=True)
        .values(
            "member_id", "member__member_code", "member__full_name"
        )
        .annotate(visits=Count("id"))
        .order_by("-visits", "member__full_name", "member_id")[:limit]
    )
    return [
        {
            "rank": index,
            "member": row["member_id"],
            "member_code": row["member__member_code"],
            "member_name": row["member__full_name"],
            "visits": row["visits"],
        }
        for index, row in enumerate(rows, start=1)
    ]
