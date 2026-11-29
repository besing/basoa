from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('trails', '0010_outing_public_transport')]
    operations = [migrations.CreateModel(name='TransportCatalogue', fields=[
        ('id', models.CharField(default='active', max_length=30, primary_key=True, serialize=False)),
        ('metadata', models.JSONField(default=dict)),
    ])]
