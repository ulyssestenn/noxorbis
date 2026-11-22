"""Short visual-observing expectations, without runtime text generation.

Background: NASA's Skywatching FAQ and Night Sky Network's 'Binoculars:
A Great First Telescope'. These are conservative descriptions, not images
or promises of resolved detail; seeing, magnification and experience vary.
"""


def describe(target_id, kind, equipment_key="eye", rating=None):
    equipment_key = equipment_key if equipment_key in {"eye", "binoculars", "telescope"} else "eye"
    index = {"eye": 0, "binoculars": 1, "telescope": 2}[equipment_key]
    if kind == "Star":
        return "A point of light, rather than a visible stellar disk. Brightness and subtle color help distinguish it from neighboring stars."
    special = {
        "Moon": (
            "A bright disk or crescent with dark lunar seas visible to the eye; the outline follows the Moon's phase.",
            "Dark lunar seas, larger craters and a rough-looking boundary between the lit and unlit parts. Hold the binoculars steady.",
            "Craters, mountain shadows and other surface detail. Relief stands out near the boundary between day and night; a full Moon looks flatter.",
        ),
        "Jupiter": (
            "A bright, usually steady point of light. The disk, cloud belts and moons need optical aid.",
            "A bright point with some of its four large moons sometimes visible as tiny points beside it. Steady support helps; moons can be hidden or lost in glare.",
            "A small disk; its main cloud belts and some of the four large moons may be visible. Detail depends on magnification and steady air.",
        ),
        "Saturn": (
            "A star-like point. Its rings cannot be resolved by the unaided eye.",
            "A star-like point; ordinary 10×50 binoculars generally do not resolve the rings.",
            "A small disk with a ring system whose apparent width changes with viewing angle. Favorable magnification and steady air make a difference.",
        ),
        "Mars": (
            "A reddish point of light; surface features are not visible to the unaided eye.",
            "A reddish, star-like point. Ordinary binoculars do not reveal surface markings.",
            "A small reddish disk. Surface markings are difficult and depend strongly on Mars's distance, magnification and steady air.",
        ),
        "Venus": (
            "A very bright, star-like point. Its phase is not resolved by the unaided eye.",
            "A very bright point; ordinary binoculars do not provide a detailed view of its disk.",
            "A small, bright disk showing a phase that changes over time. The cloud-covered planet does not reveal its surface.",
        ),
        "Mercury": (
            "A star-like point, usually low in the twilight. Its disk and phase need a telescope.",
            "A small, star-like point in the twilight; ordinary binoculars do not reveal surface detail.",
            "A tiny disk with a changing phase. Its low altitude and atmospheric shimmer often make detail difficult.",
        ),
        "M45": (
            "A compact group of stars: the brightest Pleiades members are individually visible when conditions allow.",
            "A sparkling group of individual stars. A wide binocular view suits this large cluster particularly well.",
            "Many individual stars. Use a low-power, wide-field eyepiece; the whole cluster may not fit in one view. Photographic nebulosity is much harder to see.",
        ),
        "M31": (
            "A faint, diffuse patch of light; its spiral structure is not a naked-eye sight.",
            "An elongated, gray glow with a brighter central region. The faint outer galaxy can be much larger than the part you notice first.",
            "A gray central glow, with fainter surrounding light under good skies. Use low power for context; do not expect the colorful spiral seen in photographs.",
        ),
    }
    if target_id in special:
        text = special[target_id][index]
    elif target_id in {"Uranus", "Neptune"}:
        text = (
            "An extremely faint, star-like point, if it is within reach at all; precise identification is essential."
            if index < 2 else "A very small, faint disk that may still look star-like at low magnification. Do not expect resolved atmospheric detail."
        )
    elif kind in {"Galaxy", "Galaxy pair", "Galaxy triplet", "Galaxy group"}:
        text = (
            "A faint, diffuse patch, if visible at all; no individual stars or spiral structure are expected.",
            "One or more faint gray patches, often with a brighter center. Fine spiral detail is generally out of reach.",
            "A dim gray patch or elongated glow, sometimes with a brighter nucleus. Shape and contrast are subtler than in photographs.",
        )[index]
    elif kind == "Globular cluster":
        text = (
            "A faint, compact hazy spot; individual cluster stars are not resolved by eye.",
            "A small, round fuzzy glow, often brighter toward the middle.",
            "A concentrated ball of light. Brighter examples may show some outer stars under good conditions; much of the cluster can remain unresolved.",
        )[index]
    elif kind in {"Open cluster", "Star group"}:
        text = (
            "A small grouping or misty patch; the brightest members of some large clusters can be seen individually.",
            "A group of individual points of light, with fainter members sometimes blending into a glow. Large groups benefit from the wide view.",
            "A richer field of individual stars. Low magnification helps keep larger clusters in one view.",
        )[index]
    elif kind == "Cluster with nebula":
        text = (
            "A small grouping or faint patch; any surrounding nebulosity is harder to distinguish than the brightest stars.",
            "A group of stars, possibly with a faint surrounding glow. The stars are usually easier than the nebulosity.",
            "Individual stars with a possible pale surrounding glow. Moonlight and local sky brightness can hide the nebulosity.",
        )[index]
    elif kind == "Planetary nebula":
        text = (
            "A very faint compact patch, generally requiring optical aid rather than the unaided eye.",
            "A tiny hazy or star-like point; it may be difficult to distinguish from surrounding stars.",
            "A small disk or compact patch. Internal structure varies by object and may require more magnification and steadier air.",
        )[index]
    elif kind == "Double star":
        text = (
            "A single-looking point or close pair, depending on the stars' separation and brightness.",
            "A pair of points if they are separated enough for these binoculars; a close pair can still look like one star.",
            "A pair of points if their separation, brightness and atmospheric steadiness allow them to be resolved.",
        )[index]
    else:
        text = (
            "A faint cloudy patch, if visible. Photographic colors and fine detail are not a realistic naked-eye expectation.",
            "A faint, usually pale or gray glow. Dark adaptation and a darker sky help reveal its outline.",
            "A pale glow with subtle shape or structure under good conditions. Extended photographic colors and fine detail may be much less apparent visually.",
        )[index]
    if rating == "Challenging":
        text += " At the predicted visibility limit, you may notice only a fleeting hint after dark adaptation."
    return text
