import time
import re

import requests
from django.core.management.base import BaseCommand
from django.db.models import Q

from planner.models import FuelPrice


STATE_NAMES = {
    "AL":"Alabama", "AK":"Alaska", "AZ":"Arizona", "AR":"Arkansas", "CA":"California",
    "CO":"Colorado", "CT":"Connecticut", "DE":"Delaware", "FL":"Florida", "GA":"Georgia",
    "HI":"Hawaii", "ID":"Idaho", "IL":"Illinois", "IN":"Indiana", "IA":"Iowa", "KS":"Kansas",
    "KY":"Kentucky", "LA":"Louisiana", "ME":"Maine", "MD":"Maryland", "MA":"Massachusetts",
    "MI":"Michigan", "MN":"Minnesota", "MS":"Mississippi", "MO":"Missouri", "MT":"Montana",
    "NE":"Nebraska", "NV":"Nevada", "NH":"New Hampshire", "NJ":"New Jersey", "NM":"New Mexico",
    "NY":"New York", "NC":"North Carolina", "ND":"North Dakota", "OH":"Ohio", "OK":"Oklahoma",
    "OR":"Oregon", "PA":"Pennsylvania", "RI":"Rhode Island", "SC":"South Carolina",
    "SD":"South Dakota", "TN":"Tennessee", "TX":"Texas", "UT":"Utah", "VT":"Vermont",
    "VA":"Virginia", "WA":"Washington", "WV":"West Virginia", "WI":"Wisconsin", "WY":"Wyoming",
}


class Command(BaseCommand):
    help = "Cache approximate city-center coordinates for fuel-price rows"

    def add_arguments(self, parser):
        parser.add_argument("--limit", type=int, default=0, help="Limit city/state lookups (0 means all US locations)")
        parser.add_argument("--states", nargs="*", help="Optional state codes to geocode, e.g. WA OR CA NV AZ")
        parser.add_argument("--delay", type=float, default=1.1, help="Seconds between Nominatim requests")

    def handle(self, *args, **options):
        pairs = list(FuelPrice.objects.filter(state__in=STATE_NAMES).filter(
            Q(latitude__isnull=True) | Q(longitude__isnull=True)
        ).values_list("city", "state").distinct().order_by("state", "city"))
        if options["states"]:
            selected_states = {state.upper() for state in options["states"]}
            pairs = [pair for pair in pairs if pair[1] in selected_states]
        if options["limit"]:
            pairs = pairs[:options["limit"]]
        session = requests.Session()
        resolved = failed = 0
        for index, (city, state) in enumerate(pairs, start=1):
            original_city = city
            city = re.sub(r"\s+", " ", city).strip().strip(",")
            state_name = STATE_NAMES[state]
            try:
                response = session.get("https://nominatim.openstreetmap.org/search", params={"q": f"{city}, {state_name}, USA", "format": "jsonv2", "limit": 5, "countrycodes": "us", "addressdetails": 1}, headers={"User-Agent": "GasRouteAssessment/1.0 (city-center fuel estimate)"}, timeout=(3, 12))
                response.raise_for_status()
                results = response.json()
                match = next((item for item in results if item.get("address", {}).get("country_code") == "us" and item.get("address", {}).get("state") == state_name), None)
                if match:
                    FuelPrice.objects.filter(city=original_city, state=state).update(
                        latitude=float(match["lat"]), longitude=float(match["lon"]),
                        coordinate_accuracy="city_state_estimate",
                    )
                    resolved += 1
                else:
                    # Secondary provider helps with localities missing from OSM.
                    fallback = session.get("https://geocoding-api.open-meteo.com/v1/search", params={"name": city, "count": 100, "language": "en", "format": "json"}, timeout=(3, 12))
                    fallback.raise_for_status()
                    candidates = fallback.json().get("results", [])
                    match = next((item for item in candidates if item.get("country_code") == "US" and item.get("admin1") == state_name), None)
                    if match:
                        FuelPrice.objects.filter(city=original_city, state=state).update(latitude=match["latitude"], longitude=match["longitude"], coordinate_accuracy="city_state_estimate")
                        resolved += 1
                    else:
                        failed += 1
            except (requests.RequestException, ValueError, KeyError):
                failed += 1
            if index % 25 == 0 or index == len(pairs):
                self.stdout.write(f"Processed {index}/{len(pairs)} city/state pairs; resolved {resolved}, unresolved {failed}")
            if index < len(pairs):
                time.sleep(max(0, options["delay"]))
        self.stdout.write(self.style.SUCCESS(f"Resolved {resolved}/{len(pairs)} locations; unresolved {failed}. Coordinates are city-level estimates."))
