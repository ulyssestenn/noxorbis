# Star chart data

`stars.json` is a compact adaptation of `stars.6.json`, `starnames.json`, and
`constellations.lines.json` from Olaf Frohn's D3-Celestial:
https://github.com/ofrohn/d3-celestial/tree/7e720a3de062059d4c5400a379146a601d9010e0

Upstream revision: `7e720a3de062059d4c5400a379146a601d9010e0`.
The upstream BSD 3-Clause notice is preserved in `D3_CELESTIAL_LICENSE.txt`.

Upstream credits:
- Star positions and magnitudes: XHIP, Anderson & Francis (2012), VizieR V/137D.
- Star names/designations: Kostjuk (2002), VizieR IV/27A; Smith (1996),
  VizieR IV/22; Samus et al. (2007–2013), VizieR B/gcvs; Gliese et al. (1991),
  VizieR V/70A. See D3-Celestial's source list for its name compilation.
- Constellation lines: the IAU constellation pages, with modifications by Olaf Frohn.

Rows are [Hipparcos ID, J2000 RA in hours, declination in degrees, visual
magnitude, English name, B–V color index]. There are 5,044 stars, to magnitude
6; this is a navigation background, not a complete telescopic star catalog.
Line rows are [first star row index, second star row index, constellation ID].
Five upstream segments with an endpoint outside the catalog are omitted.
The chart draws a guide segment only when both endpoints pass visibility filtering.

Rebuild with `python scripts/build_stars.py`. Runtime star positions are
calculated by Skyfield, including precession, instead of interpreting J2000
coordinates as coordinates of the observation date. The renderer is local SVG;
no D3 JavaScript library or externally hosted iframe is needed.
