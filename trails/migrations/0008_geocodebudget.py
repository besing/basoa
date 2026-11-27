from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('trails', '0007_catalogue_search')]
    operations = [migrations.CreateModel(name='GeocodeBudget', fields=[('key', models.CharField(max_length=40, primary_key=True, serialize=False)), ('counters', models.JSONField(default=dict))])]
