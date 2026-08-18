from datetime import date, datetime
from decimal import Decimal
from uuid import UUID

from django.db import models

from audit.models import AuditLog


def _serialize(value):
    if isinstance(value, models.Model):
        return str(value.pk)
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    if isinstance(value, (Decimal, UUID)):
        return str(value)
    return value


def record_admin_change(
    *,
    actor,
    obj,
    changed_fields,
    before=None,
    action=AuditLog.Action.UPDATE,
    venue=None,
    player=None,
    match=None,
):
    changes = {}
    for field_name in changed_fields:
        old_value = getattr(before, field_name, None) if before else None
        new_value = getattr(obj, field_name, None)
        changes[field_name] = {
            "old": _serialize(old_value),
            "new": _serialize(new_value),
        }

    AuditLog.objects.create(
        actor=actor if getattr(actor, "is_authenticated", False) else None,
        venue=venue,
        player=player,
        match=match,
        action=action,
        object_type=obj._meta.label,
        object_id=str(obj.pk),
        changes=changes,
    )
