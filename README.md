# GasRoute API

Django REST API for US road trip planning with estimated fuel stops. It uses OpenStreetMap Nominatim for geocoding (two calls) and OSRM public routing (one call), then returns a GeoJSON route and a fuel-cost estimate.

## Run locally

```bash
cd gasroute
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python manage.py migrate
python manage.py load_fuel_prices
python manage.py runserver
```

## Request

`POST http://127.0.0.1:8000/api/v1/route-plan/`

```json
{"start":"Seattle, WA","finish":"Portland, OR"}
```

Returns `route.coordinates` as GeoJSON `[longitude, latitude]` pairs, stop mile markers, and estimated total cost. Route requests make exactly three external requests: two geocodes and one route. Public OSM services have usage policies and availability limits; production use should provide a compliant hosted geocoder/router or self-host them.

## Fuel price data and station coordinates

`planner/fuel-prices-for-be-assessment.csv` contains 8,151 rows (6,738 unique truck stop IDs) with station name, city, state, and price. It does not contain latitude/longitude. `python manage.py load_fuel_prices` imports those records. The optimizer only recommends actual listed stations when coordinates exist and are within 15 miles of the routed path; without coordinates, it returns a clear `422` error instead of fabricating station locations.

The `FuelPrice` model has nullable coordinate fields to support a coordinate-enriched data source. Add licensed station coordinates to those rows before demonstrating fuel stops. Route length and geometry come from OSRM. Fuel spend assumes fuel is purchased for the next leg at the chosen station price and the vehicle gets 10 MPG. The returned map geometry is GeoJSON suitable for rendering.

## Postman demo

Import the request above into Postman. In a short walkthrough: show the endpoint and input, send Seattle to Portland, point out the GeoJSON line and fuel cost, then show `planner/services.py` and the fuel-price import command. The repository contains the demo project; create and attach your Loom and GitHub repository when ready.
