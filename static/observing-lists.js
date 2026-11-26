// Enhance the observing lists into keyboard-accessible tabs.
// Both lists remain readable if JavaScript is unavailable.
(function () {
    "use strict";
    const section = document.getElementById("observing-lists");
    if (!section) return;
    const tablist = section.querySelector(".observing-tabs");
    const tabs = [...tablist.querySelectorAll("button")];
    const panels = tabs.map(tab => document.getElementById(tab.getAttribute("aria-controls")));

    function select(index, focus = false) {
        tabs.forEach((tab, i) => {
            tab.setAttribute("aria-selected", String(i === index));
            tab.tabIndex = i === index ? 0 : -1;
            panels[i].hidden = i !== index;
        });
        if (focus) tabs[index].focus();
    }

    tablist.setAttribute("role", "tablist");
    tabs.forEach((tab, i) => {
        tab.setAttribute("role", "tab");
        panels[i].setAttribute("role", "tabpanel");
        panels[i].setAttribute("aria-labelledby", tab.id);
        panels[i].tabIndex = 0;
        tab.addEventListener("click", () => select(i));
        tab.addEventListener("keydown", event => {
            let next;
            if (event.key === "ArrowRight") next = (i + 1) % tabs.length;
            else if (event.key === "ArrowLeft") next = (i + tabs.length - 1) % tabs.length;
            else if (event.key === "Home") next = 0;
            else if (event.key === "End") next = tabs.length - 1;
            else return;
            event.preventDefault();
            select(next, true);
        });
    });
    select(0);
    section.classList.add("is-tabbed");
    tablist.hidden = false;
})();
