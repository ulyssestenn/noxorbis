"""Geometry for a small phase illustration, using the night's lunar data.

The bright region is bounded by a circular limb and an elliptical
terminator. Its area follows the illuminated fraction continuously. This
is a schematic: lunar surface detail and the Moon's changing tilt are not
predicted by the drawing.
"""


def graphic(night):
    """An SVG path for the lit region and a conventional hemisphere rotation."""
    fraction = min(1.0, max(0.0, night.moon_illumination))
    angle = night.moon_phase_angle
    waning = angle >= 180 if angle is not None else night.moon_phase in {
        "Waning Gibbous", "Last Quarter", "Waning Crescent",
    }
    # North: waxing light is on the right. Reverse that in the south.
    rotation = 180 if waning != (night.latitude < 0) else 0
    if fraction == 0:
        return {"path": "", "rotation": rotation}
    radius = abs(1 - 2 * fraction) * 40
    sweep = 0 if fraction < 0.5 else 1
    terminator = "L 50 10" if radius < 0.0001 else f"A {radius:.4f} 40 0 0 {sweep} 50 10"
    return {"path": f"M 50 10 A 40 40 0 0 1 50 90 {terminator} Z", "rotation": rotation}
