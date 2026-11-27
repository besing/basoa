from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [('trails', '0008_geocodebudget')]
    operations = [
        migrations.RunSQL(
            "UPDATE trails_outing SET quality_flags = quality_flags - 'Access point unverified' "
            "WHERE quality_flags ? 'Access point unverified'",
            migrations.RunSQL.noop,
        ),
    ]
