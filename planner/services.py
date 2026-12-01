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
    stride = max(1, len(route_coordinates) // 5)
    selected = route_coordinates[::stride]
    if selected[-1] != route_coordinates[-1]:
        selected.append(route_coordinates[-1])
    radius_m = int(corridor_miles * 1609.344)
    clauses = "".join(f"nwr(around:{radius_m},{lat},{lon})[amenity=fuel];" for lon, lat in selected)
    query = f"[out:json][timeout:25];({clauses});out center tags;"
    cache_key = "gasroute:osmroute:" + hashlib.sha256(repr(route_coordinates).encode()).hexdigest()
    cached = cache.get(cache_key)
    if cached is not None:
        return cached
    try:
        response = requests.post(settings.OVERPASS_URL, data={"data": query}, timeout=(2, 6), headers={"User-Agent": "GasRouteAssessment/1.0"})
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
    cache.set(cache_key, results, 60 * 60 * 12)
    return results


def match_route_stations(route_coordinates, corridor_miles=2.0):
    """Match OSM station POIs to supplied price rows by name and locality."""
    osm_stations = fetch_route_stations(route_coordinates, corridor_miles)
    rows_by_name_state = {}
    for row in FuelPrice.objects.all():
        rows_by_name_state.setdefault((_normalize_name(row.name), row.state.casefold()), []).append(row)
    matched, seen = [], set()
    for poi in osm_stations:
        poi_name = _normalize_name(poi["name"])
        if len(poi_name) < 4:
            continue
        if poi["state"]:
            possible = rows_by_name_state.get((poi_name, poi["state"].casefold()), [])
        else:
            possible = [row for (name, _state), items in rows_by_name_state.items() if name == poi_name for row in items]
        if not possible:
            continue
        row = min(possible, key=lambda r: _distance_miles([poi["longitude"], poi["latitude"]], [r.longitude, r.latitude]) if r.latitude is not None and r.longitude is not None else 0)
        if row.truckstop_id in seen:
            continue
        seen.add(row.truckstop_id)
        matched.append({"row": row, "coordinates": [poi["longitude"], poi["latitude"]], "osm_name": poi["name"]})
    return matched


def plan_stops(coordinates, distance_miles, station_candidates=None, max_range_miles=500, mpg=10, start_price_per_gallon=None):
    """Minimize trip fuel cost using a bounded-range shortest-path dynamic program."""
    if distance_miles <= 0:
        return [], 0.0
    if not coordinates or len(coordinates) < 2:
        raise RouteError("Route geometry is unavailable")
    if mpg <= 0 or max_range_miles <= 0:
        raise RouteError("Fuel efficiency and range must be positive")
    segment_lengths = [_distance_miles(a, b) for a, b in zip(coordinates, coordinates[1:])]
    polyline_length = sum(segment_lengths)
    if polyline_length <= 0:
        raise RouteError("Route geometry is invalid")
    candidates = station_candidates or []
    nodes = [{"mile": 0.0, "source": True, "price": float(start_price_per_gallon or 0), "coordinates": coordinates[0]}]
    traversed = 0.0
    for item in candidates:
        lon, lat = item["coordinates"]
        best_offset, best_progress = float("inf"), None
        traversed = 0.0
        for idx, (a, b) in enumerate(zip(coordinates, coordinates[1:])):
            segment = segment_lengths[idx]
            scale = math.cos(math.radians((a[1] + b[1] + lat) / 3))
            ax, ay, bx, by, px, py = a[0]*scale, a[1], b[0]*scale, b[1], lon*scale, lat
            dx, dy = bx-ax, by-ay
            denominator = dx*dx + dy*dy
            fraction = 0 if denominator == 0 else max(0.0, min(1.0, ((px-ax)*dx+(py-ay)*dy)/denominator))
            projected = [a[0]+fraction*(b[0]-a[0]), a[1]+fraction*(b[1]-a[1])]
            offset = _distance_miles([lon,lat], projected)
            if offset < best_offset:
                best_offset, best_progress = offset, traversed + fraction*segment
            traversed += segment
        mile = best_progress / polyline_length * distance_miles
        if best_offset <= 10 and 0 < mile < distance_miles:
            row = item["row"]
            nodes.append({"mile":mile,"price":float(row.price_per_gallon),"row":row,"coordinates":[lon,lat],"offset":best_offset})
    nodes.sort(key=lambda n:n["mile"])
    # De-duplicate stations projected to the same route mile; retain the cheapest.
    deduped=[]
    for node in nodes:
        if deduped and node["mile"]-deduped[-1]["mile"] < 0.1:
            if node["price"] < deduped[-1]["price"]: deduped[-1]=node
        else: deduped.append(node)
    nodes=deduped
    if distance_miles > max_range_miles and len(nodes)==1:
        raise RouteError("No matched fuel stations were found along this route")
    start_price = float(start_price_per_gallon) if start_price_per_gallon is not None else (nodes[1]["price"] if len(nodes)>1 else 0.0)
    nodes[0]["price"] = start_price
    # dp[i] is minimum spend reaching node i after using fuel bought at earlier
    # nodes. Every edge cost corresponds exactly to the origin's leg price.
    costs=[float("inf")]*len(nodes); parent=[None]*len(nodes); costs[0]=0.0
    for j in range(1,len(nodes)):
        for i in range(j):
            leg=nodes[j]["mile"]-nodes[i]["mile"]
            if leg <= max_range_miles and costs[i] != float("inf"):
                candidate=costs[i]+leg/mpg*nodes[i]["price"]
                if candidate < costs[j]: costs[j],parent[j]=candidate,i
    destination_cost=float("inf"); destination_parent=None
    for i,node in enumerate(nodes):
        leg=distance_miles-node["mile"]
        if leg <= max_range_miles:
            candidate=costs[i]+leg/mpg*node["price"]
            if candidate < destination_cost: destination_cost,destination_parent=candidate,i
    if destination_parent is None:
        raise RouteError("No feasible fuel-stop sequence can complete the route within the 500-mile range")
    path=[]; cursor=destination_parent
    while cursor:
        path.append(nodes[cursor]); cursor=parent[cursor]
    path.reverse()
    stops=[]; previous=nodes[0]
    for node in path:
        leg=node["mile"]-previous["mile"]
        price=previous["price"]
        spend=leg/mpg*price
        row=node["row"]
        next_leg = (path[path.index(node)+1]["mile"]-node["mile"]) if path.index(node)+1 < len(path) else distance_miles-node["mile"]
        stops.append({"station_id":row.truckstop_id,"name":row.name,"city":row.city,"state":row.state,"coordinates":{"longitude":node["coordinates"][0],"latitude":node["coordinates"][1]},"mile_marker_estimate":round(node["mile"],1),"route_offset_miles":round(node["offset"],2),"price_per_gallon":round(node["price"],3),"incoming_leg_distance_miles":round(leg,1),"incoming_leg_cost_usd":round(spend,2),"fuel_for_next_leg_gallons":round(next_leg/mpg,2)})
        previous=node
    final_leg=distance_miles-previous["mile"]
    total=sum(x["incoming_leg_cost_usd"] for x in stops)+final_leg/mpg*previous["price"]
    return stops,round(total,2)
