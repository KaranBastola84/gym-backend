from decimal import Decimal

from django.db import transaction
from django.utils import timezone

from core.exceptions import DomainError
from core.tenancy import require_tenant
from gym_settings.services import get_settings
from members.models import Member
from memberships.selectors import get_member_membership_status
from payments.selectors import get_member_balance

from .models import Attendance, Group, GroupMember, MemberCredential, StaffAttendance

ZERO = Decimal("0.00")


def check_in_warnings(*, tenant, member, today):
    """Warnings shown at check-in (FR-26) and whether an override is needed."""
    settings = get_settings(tenant=tenant)
    membership, info = get_member_membership_status(
        member=member,
        today=today,
        expiring_days=settings.expiring_days,
        grace_days=settings.grace_days,
    )
    warnings = []
    needs_override = False
    if membership is None:
        warnings.append({"code": "no_membership", "message": "This member has no membership."})
        needs_override = True
    elif info["status"] == "cancelled":
        warnings.append({"code": "membership_cancelled", "message": "Membership is cancelled."})
        needs_override = True
    elif info["status"] == "frozen":
        warnings.append(
            {
                "code": "membership_frozen",
                "message": f"Membership is frozen until {membership.frozen_until}.",
            }
        )
    elif info["status"] == "expired":
        warnings.append(
            {
                "code": "membership_expired",
                "message": f"Membership expired on {membership.expiry_date}.",
            }
        )
        if info["in_grace"]:
            warnings.append(
                {
                    "code": "grace_period",
                    "message": f"In grace period. {info['grace_days_left']} day(s) left.",
                }
            )
        else:
            needs_override = True
    balance = get_member_balance(member=member)
    if balance > ZERO:
        warnings.append({"code": "dues", "message": f"Outstanding dues: {balance}."})
    return warnings, needs_override


def check_in_member(*, member, user, method=Attendance.Method.MANUAL, override_reason="", now=None):
    """Check in once per day; a repeat scan returns the same visit (FR-25 to FR-27, FR-66)."""
    tenant = require_tenant(user)
    now = now or timezone.now()
    today = timezone.localdate(now)
    with transaction.atomic():
        member = Member.all_objects.select_for_update().get(pk=member.pk, tenant=tenant)
        if member.archived_at is not None:
            raise DomainError("An archived member cannot check in.", code="member_archived")
        warnings, needs_override = check_in_warnings(tenant=tenant, member=member, today=today)
        existing = Attendance.all_objects.filter(tenant=tenant, member=member, date=today).first()
        if existing is not None:
            return existing, False, warnings
        override_reason = (override_reason or "").strip()
        if needs_override and not override_reason:
            raise DomainError(
                "A recorded override reason is required to check in this member.",
                code="override_reason_required",
                errors={"override_reason": ["This field is required."]},
            )
        attendance = Attendance.all_objects.create(
            tenant=tenant,
            member=member,
            date=today,
            check_in_at=now,
            method=method,
            recorded_by=user,
            override_reason=override_reason,
        )
    return attendance, True, warnings


def check_out_member(*, attendance, user, now=None):
    """Set the check-out time once (FR-27)."""
    tenant = require_tenant(user)
    with transaction.atomic():
        attendance = Attendance.all_objects.select_for_update().get(pk=attendance.pk, tenant=tenant)
        if attendance.check_out_at is None:
            attendance.check_out_at = now or timezone.now()
            attendance.save(update_fields=["check_out_at", "updated_at"])
    return attendance


def _require_active_tenant_user(*, tenant, target):
    if target.tenant_id != tenant.id or not target.is_active:
        raise DomainError("This staff account is not active in your gym.", code="staff_not_found")
    return target


def staff_check_in(*, actor, target=None, note="", now=None):
    """Record a staff check-in once per day (FR-29)."""
    from accounts.models import User

    tenant = require_tenant(actor)
    target = target or actor
    now = now or timezone.now()
    today = timezone.localdate(now)
    with transaction.atomic():
        if target.pk == actor.pk:
            _require_active_tenant_user(tenant=tenant, target=target)
        else:
            locked = User.objects.select_for_update().get(pk=target.pk)
            _require_active_tenant_user(tenant=tenant, target=locked)
        existing = StaffAttendance.all_objects.filter(
            tenant=tenant, user=target, date=today
        ).first()
        if existing is not None:
            return existing, False
        record = StaffAttendance.all_objects.create(
            tenant=tenant,
            user=target,
            date=today,
            check_in_at=now,
            note=note.strip(),
            recorded_by=actor,
        )
    return record, True


def staff_check_out(*, record, actor, now=None):
    """Set the staff check-out time once (FR-29)."""
    tenant = require_tenant(actor)
    with transaction.atomic():
        record = StaffAttendance.all_objects.select_for_update().get(pk=record.pk, tenant=tenant)
        if record.check_out_at is None:
            record.check_out_at = now or timezone.now()
            record.save(update_fields=["check_out_at", "updated_at"])
    return record


def create_group(*, data, user):
    tenant = require_tenant(user)
    name = data["name"].strip()
    if len(name) < 2:
        raise DomainError("Enter a group name of at least 2 characters.", code="group_name")
    with transaction.atomic():
        if Group.all_objects.filter(tenant=tenant, name__iexact=name).exists():
            raise DomainError("A group with this name already exists.", code="group_exists")
        group = Group.all_objects.create(
            tenant=tenant,
            name=name,
            description=data.get("description", "").strip(),
            created_by=user,
        )
    return group


def update_group(*, group, data):
    if "name" in data:
        name = data["name"].strip()
        if len(name) < 2:
            raise DomainError("Enter a group name of at least 2 characters.", code="group_name")
        duplicate = Group.all_objects.filter(tenant=group.tenant, name__iexact=name).exclude(
            pk=group.pk
        )
        if duplicate.exists():
            raise DomainError("A group with this name already exists.", code="group_exists")
        group.name = name
    if "description" in data:
        group.description = data["description"].strip()
    if "is_active" in data:
        group.is_active = bool(data["is_active"])
    group.save()
    return group


def add_group_member(*, group, member):
    if group.tenant_id != member.tenant_id:
        raise DomainError("Member not found.", code="member_not_found")
    if member.archived_at is not None:
        raise DomainError("An archived member cannot join a group.", code="member_archived")
    if not group.is_active:
        raise DomainError("This group is inactive.", code="group_inactive")
    record, _ = GroupMember.all_objects.get_or_create(
        tenant=group.tenant, group=group, member=member
    )
    return record


def remove_group_member(*, group, member):
    GroupMember.all_objects.filter(tenant=group.tenant, group=group, member=member).delete()


def group_check_in(*, group, user, override_reason="", method=Attendance.Method.MANUAL):
    """Check in several group members at once (FR-68); one visit per member per day."""
    tenant = require_tenant(user)
    if not group.is_active:
        raise DomainError("This group is inactive.", code="group_inactive")
    results = []
    members = (
        GroupMember.all_objects.filter(tenant=tenant, group=group)
        .select_related("member")
        .order_by("id")
    )
    for row in members:
        member = row.member
        entry = {
            "member": member.id,
            "member_code": member.member_code,
            "member_name": member.full_name,
        }
        try:
            _, created, warnings = check_in_member(
                member=member,
                user=user,
                method=method,
                override_reason=override_reason,
            )
        except DomainError as exc:
            entry.update({"status": "skipped", "message": exc.message, "warnings": []})
        else:
            if created:
                entry["status"] = "checked_in"
            else:
                entry["status"] = "already_checked_in"
            entry["message"] = ""
            entry["warnings"] = warnings
        results.append(entry)
    return results


def enrol_credential(*, member, kind, code, user, label="", consent_given=False, template=""):
    """Enrol or replace a fingerprint or card; consent is required (FR-57, FR-58)."""
    from core.crypto import encrypt_text, hash_credential_code

    tenant = require_tenant(user)
    if member.tenant_id != tenant.id:
        raise DomainError("Member not found.", code="member_not_found")
    if member.archived_at is not None:
        raise DomainError("An archived member cannot enrol a credential.", code="member_archived")
    if kind not in MemberCredential.Kind.values:
        raise DomainError("Choose fingerprint or card.", code="credential_kind")
    if not consent_given:
        raise DomainError(
            "Record the member's consent before storing a credential.",
            code="consent_required",
        )
    code = (code or "").strip()
    if len(code) < 3:
        raise DomainError("Enter the card code or fingerprint template.", code="credential_code")
    code_hash = hash_credential_code(code)
    with transaction.atomic():
        in_use = (
            MemberCredential.all_objects.filter(
                tenant=tenant, kind=kind, code_hash=code_hash, is_active=True
            )
            .exclude(member=member)
            .exists()
        )
        if in_use:
            raise DomainError(
                "This credential is already enrolled to another member.",
                code="credential_in_use",
            )
        MemberCredential.all_objects.filter(
            tenant=tenant, member=member, kind=kind, is_active=True
        ).update(is_active=False)
        credential = MemberCredential.all_objects.create(
            tenant=tenant,
            member=member,
            kind=kind,
            label=label.strip(),
            code_hash=code_hash,
            template_encrypted=encrypt_text(template or code),
            consent_given=True,
            enrolled_by=user,
        )
    from audit.models import AuditLog
    from audit.services import record_audit

    record_audit(
        actor=user,
        action=AuditLog.Action.UPDATE,
        entity_type=AuditLog.Entity.MEMBER,
        entity_id=member.id,
        summary=f"Enrolled {kind} for {member.member_code}",
        new_values={"kind": kind, "credential": credential.id},
    )
    return credential


def remove_credential(*, credential, user):
    tenant = require_tenant(user)
    with transaction.atomic():
        credential = MemberCredential.all_objects.select_for_update().get(
            pk=credential.pk, tenant=tenant
        )
        if credential.is_active:
            credential.is_active = False
            credential.save(update_fields=["is_active", "updated_at"])
            from audit.models import AuditLog
            from audit.services import record_audit

            record_audit(
                actor=user,
                action=AuditLog.Action.UPDATE,
                entity_type=AuditLog.Entity.MEMBER,
                entity_id=credential.member_id,
                summary=f"Removed {credential.kind} credential {credential.id}",
                old_values={"is_active": True},
                new_values={"is_active": False},
            )
    return credential


def device_check_in(*, kind, code, user, override_reason=""):
    """Check a member in from a fingerprint or card scan (FR-63)."""
    from core.crypto import hash_credential_code

    tenant = require_tenant(user)
    if kind not in MemberCredential.Kind.values:
        raise DomainError("Choose fingerprint or card.", code="credential_kind")
    code_hash = hash_credential_code(code or "")
    credential = (
        MemberCredential.all_objects.filter(
            tenant=tenant, kind=kind, code_hash=code_hash, is_active=True
        )
        .select_related("member")
        .first()
    )
    if credential is None:
        raise DomainError(
            "Unknown fingerprint or card.", code="credential_not_found", status_code=404
        )
    return check_in_member(
        member=credential.member,
        user=user,
        method=kind,
        override_reason=override_reason,
    )
