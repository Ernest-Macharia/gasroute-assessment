from rest_framework.decorators import api_view
from rest_framework.response import Response
from rest_framework import status
from .serializers import RouteRequestSerializer
from .services import geocode, get_route, plan_stops, RouteError

@api_view(["POST"])
def route_plan(request):
    serializer = RouteRequestSerializer(data=request.data)
    if not serializer.is_valid():
        return Response({"error": "invalid_request", "details": serializer.errors}, status=status.HTTP_400_BAD_REQUEST)
    try:
        start, start_label = geocode(serializer.validated_data["start"])
        finish, finish_label = geocode(serializer.validated_data["finish"])
        geometry, miles = get_route(start, finish)
        stops, cost = plan_stops(geometry["coordinates"], miles)
    except RouteError as exc:
        return Response({"error": "route_planning_failed", "detail": str(exc)}, status=status.HTTP_422_UNPROCESSABLE_ENTITY)
    return Response({"start": start_label, "finish": finish_label, "distance_miles": round(miles, 1), "fuel_efficiency_mpg": 10, "maximum_range_miles": 500, "fuel_stops": stops, "estimated_total_fuel_cost_usd": round(cost, 2), "cost_estimate_basis": "lowest_price_in_supplied_dataset; state and station location are not inferred", "route": {"type": geometry["type"], "coordinates": geometry["coordinates"]}, "map_url": "https://www.openstreetmap.org/directions?engine=fossgis_osrm_car"})
