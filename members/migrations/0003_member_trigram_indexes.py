from django.contrib.postgres.operations import TrigramExtension
from django.db import migrations

TRIGRAM_INDEXES = (
    ('members_member_full_name_trgm', 'UPPER(full_name::text)'),
    ('members_member_phone_trgm', 'UPPER(phone::text)'),
    ('members_member_code_trgm', 'UPPER(member_code::text)'),
)


def create_trigram_indexes(apps, schema_editor):
    if schema_editor.connection.vendor != 'postgresql':
        return
    for index_name, expression in TRIGRAM_INDEXES:
        schema_editor.execute(
            f'CREATE INDEX IF NOT EXISTS {index_name} '
            f'ON members_member USING gin ({expression} gin_trgm_ops)'
        )


def drop_trigram_indexes(apps, schema_editor):
    if schema_editor.connection.vendor != 'postgresql':
        return
    for index_name, _ in TRIGRAM_INDEXES:
        schema_editor.execute(f'DROP INDEX IF EXISTS {index_name}')


class Migration(migrations.Migration):

    dependencies = [
        ('members', '0002_member_members_mem_tenant__cf5568_idx'),
    ]

    operations = [
        TrigramExtension(),
        migrations.RunPython(create_trigram_indexes, drop_trigram_indexes),
    ]
