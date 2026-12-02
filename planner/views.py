from rest_framework.decorators import api_view
from rest_framework.response import Response
from rest_framework import status
from .serializers import RouteRequestSerializer
from .services import geocode, get_route, match_route_stations, plan_stops, RouteError
from .models import FuelPrice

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
        start_price = float(FuelPrice.objects.order_by("price_per_gallon").values_list("price_per_gallon", flat=True).first() or 0)
        stops, cost = plan_stops(geometry["coordinates"], miles, stations, start_price_per_gallon=start_price)
    except RouteError as exc:
        return Response({"error": "route_planning_failed", "detail": str(exc)}, status=status.HTTP_422_UNPROCESSABLE_ENTITY)
    return Response({"start": start_label, "finish": finish_label, "distance_miles": round(miles, 1), "fuel_efficiency_mpg": 10, "maximum_range_miles": 500, "fuel_stops": stops, "estimated_total_fuel_cost_usd": round(cost, 2), "fuel_cost_assumption": "Initial tank uses the lowest supplied dataset price; subsequent legs use the selected stop price.", "station_match_source": "Assessment CSV station price matched to approximate city/state geocode" if miles > 500 else "No stop needed within the 500-mile starting range", "coordinate_accuracy": "City/state center estimate; not exact truck-stop coordinates", "route": {"type": geometry["type"], "coordinates": geometry["coordinates"]}, "map_url": "https://www.openstreetmap.org/directions?engine=fossgis_osrm_car"})
