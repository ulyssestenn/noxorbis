/* Local all-sky chart. Skyfield and the shared visibility model supply the data. */
(() => {
    "use strict";

    function project(altitude, azimuth, rotation = 0) {
        const radius = 260 * (90 - altitude) / 90;
        const angle = (azimuth + rotation) * Math.PI / 180;
        // Looking up, east belongs on the left of a north-up sky chart.
        return [300 - radius * Math.sin(angle), 300 - radius * Math.cos(angle)];
    }

    function cloudAt(site, instant) {
        if (!site.clouds) return null;
        const wanted = Date.parse(instant);
        const times = site.times.map(t => Date.parse(t));
        if (wanted < times[0] || wanted > times[times.length - 1]) return null;
        const right = times.findIndex(t => t >= wanted);
        if (right === 0 || times[right] === wanted) return site.clouds[right];
        const fraction = (wanted - times[right - 1]) / (times[right] - times[right - 1]);
        return site.clouds[right - 1] * (1 - fraction) + site.clouds[right] * fraction;
    }

    if (typeof module !== "undefined") module.exports = {project, cloudAt};
    if (typeof document === "undefined") return;
    const section = document.getElementById("sky-map");
    if (!section) return;
    const data = JSON.parse(document.getElementById("sky-map-data").textContent);
    const byId = id => document.getElementById(id);
    const svg = byId("sky-chart");
    const drawing = byId("map-drawing");
    const slider = byId("map-time");
    const siteSelect = byId("map-site");
    const objectSelect = byId("map-object");
    const status = byId("map-status");
    const empty = byId("map-empty");
    const cache = new Map();
    let frame = null;
    let homeFrame = null;
    let selected = "";
    let revealSelection = false;
    let rotation = 0;
    let zoom = 1;
    let center = [300, 300];
    let controller;
    let requestNumber = 0;
    let debounce;

    section.hidden = false;
    document.querySelectorAll(".map-jump").forEach(button => { button.hidden = false; });

    function element(tag, attributes = {}, text = "", parent = drawing) {
        const node = document.createElementNS("http://www.w3.org/2000/svg", tag);
        for (const [key, value] of Object.entries(attributes)) node.setAttribute(key, value);
        if (text) node.textContent = text;
        parent.appendChild(node);
        return node;
    }

    function currentTime() { return data.times[Number(slider.value)]; }

    function isDeepSky(object) { return object.kind !== "Planet" && object.kind !== "Moon"; }

    function syncLayers() {
        byId("map-deepsky-labels").disabled = !byId("map-deepsky").checked;
    }

    function clock(instant, timezone) {
        return new Intl.DateTimeFormat(undefined, {
            timeZone: timezone, month: "short", day: "numeric", hour: "numeric", minute: "2-digit",
            timeZoneName: "short"
        }).format(new Date(instant));
    }

    const cloudButtons = [...document.querySelectorAll(".cloud-hour[data-cloud-time]")];

    function syncCloudButtons() {
        if (!cloudButtons.length) return;
        const current = Date.parse(currentTime());
        let nearestBtn = null;
        let nearestDiff = Infinity;
        cloudButtons.forEach(btn => {
            const diff = Math.abs(Date.parse(btn.dataset.cloudTime) - current);
            if (diff < nearestDiff) {
                nearestDiff = diff;
                nearestBtn = btn;
            }
        });
        cloudButtons.forEach(btn => {
            btn.setAttribute("aria-pressed", String(btn === nearestBtn && nearestDiff <= 3600000));
        });
    }

    function updateClock() {
        const site = data.sites[siteSelect.value];
        byId("map-new").disabled = siteSelect.value !== "dark";
        const label = clock(currentTime(), site.timezone);
        byId("map-clock").textContent = label;
        slider.setAttribute("aria-valuetext", label);
        byId("map-place").textContent = site.label;
        const googleLink = byId("map-google-link");
        if (googleLink) googleLink.hidden = siteSelect.value !== "dark";
        byId("map-pollution-link").href = site.pollution_url;
        syncCloudButtons();
        updateWindow();
    }

    function updateWindow() {
        const plan = data.sites[siteSelect.value].window;
        if (!plan) return;
        byId("window-heading").textContent = siteSelect.value === "dark" ? "Best observing window · darker location" : "Best observing window";
        byId("window-time").textContent = plan.time_label;
        byId("window-time").hidden = !plan.available;
        byId("window-summary").textContent = plan.summary;
        byId("window-targets").textContent = plan.targets.length ? `Good targets: ${plan.targets.map(t => t.name).join(", ")}.` : "";
        byId("window-targets").hidden = !plan.targets.length;
        byId("window-weather").textContent = plan.weather_note;
        byId("window-moon").textContent = plan.moon_note;
        byId("window-moon").hidden = !plan.moon_note;
        byId("map-window").hidden = !plan.available;
    }

    async function fetchFrame(key, signal) {
        const site = data.sites[key];
        const params = new URLSearchParams({
            lat: site.latitude, lon: site.longitude, at: currentTime(),
            equipment: data.equipment, sky_ratio: site.sky_ratio
        });
        const clouds = cloudAt(site, currentTime());
        if (clouds !== null) params.set("cloud", clouds);
        const url = `${section.dataset.frameUrl}?${params}`;
        if (cache.has(url)) return cache.get(url);
        const response = await fetch(url, {signal, headers: {Accept: "application/json"}});
        if (!response.ok) throw new Error("The sky map could not be loaded.");
        const payload = await response.json();
        cache.set(url, payload);
        if (cache.size > 32) cache.delete(cache.keys().next().value);
        return payload;
    }

    function clearSky(message) {
        frame = null;
        drawing.replaceChildren();
        empty.textContent = message;
        empty.hidden = false;
        objectSelect.replaceChildren(new Option("Choose an object", ""));
        byId("map-detail").replaceChildren();
    }

    async function loadFrame() {
        clearTimeout(debounce);
        controller?.abort();
        controller = new AbortController();
        const signal = controller.signal;
        const number = ++requestNumber;
        updateClock();
        clearSky("Loading the sky…");
        status.textContent = "Loading the sky…";
        section.setAttribute("aria-busy", "true");
        byId("map-retry").hidden = true;
        try {
            const key = siteSelect.value;
            const compare = key === "dark" && byId("map-new").checked;
            const results = await Promise.all([
                fetchFrame(key, signal), compare ? fetchFrame("home", signal) : Promise.resolve(null)
            ]);
            if (number !== requestNumber) return;
            [frame, homeFrame] = results;
            if (revealSelection) {
                const object = frame.targets.find(o => o.id === selected);
                if (object && isDeepSky(object)) byId("map-deepsky").checked = true;
                revealSelection = false;
            }
            syncLayers();
            updateConditions();
            updateObjects();
            render();
        } catch (error) {
            if (number !== requestNumber || error.name === "AbortError") return;
            clearSky("The map could not be loaded. Try again below.");
            status.textContent = "The observing list and individual sky chart links are still available.";
            byId("map-retry").hidden = false;
        } finally {
            if (number === requestNumber) section.removeAttribute("aria-busy");
        }
    }

    function updateConditions() {
        const site = data.sites[siteSelect.value];
        byId("map-conditions").textContent = `${site.brightness.toFixed(1)} mag/arcsec² · ${site.source}. ` +
            `${frame.moon_phase}, ${Math.round(frame.moon_illumination * 100)}% lit` +
            (frame.moon_altitude > 0 ? `, ${Math.round(frame.moon_altitude)}° above the horizon.` : ", below the horizon.");
        if (frame.cloud === null) {
            byId("map-weather").textContent = "Assuming clear skies—forecast unavailable. Forecasts cover the next seven days.";
        } else if (frame.overcast) {
            byId("map-weather").textContent = `${Math.round(frame.cloud * 100)}% cloud cover forecast. No observing expected.`;
        } else if (frame.cloud > 0.1) {
            byId("map-weather").textContent = `${Math.round(frame.cloud * 100)}% cloud cover forecast. Objects shown may be visible through gaps; cloud positions are unknown.`;
        } else {
            byId("map-weather").textContent = `${Math.round(frame.cloud * 100)}% cloud cover forecast. Mostly clear.`;
        }
        if (frame.daylight) status.textContent = "The sky is too bright for this night-sky view. Move the time slider into the night.";
        else if (frame.overcast) status.textContent = "No observing expected. Try another time or the other location.";
        else status.textContent = `${frame.stars.length} naked-eye stars · ${frame.targets.length} targets within reach of your equipment.`;
    }

    function updateObjects() {
        objectSelect.replaceChildren(new Option("Choose an object", ""));
        const targets = document.createElement("optgroup");
        targets.label = "Recommended targets";
        frame.targets.forEach(o => targets.appendChild(new Option(o.name === o.id ? o.id : `${o.id} · ${o.name}`, o.id)));
        objectSelect.appendChild(targets);
        const stars = document.createElement("optgroup");
        stars.label = "Named stars";
        frame.stars.filter(o => o.named).sort((a, b) => a.name.localeCompare(b.name))
            .forEach(o => stars.appendChild(new Option(o.name, o.id)));
        objectSelect.appendChild(stars);
        objectSelect.value = selected;
        showDetail();
    }

    function showDetail() {
        const detail = byId("map-detail");
        detail.replaceChildren();
        if (!selected || !frame) return;
        const object = [...frame.targets, ...frame.stars].find(o => o.id === selected);
        if (!object) {
            detail.textContent = `${selected} is not expected to be visible at this time under these conditions.`;
            return;
        }
        const name = document.createElement("strong");
        name.textContent = object.name === object.id ? object.name : `${object.name} (${object.id})`;
        const position = document.createElement("p");
        position.textContent = `${Math.round(object.altitude)}° above the horizon · ${Math.round(object.azimuth)}° azimuth` +
            (object.direction ? ` (${object.direction})` : "") + ".";
        const rating = document.createElement("p");
        rating.textContent = object.kind + (object.rating ? ` · ${object.rating} · score ${object.score}` : " · Naked eye");
        detail.append(name, position, rating);
        if (object.magnitude_estimate != null) {
            const brightness = document.createElement("p");
            brightness.textContent = `Approximate observing magnitude ≈${object.magnitude_estimate.toFixed(1)}.` +
                (object.magnitude == null ? " OpenNGC magnitude unavailable." : "");
            detail.appendChild(brightness);
        }
        const visual = object.kind === "Star" ? frame.star_appearance : object.appearance;
        if (visual) {
            const expectation = document.createElement("p");
            expectation.className = "map-expectation";
            const expectationTitle = document.createElement("strong");
            expectationTitle.textContent = "What to expect";
            expectation.append(expectationTitle, document.createElement("br"), visual);
            detail.appendChild(expectation);
        }
        if (object.observing_note) {
            const note = document.createElement("p");
            note.textContent = object.observing_note;
            detail.appendChild(note);
        }
        for (const [label, url] of [[object.about_label || "About", object.about], ["Detailed sky chart", object.chart],
                                  [object.observing_source_label, object.observing_source]]) {
            if (!url) continue;
            const link = document.createElement("a");
            link.href = url;
            link.target = "_blank";
            link.rel = "noopener";
            link.textContent = label;
            if (url === object.about && object.about_source) link.title = `More about this object (${object.about_source})`;
            detail.appendChild(link);
        }
    }

    function chooseObject(id) {
        selected = id;
        objectSelect.value = id;
        const object = frame && [...frame.targets, ...frame.stars].find(o => o.id === id);
        if (object && frame.targets.includes(object) && isDeepSky(object)) {
            byId("map-deepsky").checked = true;
            syncLayers();
        }
        if (zoom > 1 && object) center = project(object.altitude, object.azimuth, rotation);
        showDetail();
        render();
    }

    function render() {
        if (!frame) return;
        drawing.replaceChildren();
        element("circle", {cx: 300, cy: 300, r: 260, class: "map-disc"});
        const skyGroup = element("g", {"clip-path": "url(#sky-disc)"});
        [30, 60].forEach(alt => {
            element("circle", {cx: 300, cy: 300, r: 260 * (90 - alt) / 90, class: "map-grid"}, "", skyGroup);
            element("text", {x: 305, y: 300 - 260 * (90 - alt) / 90 - 5, class: "map-grid-label"}, `${alt}°`, skyGroup);
        });
        element("text", {x: 300, y: 313, class: "map-grid-label", "text-anchor": "middle"}, "Overhead", skyGroup);
        const positions = new Map(frame.stars.map(o => [o.id, project(o.altitude, o.azimuth, rotation)]));
        if (byId("map-lines").checked) {
            frame.lines.forEach(([a, b, name]) => {
                const [x1, y1] = positions.get(a);
                const [x2, y2] = positions.get(b);
                const line = element("line", {x1, y1, x2, y2, class: "map-constellation"}, "", skyGroup);
                element("title", {}, name, line);
            });
        }
        const homeIds = homeFrame ? new Set([...homeFrame.stars, ...homeFrame.targets].map(o => o.id)) : null;
        const labelBoxes = [];
        function label(text, x, y, className, priority = false) {
            const width = text.length * 6;
            const left = priority ? Math.max(42, Math.min(x + 8, 558 - width)) : x + 8;
            const box = [left, y - 14, left + width, y];
            if (!priority && labelBoxes.some(b => box[0] < b[2] && box[2] > b[0] && box[1] < b[3] && box[3] > b[1])) return;
            if (!priority && box[2] > 558) return;
            labelBoxes.push(box);
            element("text", {x: left, y: y - 4, class: className}, text, skyGroup);
        }
        function marker(object, target) {
            const [x, y] = target ? project(object.altitude, object.azimuth, rotation) : positions.get(object.id);
            const gained = homeIds && !homeIds.has(object.id);
            if (gained) element("circle", {cx: x, cy: y, r: target ? 10 : 6, class: "map-gain"}, "", skyGroup);
            const group = element("g", {class: "map-marker", "data-object": object.id}, "", skyGroup);
            element("circle", {cx: x, cy: y, r: target ? 10 : 7, fill: "transparent"}, "", group);
            const deepSky = target && isDeepSky(object);
            if (deepSky) {
                const radius = object.id === selected ? 5 : 3.5;
                element("path", {d: `M${x},${y - radius} l${radius},${radius} -${radius},${radius} -${radius},-${radius} Z`,
                    class: `map-target map-deepsky${object.id === selected ? " is-selected" : ""}`}, "", group);
            } else {
                const radius = target ? (object.kind === "Moon" ? 6 : 4) : Math.max(0.7, 2.8 - object.magnitude * 0.35);
                element("circle", {cx: x, cy: y, r: radius, class: target ? "map-target" : "map-star"}, "", group);
            }
            element("title", {}, `${object.name} · ${Math.round(object.altitude)}° up`, group);
            group.addEventListener("click", () => chooseObject(object.id));
            if (object.id === selected) element("circle", {cx: x, cy: y, r: 13, class: "map-selection"}, "", skyGroup);
            if (target && (!deepSky || byId("map-deepsky-labels").checked || object.id === selected)) {
                label(object.id, x, y, "map-target-label", object.id === selected);
            } else if (!target && object.id === selected) {
                label(object.name, x, y, "map-star-label", true);
            }
        }
        frame.stars.forEach(o => marker(o, false));
        const plottedTargets = frame.targets.filter(o => !isDeepSky(o) || byId("map-deepsky").checked);
        [...plottedTargets].sort((a, b) => Number(b.id === selected) - Number(a.id === selected))
            .forEach(o => marker(o, true));
        frame.stars.filter(o => o.named && o.magnitude <= 2).sort((a, b) => a.magnitude - b.magnitude)
            .forEach(o => { const [x, y] = positions.get(o.id); label(o.name, x, y, "map-star-label"); });
        [["N", 0], ["E", 90], ["S", 180], ["W", 270]].forEach(([name, az]) => {
            const [x, y] = project(-7, az, rotation);
            element("text", {x, y: y + 5, "text-anchor": "middle", class: "map-cardinal"}, name);
        });
        empty.hidden = !(frame.overcast || frame.daylight || (!frame.stars.length && !plottedTargets.length));
        empty.textContent = frame.overcast ? "No observing expected" : frame.daylight ? "Move the slider into the night" :
            frame.targets.length && !plottedTargets.length ? "Deep-sky objects are hidden" : "Nothing is expected to be visible";
        const size = 600 / zoom;
        const half = size / 2;
        center = center.map(n => Math.max(half, Math.min(600 - half, n)));
        svg.setAttribute("viewBox", `${center[0] - half} ${center[1] - half} ${size} ${size}`);
        svg.style.touchAction = zoom > 1 ? "none" : "pan-y";
        byId("map-zoom-in").disabled = zoom >= 4;
        byId("map-zoom-out").disabled = zoom <= 1;
    }

    slider.addEventListener("input", () => {
        controller?.abort();
        requestNumber++;
        clearTimeout(debounce);
        updateClock();
        clearSky("Loading the sky…");
        debounce = setTimeout(loadFrame, 160);
    });
    slider.addEventListener("change", loadFrame);
    siteSelect.addEventListener("change", loadFrame);
    byId("map-new").addEventListener("change", loadFrame);
    byId("map-lines").addEventListener("change", render);
    byId("map-deepsky").addEventListener("change", () => { syncLayers(); render(); });
    byId("map-deepsky-labels").addEventListener("change", render);
    byId("map-retry").addEventListener("click", loadFrame);
    objectSelect.addEventListener("change", () => chooseObject(objectSelect.value));
    function advance(offset) {
        slider.value = Math.max(0, Math.min(data.times.length - 1, Number(slider.value) + offset));
        loadFrame();
    }
    byId("map-earlier").addEventListener("click", () => advance(-6));
    byId("map-later").addEventListener("click", () => advance(6));
    byId("map-window").addEventListener("click", () => {
        const plan = data.sites[siteSelect.value].window;
        if (!plan?.available) return;
        const wanted = Date.parse(plan.at);
        slider.value = data.times.reduce((best, t, i) =>
            Math.abs(Date.parse(t) - wanted) < Math.abs(Date.parse(data.times[best]) - wanted) ? i : best, 0);
        section.scrollIntoView({behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "instant" : "smooth", block: "start"});
        loadFrame();
    });
    byId("map-rotate-left").addEventListener("click", () => { rotation -= 30; render(); });
    byId("map-rotate-right").addEventListener("click", () => { rotation += 30; render(); });
    byId("map-zoom-in").addEventListener("click", () => { zoom = Math.min(4, zoom * 1.5); render(); });
    byId("map-zoom-out").addEventListener("click", () => { zoom = Math.max(1, zoom / 1.5); render(); });
    byId("map-reset").addEventListener("click", () => { zoom = 1; center = [300, 300]; rotation = 0; render(); });
    cloudButtons.forEach(button => {
        button.addEventListener("click", () => {
            const wanted = Date.parse(button.dataset.cloudTime);
            const nearest = data.times.reduce((best, t, i) =>
                Math.abs(Date.parse(t) - wanted) < Math.abs(Date.parse(data.times[best]) - wanted) ? i : best, 0);
            slider.value = nearest;
            loadFrame();
        });
    });
    document.querySelectorAll(".map-jump").forEach(button => {
        button.addEventListener("click", () => {
            const key = button.dataset.mapSite;
            if (!data.sites[key]) return;
            siteSelect.value = key;
            selected = button.dataset.mapObject;
            revealSelection = true;
            const wanted = Date.parse(button.dataset.mapTime);
            const nearest = data.times.reduce((best, t, i) =>
                Math.abs(Date.parse(t) - wanted) < Math.abs(Date.parse(data.times[best]) - wanted) ? i : best, 0);
            slider.value = nearest;
            section.scrollIntoView({behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "instant" : "smooth", block: "start"});
            loadFrame();
        });
    });
    // Pointer dragging pans an enlarged chart without changing the selected time.
    let drag;
    svg.addEventListener("pointerdown", event => {
        if (zoom <= 1 || event.target.closest(".map-marker")) return;
        drag = {x: event.clientX, y: event.clientY, center: [...center]};
        svg.setPointerCapture(event.pointerId);
    });
    svg.addEventListener("pointermove", event => {
        if (!drag) return;
        const scale = (600 / zoom) / svg.getBoundingClientRect().width;
        center = [drag.center[0] - (event.clientX - drag.x) * scale, drag.center[1] - (event.clientY - drag.y) * scale];
        render();
    });
    svg.addEventListener("pointerup", () => { drag = null; });
    svg.addEventListener("pointercancel", () => { drag = null; });
    loadFrame();
})();
