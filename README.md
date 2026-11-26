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

## Planning an observing session

The nightly summary illustrates the Moon's illuminated fraction at local
midnight, alongside its phase name and percentage. The SVG uses an elliptical
terminator and reverses the conventional orientation in southern locations;
it is labeled as an illustration, since the apparent tilt changes through
the night. The picture stays fixed while the map slider moves the Moon's
position. Brief guidance explains that a fuller Moon hides fainter objects
while above the horizon; the existing visibility model already includes
its illumination, altitude and angular separation from each target.

The results page recommends one continuous hour, or the longest shorter
opportunity if no full hour is available. It compares the combined scores of
up to five of the strongest reachable targets at each time sample. These
scores use the same altitude, twilight, moonlight, light-pollution and
equipment model as the observing list, scaled by the forecast clear fraction.
Times with 90% or greater forecast cloud cover are excluded. The Moon is used
as a fallback target when nothing else is within reach, so its brightness
does not reward a moonlit session over a moonless one.

The card identifies useful targets, cloud expectations and whether the Moon
is above the horizon. Without a usable forecast, it explicitly assumes clear
skies. If every interval is overcast or no targets are observable, it offers
no session. **Show on map** jumps to a representative best moment inside the
window. Switching sites updates the recommendation for that site and its
forecast. Durations use real elapsed time, with timezone abbreviations shown
at both ends of a session that crosses a clock change.

**What to expect** provides curated visual descriptions for naked eyes,
10×50 binoculars and the assumed 150 mm telescope. Descriptions are available
in the observing list without JavaScript and in the map's object details.
They describe typical impressions and flag targets near the visibility
limit; resolved detail depends on magnification, steady air and experience.
Background guidance includes NASA's
[binocular observing guide](https://science.nasa.gov/solar-system/skywatching/night-sky-network/binoculars-a-great-first-telescope/)
and [skywatching FAQ](https://science.nasa.gov/skywatching/faq/).

## Catalog selection and object links

The bundled starter list contains 238 deep-sky objects: 110 Messier entries
and 128 additional objects. `scripts/build_catalog.py` reads the OpenNGC
database bundled with `pyongc`. The automatic selection includes supported
Messier entries with known magnitudes and other eligible clusters, galaxies
and nebulae of magnitude <= 7.0. Visual magnitude is preferred; blue magnitude
is used when visual is absent.
Duplicates, nonexistent objects, individual stars and non-Messier double
stars/dark nebulae are excluded by the selection rules.

`noxorbis/data/amateur_targets.json` adds documented visual targets for
binoculars or modest backyard telescopes, regardless of the automatic cutoff:
the Cat's Eye, Blue Snowball, Blinking Planetary and Saturn nebulae; the
Needle and Sculptor galaxies, NGC 2403 and NGC 7331; and the Jewel Box and
Southern Pleiades clusters. Each entry has a visual observing note
and source. The NASA [Caldwell observing guides](https://science.nasa.gov/mission/hubble/science/explore-the-night-sky/hubble-caldwell-catalog/)
document the first nine; Fred Espenak's [AstroPixels catalog](https://astropixels.com/openclusters/IC2602-EDF21-C01.html)
provides the Southern Pleiades' brightness. The same file identifies NGC 5866
as M102 following [NASA's Messier guide](https://science.nasa.gov/mission/hubble/science/explore-the-night-sky/hubble-messier-catalog/messier-102/),
with an explicit note about the disputed historical identification.

The 11 curated entries preserve their raw OpenNGC magnitudes, including null
values for the Jewel Box and Southern Pleiades. Sourced approximate observing
magnitudes are stored separately and used consistently by the ranking,
session planner and map. The table and selected map object label these with
≈ and link to the source. These adopted apparent brightness values can also
differ from OpenNGC photometry; they are not claimed as verified measurements.
A catalog object with neither a magnitude nor an estimate is retained when
curated, but is not assigned a fabricated score or visibility prediction.
Adding a target never bypasses altitude, moonlight, light pollution,
equipment or weather checks. Many fainter targets remain outside this
starter selection. The Moon and seven planets are
calculated separately from JPL DE421; the 5,044 chart stars form a separate
naked-eye navigation background. The results page explains this coverage.

Wikipedia links are verified offline using its read-only API, including
redirects and disambiguation checks. A named star's article must contain its
HIP number, preventing ambiguous names from being linked to the wrong star.
`noxorbis/data/object_links.json` records the audit date and verified titles;
`python scripts/check_object_links.py` regenerates it. The shipped audit
verified 239 target links and 359 named-star links. Seven deep-sky objects and
134 named stars without a confirmed article use a clearly labeled SIMBAD
record instead. Unnamed chart stars also link to their HIP records in SIMBAD.
Catalog links use the official CfA Harvard mirror.
The darker-area link opens a coordinate pin in Google Maps, where users can
explore the area and request directions. It appears directly below the darker
location's name in the map sidebar as well as in its observing list. Search
distances are straight-line distances, not road mileage. **View light-pollution
zones** opens Light Pollution Map centered on the selected location; the sky
brightness summary also links to the map around the starting location.

The observing lists share two tabs: **Tonight's best** is selected by default,
and **Darker sky** contains only newly visible objects, with a summary of how
many existing targets become easier. Those existing objects receive an
**Easier at darker site** badge in Tonight's best, showing the rating change
(for example, Challenging → Easy). A higher score within the same rating does
not receive a badge. The tabs support arrow keys and Home/End.
Both lists remain readable without JavaScript. When no darker location is
available, the second tab explains how to search or why no result was found.

No Wikipedia or SIMBAD request is made while rendering the app; users open
external pages only by choosing a link. Article text is not bundled.

## Layout

- `app.py`: the Flask routes
- `noxorbis/sky.py`: where everything is in the sky (Skyfield + JPL DE421)
- `noxorbis/ranking.py`: the visibility model that scores and ranks targets
- `noxorbis/planning.py`: the recommended continuous observing window
- `noxorbis/appearance.py`: equipment-specific visual expectations
- `noxorbis/skymap.py`, `static/sky-map.js`: filtered chart frames and the local SVG renderer
- `noxorbis/lightpollution.py`: sky brightness at a location (Light Pollution Atlas)
- `noxorbis/darksites.py`: search for a darker sky within the chosen radius
- `noxorbis/links.py`: each object's Wikipedia page and sky chart link
- `noxorbis/weather.py`: cloud forecast (Open-Meteo)
- `noxorbis/geocode.py`: place-name and timezone lookup (Open-Meteo)
- `noxorbis/net.py`: shared HTTP helper
- `noxorbis/catalog.py`, `noxorbis/data/deepsky.json`: the deep-sky catalog
- `noxorbis/data/amateur_targets.json`: documented visual targets and sourced brightness estimates
- `scripts/build_catalog.py`: regenerates the catalog from OpenNGC
- `scripts/build_stars.py`: regenerates the bundled star and constellation data
- `scripts/check_object_links.py`: verifies article links and star identities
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
