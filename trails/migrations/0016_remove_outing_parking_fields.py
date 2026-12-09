from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [
        ("trails", "0015_national_park_routes"),
    ]

    operations = [
        migrations.RemoveField(model_name="outing", name="parking"),
        migrations.RemoveField(model_name="outing", name="parking_source"),
    ]
