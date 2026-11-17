# Nox Orbis

A web app that takes a location and a date and lists the celestial objects
worth looking at that night.

## Running it

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
flask run
```

Then open http://127.0.0.1:5000.

## Tests

```bash
pip install -r requirements-dev.txt
pytest
```

## Layout

- `app.py`: the Flask routes
- `noxorbis/sky.py`: the visibility calculation (Skyfield + JPL DE421)
- `noxorbis/geocode.py`: place-name and timezone lookup (Open-Meteo)
- `noxorbis/catalog.py`, `noxorbis/data/deepsky.json`: the deep-sky catalog
- `scripts/build_catalog.py`: regenerates the catalog from OpenNGC
- `templates/`, `static/`: the pages and their stylesheet
- `tests/`: pytest suite

## Data credits

- Deep-sky data from [OpenNGC](https://github.com/mattiaverga/OpenNGC) by
  Mattia Verga, licensed CC BY-SA 4.0.
- Planetary positions from the JPL DE421 ephemeris via
  [Skyfield](https://rhodesmill.org/skyfield/).
- Place lookup by [Open-Meteo](https://open-meteo.com/).
