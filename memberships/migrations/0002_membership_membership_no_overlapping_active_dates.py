from django.conf import settings
from django.contrib.postgres.constraints import ExclusionConstraint
from django.contrib.postgres.fields.ranges import DateRangeField
from django.contrib.postgres.operations import BtreeGistExtension
from django.db import migrations, models


def cancel_overlapping_active_memberships(apps, schema_editor):
    """Keep the earliest membership and cancel later active overlaps before adding the constraint."""
    Membership = apps.get_model('memberships', 'Membership')
    active = Membership.objects.filter(status='active').order_by(
        'tenant_id', 'member_id', 'start_date', 'id'
    )
    ranges = {}
    for membership in active.iterator():
        key = (membership.tenant_id, membership.member_id)
        overlapping = any(
            membership.start_date <= end and membership.expiry_date >= start
            for start, end in ranges.get(key, [])
        )
        if overlapping:
            membership.status = 'cancelled'
            membership.cancel_reason = 'Data migration: overlapping active membership'
            membership.save(update_fields=['status', 'cancel_reason'])
        else:
            ranges.setdefault(key, []).append(
                (membership.start_date, membership.expiry_date)
            )


class Migration(migrations.Migration):

    dependencies = [
        ('core', '0001_initial'),
        ('members', '0003_member_trigram_indexes'),
        ('memberships', '0001_initial'),
        ('plans', '0001_initial'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        BtreeGistExtension(),
        migrations.RunPython(
            cancel_overlapping_active_memberships, migrations.RunPython.noop
        ),
        migrations.AddConstraint(
            model_name='membership',
            constraint=ExclusionConstraint(
                condition=models.Q(('status', 'active')),
                expressions=[
                    ('tenant', '='),
                    ('member', '='),
                    (
                        models.Func(
                            models.F('start_date'),
                            models.F('expiry_date'),
                            models.Value('[]'),
                            function='daterange',
                            output_field=DateRangeField(),
                        ),
                        '&&',
                    ),
                ],
                name='membership_no_overlapping_active_dates',
            ),
        ),
    ]
