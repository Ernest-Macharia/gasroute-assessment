from rest_framework.decorators import api_view
from rest_framework.response import Response
from rest_framework import status
from .serializers import RouteRequestSerializer
from .services import geocode, get_route, match_route_stations, plan_stops, RouteError

@api_view(["POST"])
def route_plan(request):
    serializer = RouteRequestSerializer(data=request.data)
    if not serializer.is_valid():
        return Response({"error": "invalid_request", "details": serializer.errors}, status=status.HTTP_400_BAD_REQUEST)
    try:
        start, start_label = geocode(serializer.validated_data["start"])
        finish, finish_label = geocode(serializer.validated_data["finish"])
        geometry, miles = get_route(start, finish)
        stations = match_route_stations(geometry["coordinates"]) if miles > 500 else []
        stops, cost = plan_stops(geometry["coordinates"], miles, stations)
    except RouteError as exc:
        return Response({"error": "route_planning_failed", "detail": str(exc)}, status=status.HTTP_422_UNPROCESSABLE_ENTITY)
    return Response({"start": start_label, "finish": finish_label, "distance_miles": round(miles, 1), "fuel_efficiency_mpg": 10, "maximum_range_miles": 500, "fuel_stops": stops, "estimated_total_fuel_cost_usd": round(cost, 2), "fuel_cost_assumption": "Initial tank uses the lowest price in the supplied dataset; later legs use the selected station price. Includes fuel consumed over the full route.", "station_match_source": "OpenStreetMap fuel POI matched to supplied CSV by normalized station name and state" if miles > 500 else "No stop needed within the 500-mile starting range", "route": {"type": geometry["type"], "coordinates": geometry["coordinates"]}, "map_url": "https://www.openstreetmap.org/directions?engine=fossgis_osrm_car"})
