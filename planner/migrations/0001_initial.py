from django.db import migrations, models

class Migration(migrations.Migration):
    initial = True
    dependencies = []
    operations = [migrations.CreateModel(name="FuelPrice", fields=[("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")), ("truckstop_id", models.CharField(max_length=20, unique=True)), ("name", models.CharField(max_length=160)), ("address", models.CharField(blank=True, max_length=250)), ("city", models.CharField(max_length=100)), ("state", models.CharField(db_index=True, max_length=2)), ("rack_id", models.CharField(blank=True, max_length=20)), ("latitude", models.FloatField(blank=True, null=True)), ("longitude", models.FloatField(blank=True, null=True)), ("coordinate_accuracy", models.CharField(blank=True, max_length=32)), ("price_per_gallon", models.DecimalField(decimal_places=3, max_digits=5)), ("source_updated_at", models.DateField(blank=True, null=True))], options={"ordering": ["state", "price_per_gallon"]})]
