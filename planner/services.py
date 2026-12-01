import math
import re
import hashlib

import requests
from django.conf import settings
from django.core.cache import cache

from .models import FuelPrice


class RouteError(Exception):
    pass


def geocode(place):
    key = "gasroute:geocode:" + hashlib.sha256(place.strip().casefold().encode()).hexdigest()
    cached = cache.get(key)
    if cached:
        return cached
    try:
        response = requests.get(
            f"{settings.GEOCODING_BASE_URL}/search",
            params={"q": place, "format": "jsonv2", "limit": 1, "countrycodes": "us", "addressdetails": 1},
            headers={"User-Agent": "GasRouteAssessment/1.0 (route planning demo)"}, timeout=(3, 8),
        )
        response.raise_for_status()
        results = response.json()
    except requests.RequestException as exc:
        raise RouteError("Geocoding service is temporarily unavailable") from exc
    if not results:
        raise RouteError(f"Could not find a US location for '{place}'")
    item = results[0]
    if item.get("address", {}).get("country_code") != "us":
        raise RouteError("Start and finish must be within the United States")
    result = ([float(item["lon"]), float(item["lat"])], item.get("display_name", place))
    cache.set(key, result, 60 * 60 * 24 * 30)
    return result


def get_route(start, finish):
    coords = f"{start[0]},{start[1]};{finish[0]},{finish[1]}"
    try:
        response = requests.get(
            f"{settings.ROUTING_BASE_URL}/route/v1/driving/{coords}",
            params={"overview": "full", "geometries": "geojson", "steps": "false", "alternatives": "false"}, timeout=(3, 15),
        )
        response.raise_for_status()
        data = response.json()
    except requests.RequestException as exc:
        raise RouteError("Routing service is temporarily unavailable") from exc
    if data.get("code") != "Ok" or not data.get("routes"):
        raise RouteError("No driving route found between these locations")
    route = data["routes"][0]
    return route["geometry"], route["distance"] / 1609.344


def _distance_miles(a, b):
    lat1, lon1, lat2, lon2 = map(math.radians, (a[1], a[0], b[1], b[0]))
    h = math.sin((lat2-lat1)/2)**2 + math.cos(lat1)*math.cos(lat2)*math.sin((lon2-lon1)/2)**2
    return 3958.8 * 2 * math.atan2(math.sqrt(h), math.sqrt(1-h))


def _normalize_name(value):
    return re.sub(r"[^a-z0-9]", "", value.casefold().replace("travelcenter", "travel center").replace("truckstop", "truck stop"))


def fetch_route_stations(route_coordinates, corridor_miles=2.0):
    """Query OSM fuel POIs in a few route bounding boxes; OSM POIs are not price records."""
    if not route_coordinates:
        return []
    # Overpass `around` along every route vertex is huge. Use bounded route chunks.
    stride = max(1, len(route_coordinates) // 7)
    selected = route_coordinates[::stride]
    if selected[-1] != route_coordinates[-1]:
        selected.append(route_coordinates[-1])
    radius_m = int(corridor_miles * 1609.344)
    clauses = "".join(f"node(around:{radius_m},{lat},{lon})[amenity=fuel];way(around:{radius_m},{lat},{lon})[amenity=fuel];" for lon, lat in selected)
    query = f"[out:json][timeout:25];({clauses});out center tags;"
    try:
        response = requests.post(settings.OVERPASS_URL, data={"data": query}, timeout=(5, 35), headers={"User-Agent": "GasRouteAssessment/1.0"})
        response.raise_for_status()
        payload = response.json()
    except (requests.RequestException, ValueError) as exc:
        raise RouteError("OpenStreetMap station lookup is temporarily unavailable") from exc
    results = []
    for element in payload.get("elements", []):
        tags = element.get("tags", {})
        lat = element.get("lat", element.get("center", {}).get("lat"))
        lon = element.get("lon", element.get("center", {}).get("lon"))
        if lat is None or lon is None:
            continue
        results.append({"name": tags.get("name", ""), "city": tags.get("addr:city", ""), "state": tags.get("addr:state", ""), "latitude": float(lat), "longitude": float(lon), "osm_type": element.get("type"), "osm_id": element.get("id")})
    return results


def match_route_stations(route_coordinates, corridor_miles=2.0):
    """Match OSM station POIs to supplied price rows by name and locality."""
    osm_stations = fetch_route_stations(route_coordinates, corridor_miles)
    rows = list(FuelPrice.objects.all())
    matched, seen = [], set()
    for poi in osm_stations:
        poi_name = _normalize_name(poi["name"])
        if len(poi_name) < 4:
            continue
        possible = [row for row in rows if _normalize_name(row.name) == poi_name and (not poi["state"] or row.state.casefold() == poi["state"].casefold())]
        if not possible:
            continue
        row = min(possible, key=lambda r: _distance_miles([poi["longitude"], poi["latitude"]], [r.longitude, r.latitude]) if r.latitude is not None and r.longitude is not None else 0)
        if row.truckstop_id in seen:
            continue
        seen.add(row.truckstop_id)
        matched.append({"row": row, "coordinates": [poi["longitude"], poi["latitude"]], "osm_name": poi["name"]})
    return matched


def plan_stops(coordinates, distance_miles, station_candidates=None, max_range_miles=500, mpg=10, start_price_per_gallon=None):
    """Minimize fuel cost over available price stations, respecting vehicle range."""
    if distance_miles <= 0:
        return [], 0.0
    if not coordinates or len(coordinates) < 2:
        raise RouteError("Route geometry is unavailable")
    candidates = station_candidates if station_candidates is not None else []
    if not candidates:
        raise RouteError("No fuel stations with matched prices were found along this route")
    segment_lengths = [_distance_miles(a, b) for a, b in zip(coordinates, coordinates[1:])]
    polyline_distance = sum(segment_lengths)
    if polyline_distance <= 0:
        raise RouteError("Route geometry is invalid")
    cumulative = [0.0]
    for length in segment_lengths:
        cumulative.append(cumulative[-1] + length)
    nodes = []
    for item in candidates:
        lon, lat = item["coordinates"]
        nearest_index = min(range(len(coordinates)), key=lambda idx: _distance_miles([lon, lat], coordinates[idx]))
        offset = _distance_miles([lon, lat], coordinates[nearest_index])
        if offset > 2.0:
            continue
        row = item["row"]
        nodes.append({"mile": cumulative[nearest_index] / polyline_distance * distance_miles, "price": float(row.price_per_gallon), "row": row, "coordinates": item["coordinates"], "offset": offset})
    nodes.sort(key=lambda node: node["mile"])
    nodes = [node for node in nodes if node["mile"] > 0.1 and node["mile"] < distance_miles - 0.1]
    # Initial tank has 500 miles available. At each station, buy fuel for the
    # next leg. Dynamic programming finds the least-cost feasible sequence.
    dp = [float("inf")] * (len(nodes) + 1)
    parent = [None] * (len(nodes) + 1)
    start_price = float(start_price_per_gallon) if start_price_per_gallon is not None else min((node["price"] for node in nodes[1:-1]), default=min(float(item["row"].price_per_gallon) for item in candidates))
    initial_leg = min(distance_miles, max_range_miles)
    dp[0] = initial_leg / mpg * start_price
    mile_positions = [0.0] + [node["mile"] for node in nodes]
    for j in range(1, len(nodes) + 1):
        for i in range(j):
            leg = mile_positions[j] - mile_positions[i]
            if leg > max_range_miles or dp[i] == float("inf"):
                continue
            price = nodes[i - 1]["price"] if i else start_price
            cost = dp[i] + (leg / mpg * price if i else 0.0)
            if cost < dp[j] or (cost == dp[j] and parent[j] is None):
                dp[j], parent[j] = cost, i
    destination_cost, destination_parent = float("inf"), None
    for i in range(len(nodes) + 1):
        leg = distance_miles - mile_positions[i]
        if leg <= max_range_miles:
            price = nodes[i - 1]["price"] if i else start_price
            total_cost = dp[i] + (leg / mpg * price if i else 0.0)
            if total_cost < destination_cost or (total_cost == destination_cost and destination_parent is None):
                destination_cost, destination_parent = total_cost, i
    if destination_parent is None:
        raise RouteError("No feasible fuel-stop sequence can complete this route within the vehicle range")
    chosen, cursor = [], destination_parent
    while cursor:
        chosen.append(nodes[cursor - 1])
        cursor = parent[cursor]
    chosen.reverse()
    stops, previous_mile = [], 0.0
    for node in chosen:
        row = node["row"]
        leg = node["mile"] - previous_mile
        leg_cost = leg / mpg * node["price"]
        stops.append({"station_id": row.truckstop_id, "name": row.name, "city": row.city, "state": row.state, "coordinates": {"longitude": node["coordinates"][0], "latitude": node["coordinates"][1]}, "mile_marker_estimate": round(node["mile"], 1), "route_offset_miles": round(node["offset"], 2), "price_per_gallon": round(node["price"], 3), "leg_distance_miles": round(leg, 1), "fuel_for_next_leg_gallons": round(leg / mpg, 2), "estimated_cost_usd": round(leg_cost, 2)})
        previous_mile = node["mile"]
    return stops, round(destination_cost, 2)
