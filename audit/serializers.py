from rest_framework import serializers

from .models import AuditLog


class AuditLogSerializer(serializers.ModelSerializer):
    actor_username = serializers.CharField(
        source='actor.username', read_only=True, default=None
    )

    class Meta:
        model = AuditLog
        fields = [
            'id',
            'actor',
            'actor_username',
            'action',
            'entity_type',
            'entity_id',
            'summary',
            'old_values',
            'new_values',
            'created_at',
        ]
        read_only_fields = fields
