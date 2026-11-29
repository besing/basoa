from django.db import migrations, models

class Migration(migrations.Migration):
    dependencies = [("trails", "0009_remove_access_point_flag")]
    operations = [migrations.AddField(model_name="outing", name="public_transport", field=models.JSONField(default=dict, blank=True))]
