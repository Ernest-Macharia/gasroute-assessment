import csv
from decimal import Decimal, InvalidOperation
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from planner.models import FuelPrice


class Command(BaseCommand):
    help = "Import the assessment's truck-stop fuel price CSV"

    def add_arguments(self, parser):
        parser.add_argument("csv_path", nargs="?", help="CSV path (defaults to the bundled assessment file)")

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
                station_id = row["OPIS Truckstop ID"].strip()
                if not station_id or not row["State"].strip():
                    raise CommandError(f"Missing station ID or state on CSV line {line}")
                records[station_id] = FuelPrice(
                    truckstop_id=station_id,
                    name=row["Truckstop Name"].strip(),
                    address=row["Address"].strip(),
                    city=row["City"].strip(),
                    state=row["State"].strip().upper(),
                    rack_id=row["Rack ID"].strip(),
                    price_per_gallon=price,
                )
        if not records:
            raise CommandError("CSV contains no fuel price records")
        existing = {s.truckstop_id: s for s in FuelPrice.objects.only("truckstop_id", "latitude", "longitude", "coordinate_accuracy")}
        for station_id, station in records.items():
            old = existing.get(station_id)
            if old:
                station.latitude = old.latitude
                station.longitude = old.longitude
                station.coordinate_accuracy = old.coordinate_accuracy
        FuelPrice.objects.all().delete()
        FuelPrice.objects.bulk_create(records.values(), batch_size=1000)
        self.stdout.write(self.style.SUCCESS(f"Imported {len(records)} unique truck stops. Coordinates were preserved where available; the CSV itself has no coordinates."))
