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
- `noxorbis/sky.py`: where everything is in the sky (Skyfield + JPL DE421)
- `noxorbis/ranking.py`: the visibility model that scores and ranks targets
- `noxorbis/lightpollution.py`: sky brightness at a location (Light Pollution Atlas)
- `noxorbis/darksites.py`: search for a darker sky within driving distance
- `noxorbis/links.py`: each object's Wikipedia page and sky chart link
- `noxorbis/weather.py`: cloud forecast (Open-Meteo)
- `noxorbis/geocode.py`: place-name and timezone lookup (Open-Meteo)
- `noxorbis/net.py`: shared HTTP helper
- `noxorbis/catalog.py`, `noxorbis/data/deepsky.json`: the deep-sky catalog
- `scripts/build_catalog.py`: regenerates the catalog from OpenNGC
- `templates/`, `static/`: the pages, their stylesheet, and the script behind
  "Use my location"
- `tests/`: pytest suite

Light pollution tiles are downloaded on first use and kept in `.cache/`
(set `NOXORBIS_CACHE` to move it).

## Data credits

- Deep-sky data from [OpenNGC](https://github.com/mattiaverga/OpenNGC) by
  Mattia Verga, licensed CC BY-SA 4.0.
- Planetary positions from the JPL DE421 ephemeris via
  [Skyfield](https://rhodesmill.org/skyfield/).
- Sky brightness from David Lorenz's
  [Light Pollution Atlas](https://djlorenz.github.io/astronomy/lp/). The atlas
  gives modelled brightness at the zenith, which is not the Bortle scale.
- Weather forecast, elevation and place lookup by
  [Open-Meteo](https://open-meteo.com/).
- Object descriptions link to [Wikipedia](https://en.wikipedia.org/); sky
  charts open in [Stellarium Web](https://stellarium-web.org/).
