from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import patch

from django.test import SimpleTestCase

from .services import plan_stops, RouteError


class FuelPlanTests(SimpleTestCase):
    def test_dynamic_program_respects_range_and_minimizes_purchase_cost(self):
        stations = [
            {"row": SimpleNamespace(truckstop_id="a", name="A", city="X", state="TX", price_per_gallon=Decimal("4.00")), "coordinates": [-100.0, 0.0]},
            {"row": SimpleNamespace(truckstop_id="b", name="B", city="Y", state="TX", price_per_gallon=Decimal("2.00")), "coordinates": [-95.0, 0.0]},
            {"row": SimpleNamespace(truckstop_id="c", name="C", city="Z", state="TX", price_per_gallon=Decimal("4.00")), "coordinates": [-90.0, 0.0]},
        ]
        # Linear longitude fixtures are intentionally near enough to the route.
        route = [[-105.0, 0.0], [-95.0, 0.0], [-85.0, 0.0]]
        with patch("planner.services._distance_miles", side_effect=lambda a, b: abs(a[0] - b[0]) * 50):
            stops, total = plan_stops(route, 1000, stations)
        self.assertTrue(stops)
        self.assertTrue(all(stop["leg_distance_miles"] <= 500 for stop in stops))
        self.assertEqual(stops[0]["station_id"], "b")
        self.assertGreaterEqual(total, 0)

    def test_no_feasible_stops_is_actionable(self):
        with self.assertRaises(RouteError):
            plan_stops([[-120, 0], [-110, 0]], 700, [])
