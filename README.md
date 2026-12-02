# GasRoute API

GasRoute plans a US driving route and estimates fuel stops and trip fuel cost using the supplied truck-stop price data. It is a Django REST API that returns route geometry as GeoJSON.

## Requirements

- Python 3.10 or newer
- Network access to the configured geocoding and routing services
- The supplied `fuel-prices-for-be-assessment.csv` file (included in `planner/`)

## Install and run

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python manage.py migrate
python manage.py load_fuel_prices
python manage.py runserver
```

The API is available at `http://127.0.0.1:8000/` while the development server is running.

## Fuel-location preparation

The supplied CSV includes station name, city, state, and retail price, but does not include station coordinates. To make route estimates available, geocode the relevant US city/state locations once and cache their coordinates:

```bash
python manage.py geocode_fuel_cities --states WA OR
```

Replace `WA OR` with the state codes needed for your routes. To process all supported US states, omit `--states`. This command uses Nominatim with Open-Meteo fallback, observes a delay between lookups, skips unresolved locations, and can be rerun to process remaining locations. Coordinates represent city/state centers, not exact truck-stop locations.

## Plan a route

Send a JSON `POST` request to:

```text
/api/v1/route-plan/
```

Example request:

```json
{
  "start": "Seattle, WA",
  "finish": "Salt Lake City, UT"
}
```

Example with curl:

```bash
curl -X POST http://127.0.0.1:8000/api/v1/route-plan/ \
  -H 'Content-Type: application/json' \
  -d '{"start":"Seattle, WA","finish":"Salt Lake City, UT"}'
```

The response contains the start and finish labels, route distance, GeoJSON route geometry, candidate fuel stops, and estimated total fuel cost. Fuel stops include the source CSV station record, estimated mile marker, city/state coordinate, route offset, price, and leg fuel details.

## Fuel planning assumptions

- Vehicle efficiency is fixed at 10 miles per gallon.
- Maximum range between fueling points is 500 miles.
- Fuel prices come from the assessment CSV.
- The starting tank is priced using the lowest price in the loaded dataset because the request does not include a starting fuel price or starting fuel level.
- Stop coordinates and route mile markers are estimates based on city/state geocoding. They may differ from the actual station location.
- A route is returned only when the available candidate locations produce a feasible sequence. The API returns a planning error if no sequence fits the range constraint.

## API errors

- `400 Bad Request`: missing or invalid `start` / `finish` fields.
- `422 Unprocessable Entity`: location could not be geocoded, routing failed, fuel data is missing, or no feasible stop plan is available.

Error responses use a JSON object with an `error` code and a human-readable `detail` or field-level `details`.

## Configuration

Optional environment variables:

| Variable | Default | Purpose |
| --- | --- | --- |
| `SECRET_KEY` | Development-only value | Django secret key |
| `DEBUG` | `False` | Enable Django debug mode |
| `ROUTING_BASE_URL` | `https://router.project-osrm.org` | OSRM routing service base URL |
| `GEOCODING_BASE_URL` | `https://nominatim.openstreetmap.org` | Nominatim geocoding service base URL |

Public geocoding and routing services may impose usage limits or experience downtime. For production, use service deployments and terms suitable for your traffic, configure a secure secret key, and use PostgreSQL.

## Development checks

```bash
python manage.py test planner
python manage.py check
python manage.py makemigrations --check --dry-run
```
