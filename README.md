# GasRoute

Django REST API that plans a US driving route, finds fuel POIs near the route, matches them to the assessment's supplied truck-stop price CSV, and calculates estimated fuel spend for a 500-mile-range vehicle at 10 MPG.

## Setup

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python manage.py migrate
python manage.py load_fuel_prices
python manage.py runserver
```

## Endpoint

`POST http://127.0.0.1:8000/api/v1/route-plan/`

```json
{"start":"Seattle, WA","finish":"Portland, OR"}
```

The response contains the route as GeoJSON, selected CSV station records, their OSM coordinates, estimated mile markers, per-leg fuel usage and estimated full-trip fuel cost. Each leg is constrained to 500 miles. The cost model assumes the starting tank was purchased at the cheapest supplied CSV price and prices each later leg at the selected stop's price.

## Data and limitations

The supplied CSV has 8,151 rows and 6,738 unique station IDs, with name, city, state and retail price but no coordinates. Fuel locations are retrieved from OpenStreetMap Overpass in one corridor query and joined to CSV records by normalized station name and state. Only matched locations with a supplied price can be recommended. OSM name matching is imperfect; unmatched stations are excluded rather than assigned guessed prices. If the route has no feasible matched sequence, the API returns a clear `422`.

Route geocoding uses Nominatim; driving route geometry uses OSRM. Request flow: two geocoding requests, one routing request and one station corridor query. Public services may be rate-limited; use a compliant hosted or self-hosted service for production. OpenStreetMap data is ODbL; attribute OpenStreetMap contributors in any public map.

## Checks and Postman

```bash
python manage.py test planner
python manage.py check
python manage.py makemigrations --check --dry-run
```

In Postman, create the POST request above, send Seattle to Portland, and show the GeoJSON route, fuel stops, 500-mile cap and full cost. In the code overview, show `planner/services.py` for corridor matching and optimization, plus `load_fuel_prices.py`. Keep the Loom walkthrough under five minutes.
