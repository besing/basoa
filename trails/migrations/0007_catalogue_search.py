from django.db import migrations, models
import django.contrib.gis.db.models.fields
import django.db.models.deletion


def seed_bilbao(apps, schema_editor):
    from django.contrib.gis.geos import Point
    Province = apps.get_model('trails', 'Province')
    province = Province.objects.filter(code='48').first()
    if province:
        apps.get_model('trails', 'Location').objects.get_or_create(id='bilbao', defaults=dict(name='Bilbao', province=province, point=Point(-2.935, 43.263, srid=4326)))


class Migration(migrations.Migration):
    dependencies = [('trails', '0006_forecastsnapshot_forecasts_and_more')]
    operations = [
        migrations.AddField(model_name='outing', name='route_shape', field=models.CharField(default='unknown', max_length=12)),
        migrations.AddField(model_name='outing', name='quality_flags', field=models.JSONField(blank=True, default=list)),
        migrations.AddConstraint(model_name='outing', constraint=models.UniqueConstraint(fields=('trail',), name='one_outing_per_trail')),
        migrations.CreateModel(name='Location', fields=[('id', models.CharField(max_length=100, primary_key=True, serialize=False)), ('name', models.CharField(max_length=300)), ('point', django.contrib.gis.db.models.fields.PointField(srid=4326)), ('province', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, to='trails.province'))]),
        migrations.RunSQL('CREATE INDEX outings_geography_idx ON trails_outing USING gist ((geometry::geography))', 'DROP INDEX outings_geography_idx'),
        migrations.RunPython(seed_bilbao, migrations.RunPython.noop),
    ]
