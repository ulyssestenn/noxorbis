"""Nox Orbis web app.

Run it with:  flask run
"""

import math
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import numpy as np
from flask import Flask, jsonify, render_template, request

from noxorbis import appearance, catalog, darksites, geocode, lightpollution, links, moon, planning, ranking, sky, skymap, weather

app = Flask(__name__)

# Choices for the "Sky" menu besides looking the location up in the atlas:
# key -> (label, zenith brightness in mag/arcsec^2).
SKY_PRESETS = {
    "city": ("City centre", 17.5),
    "suburb": ("Suburb", 19.5),
    "rural": ("Countryside", 21.0),
    "dark": ("Remote dark site", 21.8),
}
# Assumed when the atlas can't be consulted and the user hasn't chosen.
FALLBACK_SKY = "suburb"

# Choices for the "Willing to travel" menu, in miles (0 = stay put).
TRAVEL_CHOICES = [0, 25, 50, 100, 150]

RATING_ORDER = ["Challenging", "Visible", "Easy"]


@app.template_filter("clock")
def clock(moment):
    """Format a datetime as a 12-hour clock time, e.g. "6:05 PM"."""
    if moment is None:
        return "–"
    return moment.strftime("%I:%M %p").lstrip("0")


@app.template_filter("longdate")
def longdate(day):
    """Format a date as, e.g., "Thursday, January 15, 2026"."""
    return f"{day:%A, %B} {day.day}, {day.year}"


@app.context_processor
def template_helpers():
    """Make the menu options and link builders available to every template."""
    return {
        "about_url": links.about_url,
        "object_details_link": links.details_link,
        "chart_url": links.chart_url,
        "area_map_url": links.area_map_url,
        "light_pollution_map_url": links.light_pollution_map_url,
        "appearance_description": appearance.describe,
        "catalog_coverage": catalog.coverage,
        "moon_graphic": moon.graphic,
        "equipment_choices": ranking.EQUIPMENT,
        "sky_presets": SKY_PRESETS,
        "travel_choices": TRAVEL_CHOICES,
    }


@app.route("/")
def index():
    return render_template(
        "index.html", today=date.today().isoformat(), equipment="eye", sky_choice="auto", travel=0
    )


@app.route("/sky")
def night():
    """Rank what is visible from a place on the night of a date."""
    location = request.args.get("location", "").strip()
    date_text = request.args.get("date", "").strip()
    equipment_key = request.args.get("equipment", "eye")
    sky_choice = request.args.get("sky", "auto")
    if equipment_key not in ranking.EQUIPMENT:
        equipment_key = "eye"
    if sky_choice not in SKY_PRESETS:
        sky_choice = "auto"
    travel = request.args.get("travel", 0, type=int)
    if travel not in TRAVEL_CHOICES:
        travel = 0

    def fail(message, status=400):
        return (
            render_template(
                "index.html",
                error=message,
                location=location,
                today=date_text or date.today().isoformat(),
                equipment=equipment_key,
                sky_choice=sky_choice,
                travel=travel,
            ),
            status,
        )

    try:
        night_date = date.fromisoformat(date_text) if date_text else date.today()
    except ValueError:
        return fail("That date doesn't look right. Please use the date picker.")

    # Where?  Either a link we generated ourselves (lat/lon/tz in the query
    # string), coordinates the user typed, or a place name to look up.
    alternatives = []
    try:
        if "lat" in request.args and "lon" in request.args:
            place = geocode.Place(
                name=request.args.get("name", "").strip(),
                latitude=float(request.args["lat"]),
                longitude=float(request.args["lon"]),
                timezone=request.args.get("tz"),
            )
        elif not location:
            return fail("Enter a place name or coordinates to get started.")
        elif coordinates := geocode.parse_coordinates(location):
            place = geocode.Place("", coordinates[0], coordinates[1], None)
        else:
            matches = geocode.search(location)
            if not matches:
                return fail(
                    f"Couldn't find a place called “{location}”. Try a nearby "
                    "city, or enter coordinates like 42.36, -71.06.",
                    404,
                )
            place, alternatives = matches[0], matches[1:]
    except ValueError:
        return fail("Those coordinates don't look right.")
    except geocode.GeocodingError:
        return fail(
            "The place lookup service isn't responding right now. You can "
            "still enter coordinates directly, like 42.36, -71.06.",
            502,
        )

    notices = []
    if not place.timezone:
        place.timezone = geocode.timezone_at(place.latitude, place.longitude)
    if not _is_timezone(place.timezone):
        place.timezone = "UTC"
        notices.append("Couldn't work out the timezone for this spot, so times are shown in UTC.")

    try:
        the_night = sky.observe_night(
            place.latitude, place.longitude, night_date, place.timezone
        )
    except ValueError as error:
        return fail(str(error))

    equipment = ranking.EQUIPMENT[equipment_key]
    sky_brightness = _sky_brightness(place, sky_choice, notices)
    cloud_cover = _cloud_cover(the_night, notices)
    result = ranking.rank(the_night, equipment, sky_brightness.ratio, cloud_cover)
    observing_window = planning.recommend(the_night, equipment, sky_brightness.ratio, cloud_cover)

    darker = None
    if travel:
        darker = _darker_sky(place, the_night, equipment, sky_brightness, result, travel, notices)

    def link_for(target_date, target_place=place):
        """Query parameters for these settings on another night or place."""
        return {
            "lat": target_place.latitude,
            "lon": target_place.longitude,
            "tz": target_place.timezone or "",
            "name": target_place.name,
            "date": target_date.isoformat(),
            "equipment": equipment_key,
            "sky": sky_choice,
            "travel": travel,
        }

    map_times = the_night.times
    evening = datetime.combine(night_date, datetime.min.time(), tzinfo=ZoneInfo(place.timezone)) + timedelta(hours=20)
    dark_indices = np.flatnonzero(the_night.after_dusk)
    initial_index = min(dark_indices, key=lambda i: abs((map_times[i] - evening).total_seconds())) if len(dark_indices) else 0
    map_sites = {"home": skymap.site_view(the_night, sky_brightness, cloud_cover, place.name or "Your location")}
    map_sites["home"]["window"] = observing_window
    if darker and darker.get("map"):
        map_sites["dark"] = darker["map"]
    for site in map_sites.values():
        site["pollution_url"] = links.light_pollution_map_url(site["latitude"], site["longitude"])

    return render_template(
        "results.html",
        place=place,
        night=the_night,
        result=result,
        equipment_used=equipment,
        sky_brightness=sky_brightness,
        clouds=_cloud_summary(the_night, cloud_cover),
        notices=notices,
        alternatives=[(other.name, link_for(night_date, other)) for other in alternatives],
        previous_night=link_for(night_date - timedelta(days=1)),
        next_night=link_for(night_date + timedelta(days=1)),
        location=location or place.name or f"{place.latitude}, {place.longitude}",
        today=night_date.isoformat(),
        equipment=equipment_key,
        sky_choice=sky_choice,
        travel=travel,
        darker=darker,
        observing_window=observing_window,
        sky_map={"sites": map_sites, "times": [t.isoformat() for t in map_times],
                 "initial_index": int(initial_index), "equipment": equipment_key},
        darker_search={**link_for(night_date), "travel": travel or 50},
    )


@app.route("/api/sky-map")
def sky_map_frame():
    """An instantaneous chart; all services were consulted by the results page.

    Coordinates and sky brightness are explicit so no per-user server state
    or sticky session is needed. The calculation never contacts a service.
    """
    try:
        latitude = float(request.args["lat"])
        longitude = float(request.args["lon"])
        ratio = float(request.args["sky_ratio"])
        cloud_text = request.args.get("cloud")
        cloud = float(cloud_text) if cloud_text is not None else None
        if not all(math.isfinite(n) for n in (latitude, longitude, ratio)):
            raise ValueError("Coordinates and sky brightness must be finite.")
        if not 0 <= ratio <= 1_000_000:
            raise ValueError("Sky brightness is out of range.")
        if cloud is not None and (not math.isfinite(cloud) or not 0 <= cloud <= 1):
            raise ValueError("Cloud cover is out of range.")
        moment = datetime.fromisoformat(request.args["at"])
        if moment.tzinfo is None or moment.utcoffset() is None:
            raise ValueError("The time must include a timezone.")
        equipment = ranking.EQUIPMENT[request.args.get("equipment", "eye")]
        payload = skymap.frame(latitude, longitude, moment.astimezone(timezone.utc), equipment, ratio, cloud)
    except (KeyError, ValueError, OverflowError) as error:
        return jsonify(error=str(error) or "Invalid map settings."), 400
    response = jsonify(payload)
    response.headers["Cache-Control"] = "private, max-age=60"
    return response


def _sky_brightness(place, sky_choice, notices):
    """How bright the sky is at the place: the user's choice, or the atlas."""
    if sky_choice in SKY_PRESETS:
        label, magnitude = SKY_PRESETS[sky_choice]
        return lightpollution.SkyBrightness(
            ratio=lightpollution.magnitude_to_ratio(magnitude), source=f"{label} (your choice)"
        )

    problem = None
    try:
        found = lightpollution.lookup(place.latitude, place.longitude)
        if found is not None:
            return found
        problem = "The light pollution atlas doesn't cover this latitude"
    except lightpollution.LightPollutionError:
        problem = "The light pollution atlas couldn't be reached"

    label, magnitude = SKY_PRESETS[FALLBACK_SKY]
    notices.append(
        f"{problem}, so the ranking assumes the sky of a {label.lower()}. "
        "Use the light-pollution override in Advanced settings for a better estimate."
    )
    return lightpollution.SkyBrightness(
        ratio=lightpollution.magnitude_to_ratio(magnitude), source=f"{label} (assumed)"
    )


def _darker_sky(place, home_night, equipment, home_sky, home_result, miles, notices):
    """What a trip to the darkest sky within `miles` would add.

    Returns None if the search can't be done, otherwise a dict for the page:
    the site (or None if nowhere nearby is darker), the objects that become
    visible there, and how many already-visible ones get easier.
    """
    try:
        site = darksites.find(
            place.latitude, place.longitude, miles * darksites.KM_PER_MILE, home_sky.ratio
        )
    except darksites.DarkSiteError:
        notices.append("The search for darker skies nearby couldn't be completed. Try again shortly.")
        return None
    if site is None:
        return {"site": None, "miles": miles}

    site_timezone = geocode.timezone_at(site.latitude, site.longitude)
    if not _is_timezone(site_timezone):
        site_timezone = home_night.timezone
    night_there = sky.observe_night(site.latitude, site.longitude, home_night.date, site_timezone)
    clouds_there = _cloud_cover(night_there, [])
    result_there = ranking.rank(
        night_there, equipment, site.brightness.ratio, clouds_there
    )
    map_there = skymap.site_view(night_there, site.brightness, clouds_there, f"Darker sky · {site.distance_miles:.0f} miles {site.direction}")
    map_there["window"] = planning.recommend(night_there, equipment, site.brightness.ratio, clouds_there)

    at_home = {s.id: s for s in home_result.sightings}
    easier_ratings = {
        s.id: s.rating
        for s in result_there.sightings
        if s.id in at_home
        and RATING_ORDER.index(s.rating) > RATING_ORDER.index(at_home[s.id].rating)
    }
    return {
        "site": site,
        "miles": miles,
        "new": [s for s in result_there.sightings if s.id not in at_home],
        "easier": len(easier_ratings),
        "easier_ratings": easier_ratings,
        "has_forecast": any(s.cloud_cover is not None for s in result_there.sightings),
        "map": map_there,
    }


def _cloud_cover(the_night, notices):
    """Forecast cloud cover (0 to 1) for each sample of the night, or None."""
    today = datetime.now(ZoneInfo(the_night.timezone)).date()
    if not weather.is_forecastable(the_night.date, today):
        return None
    try:
        forecast = weather.forecast(
            the_night.latitude, the_night.longitude, the_night.times[0], the_night.times[-1]
        )
    except weather.WeatherError:
        notices.append("The weather forecast couldn't be loaded, so the ranking ignores clouds.")
        return None
    return forecast.cloud_cover_at(the_night.times)


def _cloud_summary(the_night, cloud_cover):
    """Describe the night's clouds for the page, or None without a forecast."""
    if cloud_cover is None or not the_night.after_dusk.any():
        return None
    average = float(np.mean(cloud_cover[the_night.after_dusk]))
    for limit, label in (
        (0.15, "Clear"), (0.4, "Mostly clear"), (0.7, "Partly cloudy"), (0.9, "Mostly cloudy"),
    ):
        if average < limit:
            break
    else:
        label = "Overcast"

    # One entry per whole hour of the night, for the cloud timeline.
    hours = [
        (moment, float(cover))
        for moment, cover, dark in zip(the_night.times, cloud_cover, the_night.after_dusk)
        if dark and moment.minute == 0
    ]
    return {"average": average, "label": label, "hours": hours}


def _is_timezone(name):
    if not name:
        return False
    try:
        ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError):
        return False
    return True
