import csv
from decimal import Decimal, InvalidOperation
from pathlib import Path
import requests
import time
from django.conf import settings

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from planner.models import FuelPrice


class Command(BaseCommand):
    help = "Import truck stop fuel prices from the assessment CSV"

    def add_arguments(self, parser):
        parser.add_argument("csv_path", nargs="?", help="CSV path (defaults to planner/fuel-prices-for-be-assessment.csv)")

    @transaction.atomic
    def handle(self, *args, **options):
        path = Path(options["csv_path"] or Path(__file__).resolve().parents[2] / "fuel-prices-for-be-assessment.csv")
        if not path.is_file():
            raise CommandError(f"Fuel price CSV not found: {path}")
        expected = {"OPIS Truckstop ID", "Truckstop Name", "Address", "City", "State", "Rack ID", "Retail Price"}
        with path.open(newline="", encoding="utf-8-sig") as source:
            reader = csv.DictReader(source)
            if not expected.issubset(reader.fieldnames or []):
                raise CommandError(f"CSV must contain columns: {', '.join(sorted(expected))}")
            records = {}
            for line, row in enumerate(reader, start=2):
                try:
                    price = Decimal(row["Retail Price"].strip()).quantize(Decimal("0.001"))
                    if price <= 0:
                        raise InvalidOperation
                except (InvalidOperation, AttributeError):
                    raise CommandError(f"Invalid Retail Price on CSV line {line}")
                truckstop_id = row["OPIS Truckstop ID"].strip()
                if not truckstop_id or not row["State"].strip():
                    raise CommandError(f"Missing truckstop ID or state on CSV line {line}")
                records[truckstop_id] = FuelPrice(
                    truckstop_id=truckstop_id,
                    name=row["Truckstop Name"].strip(),
                    address=row["Address"].strip(),
                    city=row["City"].strip(),
                    state=row["State"].strip().upper(),
                    rack_id=row["Rack ID"].strip(),
                    price_per_gallon=price,
                )
        if not records:
            raise CommandError("CSV contains no fuel price records")
        existing = {s.truckstop_id: s for s in FuelPrice.objects.only("truckstop_id", "latitude", "longitude")}
        for key, station in records.items():
            old = existing.get(key)
            if old and old.latitude is not None and old.longitude is not None:
                station.latitude, station.longitude = old.latitude, old.longitude
        # CSV addresses do not include coordinates. Geocoding thousands of rows
        # from a public service is slow and violates common free-tier limits;
        # leave coordinates empty until supplied by a licensed station dataset.
        geocoded = {}
        FuelPrice.objects.all().delete()
        FuelPrice.objects.bulk_create(records.values(), batch_size=1000)
        self.stdout.write(self.style.SUCCESS(f"Imported {len(records)} fuel prices. CSV has no coordinates; station matching requires a coordinate-enriched dataset."))
