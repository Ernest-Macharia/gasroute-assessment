from django.db import models

class FuelPrice(models.Model):
    truckstop_id = models.CharField(max_length=20, unique=True)
    name = models.CharField(max_length=160)
    address = models.CharField(max_length=250, blank=True)
    city = models.CharField(max_length=100)
    state = models.CharField(max_length=2, db_index=True)
    rack_id = models.CharField(max_length=20, blank=True)
    latitude = models.FloatField(null=True, blank=True)
    longitude = models.FloatField(null=True, blank=True)
    coordinate_accuracy = models.CharField(max_length=32, blank=True)
    price_per_gallon = models.DecimalField(max_digits=5, decimal_places=3)
    source_updated_at = models.DateField(null=True, blank=True)

    class Meta:
        ordering = ["state", "price_per_gallon"]

