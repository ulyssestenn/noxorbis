"""Choose a useful continuous observing session from the existing night model."""

import numpy as np

from . import ranking

SESSION_MINUTES = 60
TOP_TARGETS = 5
OVERCAST = 0.90


def recommend(night, equipment, sky_ratio, cloud_cover=None):
    """Best available hour, or a shorter uninterrupted opportunity.

    Compare the sum of the five strongest target scores at each sample.
    The Moon is a fallback only: rewarding its brightness would otherwise
    favor a full Moon over a moonless sky. Detection, twilight, extinction
    and moonlight use the same margins as the object ranking.

    Samples are real instants. Session length is measured in elapsed UTC
    time so a repeated/skipped local hour cannot distort the recommendation.
    """
    payload = {
        "available": False, "at": None, "time_label": "",
        "duration_minutes": 0, "targets": [], "moon_note": "",
        "weather_note": "Assuming clear skies—forecast unavailable." if cloud_cover is None else "", "summary": "",
        "has_forecast": cloud_cover is not None,
    }
    dark = night.after_dusk
    if not dark.any():
        payload["summary"] = "The Sun does not get far enough below the horizon for this night-sky plan."
        return payload
    clouds = None if cloud_cover is None else np.asarray(cloud_cover, dtype=float)
    allowed = dark if clouds is None else dark & (clouds < OVERCAST)
    if not allowed.any():
        payload["summary"] = "No observing window expected: the forecast is overcast throughout the night."
        payload["weather_note"] = "Try another night or compare the forecast at a darker location."
        return payload
    clear = np.ones(len(night.times)) if clouds is None else np.minimum(
        1.0, (1.0 - clouds) / (1.0 - ranking.NEGLIGIBLE_CLOUD)
    )
    candidates, rows = [], []
    moon = None
    for target in night.targets:
        if target.magnitude is None and target.id not in ranking.TYPICAL_MAGNITUDE:
            continue
        margin, _ = ranking.detection_margin(night, target, equipment, sky_ratio)
        up = allowed & (target.altitude >= target.min_altitude) & (margin >= ranking.CHALLENGING)
        ease = 1.0 / (1.0 + np.exp(-margin / ranking.SCORE_SCALE))
        scores = np.where(up, 100.0 * ease * clear, 0.0)
        if target.kind == "Moon":
            moon = (target, scores)
        elif scores.any():
            candidates.append(target)
            rows.append(scores)
    if not rows and moon is not None and moon[1].any():
        candidates, rows = [moon[0]], [moon[1]]
    if not rows:
        payload["summary"] = "No useful observing window for this equipment under the selected conditions."
        return payload
    scores = np.stack(rows)
    count = min(TOP_TARGETS, len(rows))
    quality = np.partition(scores, -count, axis=0)[-count:].sum(axis=0)
    valid = allowed & (quality > 0)
    intervals = valid[:-1] & valid[1:]
    starts = np.flatnonzero(intervals & ~np.r_[False, intervals[:-1]])
    ends = np.flatnonzero(intervals & ~np.r_[intervals[1:], False]) + 1
    if not len(starts):
        payload["summary"] = "Only isolated brief opportunities are predicted; no continuous observing window stands out."
        return payload
    step = night.times[1].timestamp() - night.times[0].timestamp()
    desired = max(1, round(SESSION_MINUTES * 60 / step))
    width = min(desired, int(max(ends - starts)))
    # Average the endpoints of each five-minute interval, then average the session.
    interval_quality = (quality[:-1] + quality[1:]) / 2
    means = np.convolve(interval_quality, np.ones(width) / width, mode="valid")
    continuous = np.convolve(intervals.astype(int), np.ones(width, dtype=int), mode="valid") == width
    means = np.where(continuous, means, -np.inf)
    peak = float(np.max(means))
    # Prefer the earliest of nearly equal sessions instead of false precision.
    start = int(np.flatnonzero(means >= peak * 0.995)[0])
    end = start + width
    near_best = np.flatnonzero(quality[start:end + 1] >= np.max(quality[start:end + 1]) * 0.98) + start
    best = int(min(near_best, key=lambda i: abs(i - (start + end) / 2)))
    first, last = night.times[start], night.times[end]
    ordered = np.argsort(-scores[:, best])
    highlights = [candidates[i] for i in ordered if scores[i, best] > 0][:3]
    duration = round((last.timestamp() - first.timestamp()) / 60)

    def clock(moment):
        return moment.strftime("%I:%M %p %Z").lstrip("0")

    first_label = f"{first:%b} {first.day}, {clock(first)}"
    last_label = clock(last) if first.date() == last.date() else f"{last:%b} {last.day}, {clock(last)}"
    payload.update(
        available=True, start=first.isoformat(), end=last.isoformat(),
        at=night.times[best].isoformat(), duration_minutes=duration,
        time_label=f"{first_label} – {last_label}",
        targets=[{"id": t.id, "name": t.name or t.id} for t in highlights],
        summary=("Best available hour for the targets within reach of your equipment."
                 if duration >= SESSION_MINUTES else f"A shorter, {duration}-minute opportunity is the best continuous spell available."),
    )
    moon_up = night.moon_altitude[start:end + 1] > 0
    payload["moon_note"] = (
        "The Moon stays below the horizon during this window." if not moon_up.any() else
        "The Moon is above the horizon throughout this window; its light is included in the estimate." if moon_up.all() else
        "The Moon is above the horizon for part of this window; its light is included in the estimate."
    )
    if clouds is None:
        payload["weather_note"] = "Assuming clear skies—forecast unavailable. The timing uses darkness, moonlight and target positions."
    else:
        average = float(np.mean(clouds[start:end + 1]))
        payload["weather_note"] = (
            f"Forecast: {round(average * 100)}% cloud cover on average. " +
            ("Mostly clear." if average <= ranking.NEGLIGIBLE_CLOUD else
             "Clouds may make observing difficult; any views depend on gaps." if average >= 0.6 else
             "Views may depend on gaps; the forecast does not locate individual clouds.")
        )
    return payload
