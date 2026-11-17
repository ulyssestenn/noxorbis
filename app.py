"""Nox Orbis web app.

Run it with:  flask run
"""

from datetime import date, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from flask import Flask, render_template, request

from noxorbis import geocode, sky

app = Flask(__name__)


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


@app.route("/")
def index():
    return render_template("index.html", today=date.today().isoformat())


@app.route("/sky")
def night():
    """Show what is visible from a place on the night of a date."""
    location = request.args.get("location", "").strip()
    date_text = request.args.get("date", "").strip()

    def fail(message, status=400):
        return (
            render_template(
                "index.html",
                error=message,
                location=location,
                today=date_text or date.today().isoformat(),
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

    if not place.timezone:
        place.timezone = geocode.timezone_at(place.latitude, place.longitude)
    timezone_known = _is_timezone(place.timezone)
    if not timezone_known:
        place.timezone = "UTC"

    try:
        report = sky.night_report(place.latitude, place.longitude, night_date, place.timezone)
    except ValueError as error:
        return fail(str(error))

    def link_for(target_date):
        """Query parameters for the same place on another night."""
        return {
            "lat": place.latitude,
            "lon": place.longitude,
            "tz": place.timezone,
            "name": place.name,
            "date": target_date.isoformat(),
        }

    return render_template(
        "results.html",
        place=place,
        report=report,
        alternatives=alternatives,
        timezone_known=timezone_known,
        previous_night=link_for(night_date - timedelta(days=1)),
        next_night=link_for(night_date + timedelta(days=1)),
        location=location or place.name,
        today=night_date.isoformat(),
    )


def _is_timezone(name):
    if not name:
        return False
    try:
        ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError):
        return False
    return True
