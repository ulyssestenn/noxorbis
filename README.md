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

The optional JavaScript checks exercise the chart controls in a DOM, using
the real Flask page and map responses. They require Node 22.22.2+, 24.15.0+,
or 26+ and the Python dependencies above:

```bash
npm ci
npm test
```

Set `PYTHON` if the Python executable is not named `python3`.

## Visible-sky map

The results page includes a circular chart with a five-minute time slider,
object selection, zoom, rotation, and links from the observing list. The chart
looks upward: overhead is at the center, the horizon at the edge, north at
the top and east on the left before rotation. Drag to pan when zoomed in.

The main search uses location-based light pollution automatically. A manual
light-pollution override remains under **Advanced settings** for unusual local
lighting or an unavailable atlas. An active override is shown explicitly and
the advanced section opens so it is easy to return to automatic lookup.

**Deep-sky objects** are shown by default as small outline diamonds. They
can be hidden independently of the Moon, planets and background stars.
**Deep-sky labels** are off by default; a selected object is always named.
Selecting a deep-sky object or using its **Show on map** link enables the
layer if needed. Layer choices survive time and location changes within the
page, and changing them does not request another sky calculation.

Background stars are naked-eye landmarks, from a bundled catalog of 5,044
stars to magnitude 6. Highlighted targets use the selected equipment. Both
are filtered for light pollution, twilight, atmospheric extinction and
moonlight at the selected instant. The list and chart share the same
detectability calculation. Actual visibility remains an estimate; buildings,
trees and detailed local horizon obstructions are not known.

Within the seven-day forecast window, the chart uses hourly cloud forecasts
interpolated to its selected time. Partial cloud means objects may be seen
through gaps: the forecast does not locate individual clouds. At 90% or more
cloud cover, the chart shows “No observing expected” and suppresses objects.
Without a usable forecast, the clear-sky assumption is stated explicitly.

Choose a travel distance, or use the chart's nearby-dark-sky search link, to
enable the location comparison. Switching sites preserves the instant, zoom
and orientation, uses that site's sky brightness and forecast, and can
highlight stars and targets newly within reach. Each site's timezone is
looked up separately. Darker sky does not imply clearer weather.

`/api/sky-map` computes only the requested frame, with no external service
calls. The page supplies sky brightness and forecast samples; the browser
debounces requests, cancels superseded requests, and caches recent frames.
No per-user server session or browser astronomy dependency is needed.

## Layout

- `app.py`: the Flask routes
- `noxorbis/sky.py`: where everything is in the sky (Skyfield + JPL DE421)
- `noxorbis/ranking.py`: the visibility model that scores and ranks targets
- `noxorbis/skymap.py`, `static/sky-map.js`: filtered chart frames and the local SVG renderer
- `noxorbis/lightpollution.py`: sky brightness at a location (Light Pollution Atlas)
- `noxorbis/darksites.py`: search for a darker sky within driving distance
- `noxorbis/links.py`: each object's Wikipedia page and sky chart link
- `noxorbis/weather.py`: cloud forecast (Open-Meteo)
- `noxorbis/geocode.py`: place-name and timezone lookup (Open-Meteo)
- `noxorbis/net.py`: shared HTTP helper
- `noxorbis/catalog.py`, `noxorbis/data/deepsky.json`: the deep-sky catalog
- `scripts/build_catalog.py`: regenerates the catalog from OpenNGC
- `scripts/build_stars.py`: regenerates the bundled star and constellation data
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
- Star and constellation data adapted from Olaf Frohn's
  [D3-Celestial](https://github.com/ofrohn/d3-celestial), BSD 3-Clause.
  See `noxorbis/data/STARS_README.md` for the pinned source revision,
  astronomical catalog credits, adaptation details and retained license.
