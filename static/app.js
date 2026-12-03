// Red-light field mode: switch between Observatory Instrument and OLED black
// with crimson text to preserve dark adaptation outdoors.
(function () {
    const toggle = document.getElementById("redlight-toggle");
    if (!toggle) return;
    const themeMeta = document.querySelector('meta[name="theme-color"]');

    function apply(redlight) {
        if (redlight) {
            document.documentElement.dataset.theme = "redlight";
        } else {
            delete document.documentElement.dataset.theme;
        }
        toggle.setAttribute("aria-pressed", String(redlight));
        if (themeMeta) {
            themeMeta.setAttribute("content", redlight ? "#000000" : "#090a0c");
        }
        try {
            if (redlight) {
                localStorage.setItem("noxorbis-theme", "redlight");
            } else {
                localStorage.removeItem("noxorbis-theme");
            }
        } catch (e) {}
    }

    toggle.hidden = false;
    toggle.setAttribute("aria-pressed", String(document.documentElement.dataset.theme === "redlight"));
    toggle.addEventListener("click", function () {
        apply(document.documentElement.dataset.theme !== "redlight");
    });
})();

// "Use my location": ask the browser where the device is, then show the sky
// for that spot with whatever else is chosen in the form.

(function () {
    const button = document.getElementById("locate");
    const message = document.getElementById("locate-message");
    if (!button || !("geolocation" in navigator)) {
        return;
    }
    const form = button.closest("form");
    button.hidden = false;

    function say(text) {
        message.textContent = text;
        message.hidden = !text;
    }

    button.addEventListener("click", function () {
        button.disabled = true;
        say("Finding your location…");

        navigator.geolocation.getCurrentPosition(
            function (position) {
                // Four decimal places is about 10 metres: plenty for the sky.
                const latitude = position.coords.latitude.toFixed(4);
                const longitude = position.coords.longitude.toFixed(4);

                const query = new URLSearchParams(new FormData(form));
                query.delete("location");
                query.set("lat", latitude);
                query.set("lon", longitude);
                query.set("name", "My location");
                // The browser already knows the timezone, which saves a lookup.
                query.set("tz", Intl.DateTimeFormat().resolvedOptions().timeZone || "");
                window.location.assign(form.action + "?" + query.toString());
            },
            function (error) {
                button.disabled = false;
                say(
                    error.code === error.PERMISSION_DENIED
                        ? "Location access was refused. You can type a place instead."
                        : "Couldn't find your location. You can type a place instead."
                );
            },
            { enableHighAccuracy: false, timeout: 10000, maximumAge: 600000 }
        );
    });
})();
