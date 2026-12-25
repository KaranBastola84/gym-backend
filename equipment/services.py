from django.db import transaction
from django.utils import timezone

from audit.models import AuditLog
from audit.services import record_audit
from core.exceptions import DomainError
from core.tenancy import require_tenant

from .models import Equipment, EquipmentFault

EQUIPMENT_FIELDS = (
    "name",
    "category",
    "serial_number",
    "purchase_date",
    "condition",
    "service_due_date",
    "notes",
    "is_active",
)


def _clean_equipment_data(data):
    data = dict(data)
    if "name" in data:
        name = data["name"].strip()
        if len(name) < 2:
            raise DomainError("Enter an equipment name.", code="equipment_name")
        data["name"] = name
    return data


def create_equipment(*, data, user):
    tenant = require_tenant(user)
    data = _clean_equipment_data(data)
    equipment = Equipment.all_objects.create(tenant=tenant, created_by=user, **data)
    record_audit(
        actor=user,
        action=AuditLog.Action.CREATE,
        entity_type=AuditLog.Entity.EQUIPMENT,
        entity_id=equipment.id,
        summary=f"Added equipment {equipment.name}",
        new_values={"name": equipment.name, "condition": equipment.condition},
    )
    return equipment


def update_equipment(*, equipment, data, user):
    old_values = {"name": equipment.name, "condition": equipment.condition}
    data = _clean_equipment_data(data)
    for field in EQUIPMENT_FIELDS:
        if field in data:
            setattr(equipment, field, data[field])
    equipment.save()
    record_audit(
        actor=user,
        action=AuditLog.Action.UPDATE,
        entity_type=AuditLog.Entity.EQUIPMENT,
        entity_id=equipment.id,
        summary=f"Updated equipment {equipment.name}",
        old_values=old_values,
        new_values={"name": equipment.name, "condition": equipment.condition},
    )
    return equipment


def deactivate_equipment(*, equipment, user):
    if equipment.is_active:
        equipment.is_active = False
        equipment.save(update_fields=["is_active", "updated_at"])
        record_audit(
            actor=user,
            action=AuditLog.Action.DEACTIVATE,
            entity_type=AuditLog.Entity.EQUIPMENT,
            entity_id=equipment.id,
            summary=f"Deactivated equipment {equipment.name}",
            old_values={"is_active": True},
            new_values={"is_active": False},
        )
    return equipment


def report_fault(*, equipment, description, user):
    """Any staff member can report a fault (FR-34)."""
    tenant = require_tenant(user)
    if equipment.tenant_id != tenant.id:
        raise DomainError("Equipment not found.", code="equipment_not_found")
    description = description.strip()
    if len(description) < 3:
        raise DomainError("Describe the fault.", code="fault_description")
    with transaction.atomic():
        fault = EquipmentFault.all_objects.create(
            tenant=tenant,
            equipment=equipment,
            description=description,
            reported_by=user,
        )
        if equipment.condition != Equipment.Condition.NEEDS_REPAIR:
            equipment.condition = Equipment.Condition.NEEDS_REPAIR
            equipment.save(update_fields=["condition", "updated_at"])
        record_audit(
            actor=user,
            action=AuditLog.Action.REPORT_FAULT,
            entity_type=AuditLog.Entity.EQUIPMENT,
            entity_id=equipment.id,
            summary=f"Reported a fault on {equipment.name}",
            new_values={"fault": fault.id, "description": description},
        )
    return fault


def update_fault(*, fault, status, resolution_notes, user):
    """Move a fault to in repair or resolved (FR-34)."""
    tenant = require_tenant(user)
    with transaction.atomic():
        fault = EquipmentFault.all_objects.select_for_update().get(pk=fault.pk, tenant=tenant)
        old_status = fault.status
        if status not in EquipmentFault.Status.values:
            raise DomainError("Choose a valid fault status.", code="fault_status")
        fault.status = status
        if "resolution_notes" in resolution_notes:
            fault.resolution_notes = resolution_notes["resolution_notes"].strip()
        if status == EquipmentFault.Status.RESOLVED:
            fault.resolved_at = timezone.now()
            fault.resolved_by = user
            equipment = Equipment.all_objects.get(pk=fault.equipment_id)
            equipment.condition = Equipment.Condition.GOOD
            equipment.save(update_fields=["condition", "updated_at"])
        fault.save()
        record_audit(
            actor=user,
            action=AuditLog.Action.RESOLVE_FAULT,
            entity_type=AuditLog.Entity.EQUIPMENT,
            entity_id=fault.equipment_id,
            summary=f"Updated fault {fault.id} on {fault.equipment.name} to {status}",
            old_values={"status": old_status},
            new_values={"status": status, "resolution_notes": fault.resolution_notes},
        )
    return fault
