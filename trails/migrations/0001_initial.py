import django.contrib.gis.db.models.fields
import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    initial = True
    dependencies = []

    operations = [
        migrations.CreateModel(
            name="Trail",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("source_id", models.CharField(max_length=100, unique=True)),
                ("name", models.CharField(max_length=300)),
                ("category", models.CharField(choices=[
                    ("GR", "Gran Recorrido"), ("PR", "Pequeño Recorrido"), ("SL", "Sendero Local"),
                ], max_length=2)),
                ("geometry", django.contrib.gis.db.models.fields.MultiLineStringField(srid=4326)),
                ("published_length_m", models.PositiveIntegerField(blank=True, null=True)),
                ("source_url", models.URLField()),
                ("source_date", models.DateField(blank=True, null=True)),
                ("attribution", models.CharField(max_length=250)),
            ],
        ),
        migrations.CreateModel(
            name="Outing",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("name", models.CharField(max_length=300)),
                ("geometry", django.contrib.gis.db.models.fields.MultiLineStringField(srid=4326)),
                ("walking_start", django.contrib.gis.db.models.fields.PointField(geography=True, srid=4326)),
                ("parking", django.contrib.gis.db.models.fields.PointField(blank=True, geography=True, null=True, srid=4326)),
                ("parking_source", models.URLField(blank=True)),
                ("walking_length_m", models.PositiveIntegerField()),
                ("ascent_m", models.PositiveIntegerField(blank=True, null=True)),
                ("descent_m", models.PositiveIntegerField(blank=True, null=True)),
                ("return_plan", models.TextField()),
                ("difficulty", models.CharField(blank=True, max_length=100)),
                ("surface", models.CharField(blank=True, max_length=200)),
                ("trail", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="outings", to="trails.trail")),
            ],
        ),
        migrations.CreateModel(
            name="AccessNotice",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("affected_segment", models.CharField(blank=True, max_length=300)),
                ("authority", models.CharField(max_length=200)),
                ("source_url", models.URLField()),
                ("summary", models.TextField()),
                ("starts_on", models.DateField()),
                ("ends_on", models.DateField(blank=True, help_text="Last affected day, if known.", null=True)),
                ("checked_on", models.DateField()),
                ("trail", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="access_notices", to="trails.trail")),
            ],
        ),
    ]
