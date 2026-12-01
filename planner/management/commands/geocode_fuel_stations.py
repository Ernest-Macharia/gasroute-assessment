import time
import requests
from django.conf import settings
from django.core.management.base import BaseCommand
from django.db.models import Q
from planner.models import FuelPrice

class Command(BaseCommand):
    help = "Geocode distinct station cities for route proximity matching"

    def add_arguments(self, parser):
        parser.add_argument("--limit", type=int, default=0, help="Maximum city/state locations to geocode (0 means all)")

    def handle(self, *args, **options):
        queryset = FuelPrice.objects.filter(Q(latitude__isnull=True) | Q(longitude__isnull=True)).values_list("city", "state").distinct()
        places = list(queryset)
        if options["limit"]:
            places = places[:options["limit"]]
        updated = 0
        session = requests.Session()
        for index, (city, state) in enumerate(places):
            try:
                response = session.get(f"{settings.GEOCODING_BASE_URL}/search", params={"q": f"{city}, {state}, USA", "format": "jsonv2", "limit": 1, "countrycodes": "us"}, headers={"User-Agent": "GasRouteAssessment/1.0 (route station import)"}, timeout=(3, 10))
                response.raise_for_status()
                result = response.json()
                if result:
                    lat, lon = float(result[0]["lat"]), float(result[0]["lon"])
                    FuelPrice.objects.filter(city=city, state=state).update(latitude=lat, longitude=lon)
                    updated += 1
            except (requests.RequestException, ValueError, KeyError):
                self.stderr.write(f"Skipped geocoding {city}, {state}")
            if index + 1 < len(places):
                time.sleep(1.05)  # comply with public Nominatim's request rate
        self.stdout.write(self.style.SUCCESS(f"Geocoded {updated} of {len(places)} city/state pairs"))
