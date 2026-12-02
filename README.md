# GasRoute

Django REST API for US driving routes with fuel-stop recommendations from the supplied truck-stop price CSV.

## Run locally

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python manage.py migrate
python manage.py load_fuel_prices
python manage.py geocode_fuel_cities --states WA OR
python manage.py runserver
```

City geocoding is a one-time data preparation step. It caches one approximate center per CSV city/state. The included Seattle–Salt Lake City demo has been exercised live and returns an 827.3-mile route with one candidate stop near Baker City, Oregon.

## API

`POST http://127.0.0.1:8000/api/v1/route-plan/`

```json
{"start":"Seattle, WA","finish":"Salt Lake City, UT"}
```

The JSON response includes a GeoJSON route, stop candidates, estimated mile markers and a fuel-cost estimate at 10 MPG. It enforces a 500-mile maximum between fueling points. Cost assumes the initial tank uses the lowest price in the supplied CSV because the request does not provide a starting fuel purchase price.

## Data limitations

The CSV contains 8,151 rows and 6,738 unique station IDs, with station name, city, state and retail price, but no station coordinates. Stop markers therefore use city/state center coordinates, not exact station locations. The API identifies these as approximate. It only suggests routes where available locality estimates yield a feasible sequence; some routes return 422. Prices are actual CSV values, while the city-level marker may not identify the exact business location.

Geocoding uses Nominatim with Open-Meteo fallback during the one-time import. Route geocoding uses Nominatim and driving geometry uses OSRM. Public services can be rate-limited and should be replaced with suitable hosted services for production.

## Verification and demo

```bash
python manage.py test planner
python manage.py check
python manage.py makemigrations --check --dry-run
```

For Postman, send the Seattle to Salt Lake City request and show its route, estimated stop, range and cost. Keep the Loom walkthrough under five minutes.
