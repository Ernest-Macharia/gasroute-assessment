import requests
from django.conf import settings
from .models import FuelPrice

class RouteError(Exception):
    pass

def geocode(place):
    try:
        r = requests.get(f"{settings.GEOCODING_BASE_URL}/search", params={"q": place, "format": "jsonv2", "limit": 1, "countrycodes": "us", "addressdetails": 1}, headers={"User-Agent": "GasRouteAssessment/1.0 (route planning demo)"}, timeout=(3, 8))
        r.raise_for_status()
        results = r.json()
    except requests.RequestException as exc:
        raise RouteError("Geocoding service is temporarily unavailable") from exc
    if not results:
        raise RouteError(f"Could not find a US location for '{place}'")
    item = results[0]
    country_code = item.get("address", {}).get("country_code") or item.get("address", {}).get("country-code")
    if country_code != "us":
        raise RouteError("Start and finish must be within the United States")
    return [float(item["lon"]), float(item["lat"])], item.get("display_name", place)

def get_route(start, finish):
    coords = f"{start[0]},{start[1]};{finish[0]},{finish[1]}"
    try:
        r = requests.get(f"{settings.ROUTING_BASE_URL}/route/v1/driving/{coords}", params={"overview": "full", "geometries": "geojson", "steps": "false", "alternatives": "false"}, timeout=(3, 12))
        r.raise_for_status()
        data = r.json()
    except requests.RequestException as exc:
        raise RouteError("Routing service is temporarily unavailable") from exc
    if data.get("code") != "Ok" or not data.get("routes"):
        raise RouteError("No driving route found between these locations")
    route = data["routes"][0]
    return route["geometry"], route["distance"] / 1609.344

def plan_stops(coordinates, distance_miles):
    """Find low-cost reachable stations near the route, subject to max range."""
    if distance_miles <= 0:
        return [], 0.0
    from math import radians, sin, cos, sqrt, atan2

    stations = list(FuelPrice.objects.exclude(latitude__isnull=True).exclude(longitude__isnull=True))
    if not stations:
        raise RouteError("Fuel price rows are loaded, but the supplied CSV contains no station coordinates. Import a coordinate-enriched station dataset before requesting fuel stops.")
    segments = []
    for a, b in zip(coordinates, coordinates[1:]):
        lat1, lon1, lat2, lon2 = radians(a[1]), radians(a[0]), radians(b[1]), radians(b[0])
        h = sin((lat2-lat1)/2)**2 + cos(lat1)*cos(lat2)*sin((lon2-lon1)/2)**2
        segments.append(3958.8 * 2 * atan2(sqrt(h), sqrt(1-h)))
    polyline_length = sum(segments)
    if not polyline_length:
        raise RouteError("Route geometry is unavailable")
    route_samples, progress = [], 0.0
    for i, point in enumerate(coordinates):
        if i:
            progress += segments[i-1]
        mile = progress / polyline_length * distance_miles
        route_samples.append((mile, point))

    def haversine_miles(a, b):
        lat1, lon1, lat2, lon2 = radians(a[1]), radians(a[0]), radians(b[1]), radians(b[0])
        h = sin((lat2-lat1)/2)**2 + cos(lat1)*cos(lat2)*sin((lon2-lon1)/2)**2
        return 3958.8 * 2 * atan2(sqrt(h), sqrt(1-h))

    # Station coordinates are geocoded once per city/state and stored during import.
    candidates = []
    def haversine_miles(a, b):
        lat1, lon1, lat2, lon2 = radians(a[1]), radians(a[0]), radians(b[1]), radians(b[0])
        h = sin((lat2-lat1)/2)**2 + cos(lat1)*cos(lat2)*sin((lon2-lon1)/2)**2
        return 3958.8 * 2 * atan2(sqrt(h), sqrt(1-h))

    for station in stations:
        loc = [station.longitude, station.latitude]
        nearest = min(route_samples, key=lambda sample: haversine_miles(loc, sample[1]))
        offset = haversine_miles(loc, nearest[1])
        if offset <= 15:
            candidates.append({"mile": nearest[0], "coordinates": loc, "price": float(station.price_per_gallon), "state": station.state, "name": station.name, "city": station.city, "truckstop_id": station.truckstop_id, "offset_miles": offset})
    candidates.sort(key=lambda c: c["mile"])
    if not candidates and distance_miles > 500:
        raise RouteError("No geocoded fuel stations were found within 15 miles of the route")
    stops, position, total = [], 0.0, 0.0
    while distance_miles - position > 500:
        reachable = [c for c in candidates if position + 1 < c["mile"] <= position + 500]
        if not reachable:
            raise RouteError(f"No listed fuel station was found within 15 miles of the route and 500-mile range after mile {position:.1f}")
        # If a station within range is cheaper than all later reachable stations,
        # stop there; otherwise continue until the next cheaper price.
        furthest = max(reachable, key=lambda c: c["mile"])
        cheaper = [c for c in reachable if c["price"] < furthest["price"]]
        stop = min(cheaper, key=lambda c: c["mile"]) if cheaper else furthest
        leg = stop["mile"] - position
        cost = leg / 10 * stop["price"]
        total += cost
        stops.append({"mile_marker": round(stop["mile"], 1), "station_id": stop["truckstop_id"], "name": stop["name"], "city": stop["city"], "state": stop["state"], "coordinates": {"longitude": stop["coordinates"][0], "latitude": stop["coordinates"][1]}, "route_offset_miles": round(stop["offset_miles"], 1), "price_per_gallon": round(stop["price"], 3), "estimated_cost_usd": round(cost, 2)})
        position = stop["mile"]
    remaining = distance_miles - position
    final_reachable = [c for c in candidates if position < c["mile"] <= distance_miles]
    final_price = min((c["price"] for c in final_reachable), default=stop["price"] if stops else min(float(s.price_per_gallon) for s in stations))
    total += remaining / 10 * final_price
    return stops, total
