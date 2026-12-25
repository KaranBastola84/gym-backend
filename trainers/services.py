from audit.models import AuditLog
from audit.services import record_audit
from core.exceptions import DomainError
from core.tenancy import require_tenant
from members.models import Member

from .models import Trainer

TRAINER_FIELDS = ("full_name", "phone", "specialty", "working_hours", "bio", "is_active", "user")


def _clean_name(name):
    name = name.strip()
    if len(name) < 2:
        raise DomainError("Enter the trainer's full name.", code="trainer_name")
    return name


def create_trainer(*, data, user):
    tenant = require_tenant(user)
    data = dict(data)
    data["full_name"] = _clean_name(data["full_name"])
    if data.get("user") is not None and data["user"].tenant_id != tenant.id:
        raise DomainError("Staff account not found.", code="staff_not_found")
    trainer = Trainer.all_objects.create(tenant=tenant, created_by=user, **data)
    record_audit(
        actor=user,
        action=AuditLog.Action.CREATE,
        entity_type=AuditLog.Entity.TRAINER,
        entity_id=trainer.id,
        summary=f"Created trainer {trainer.full_name}",
        new_values={"full_name": trainer.full_name, "specialty": trainer.specialty},
    )
    return trainer


def update_trainer(*, trainer, data, user):
    old_values = {"full_name": trainer.full_name, "specialty": trainer.specialty}
    if "full_name" in data:
        trainer.full_name = _clean_name(data["full_name"])
    if "user" in data and data["user"] is not None:
        if data["user"].tenant_id != trainer.tenant_id:
            raise DomainError("Staff account not found.", code="staff_not_found")
    for field in TRAINER_FIELDS:
        if field in data:
            setattr(trainer, field, data[field])
    trainer.save()
    record_audit(
        actor=user,
        action=AuditLog.Action.UPDATE,
        entity_type=AuditLog.Entity.TRAINER,
        entity_id=trainer.id,
        summary=f"Updated trainer {trainer.full_name}",
        old_values=old_values,
        new_values={"full_name": trainer.full_name, "specialty": trainer.specialty},
    )
    return trainer


def deactivate_trainer(*, trainer, user):
    if trainer.is_active:
        trainer.is_active = False
        trainer.save(update_fields=["is_active", "updated_at"])
        record_audit(
            actor=user,
            action=AuditLog.Action.DEACTIVATE,
            entity_type=AuditLog.Entity.TRAINER,
            entity_id=trainer.id,
            summary=f"Deactivated trainer {trainer.full_name}",
            old_values={"is_active": True},
            new_values={"is_active": False},
        )
    return trainer


def assign_trainer(*, member, trainer, user):
    """Assign or clear a member's personal trainer (FR-31)."""
    if member.tenant_id != user.tenant_id:
        raise DomainError("Member not found.", code="member_not_found")
    if trainer is not None:
        if trainer.tenant_id != member.tenant_id or not trainer.is_active:
            raise DomainError("This trainer is not active.", code="trainer_inactive")
    member = Member.all_objects.get(pk=member.pk)
    old_trainer = member.trainer.full_name if member.trainer_id else ""
    member.trainer = trainer
    member.save(update_fields=["trainer", "updated_at"])
    record_audit(
        actor=user,
        action=AuditLog.Action.ASSIGN_TRAINER,
        entity_type=AuditLog.Entity.MEMBER,
        entity_id=member.id,
        summary=(
            f"Set trainer of {member.member_code} "
            f"to {trainer.full_name if trainer else 'none'}"
        ),
        old_values={"trainer": old_trainer},
        new_values={"trainer": trainer.full_name if trainer else ""},
    )
    return member
