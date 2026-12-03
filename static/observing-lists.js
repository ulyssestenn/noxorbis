// Enhance the observing lists into keyboard-accessible tabs with quick filters.
// Both lists remain readable if JavaScript is unavailable.
(function () {
    "use strict";
    const section = document.getElementById("observing-lists");
    if (!section) return;
    const tablist = section.querySelector(".observing-tabs");
    const tabs = [...tablist.querySelectorAll("button")];
    const panels = tabs.map(tab => document.getElementById(tab.getAttribute("aria-controls")));
    const filterBar = document.getElementById("observing-filters");
    let activePanel = 0;
    let activeFilter = "all";

    const FILTERS = [
        { key: "all", label: "All", match: () => true },
        { key: "solar", label: "Planets & Moon", match: r => r.dataset.kind === "Planet" || r.dataset.kind === "Moon" },
        { key: "cluster", label: "Clusters", match: r => /cluster|star/i.test(r.dataset.kind || "") },
        { key: "nebula", label: "Nebulae", match: r => /nebula|remnant/i.test(r.dataset.kind || "") },
        { key: "galaxy", label: "Galaxies", match: r => /galaxy/i.test(r.dataset.kind || "") },
        { key: "easy", label: "Easy only", match: r => r.dataset.rating === "Easy" }
    ];

    function applyFilter(key) {
        activeFilter = key;
        const panel = panels[activePanel];
        const rows = panel ? [...panel.querySelectorAll("tbody tr[data-kind]")] : [];
        const rule = FILTERS.find(f => f.key === key) || FILTERS[0];
        rows.forEach(row => {
            row.hidden = !rule.match(row);
        });
        if (filterBar) {
            filterBar.querySelectorAll("button[data-filter]").forEach(btn => {
                btn.setAttribute("aria-pressed", String(btn.dataset.filter === activeFilter));
            });
        }
    }

    function renderFilters() {
        if (!filterBar) return;
        const panel = panels[activePanel];
        const rows = panel ? [...panel.querySelectorAll("tbody tr[data-kind]")] : [];
        rows.forEach(row => { row.hidden = false; });
        activeFilter = "all";
        filterBar.replaceChildren();
        const available = FILTERS.filter(f => f.key === "all" || rows.some(f.match));
        if (rows.length < 2 || available.length <= 2) {
            filterBar.hidden = true;
            return;
        }
        available.forEach(f => {
            const btn = document.createElement("button");
            btn.type = "button";
            btn.className = "filter-chip";
            btn.dataset.filter = f.key;
            btn.setAttribute("aria-pressed", String(f.key === "all"));
            btn.textContent = f.label;
            btn.addEventListener("click", () => applyFilter(f.key));
            filterBar.appendChild(btn);
        });
        filterBar.hidden = false;
    }

    function select(index, focus = false) {
        activePanel = index;
        tabs.forEach((tab, i) => {
            tab.setAttribute("aria-selected", String(i === index));
            tab.tabIndex = i === index ? 0 : -1;
            panels[i].hidden = i !== index;
        });
        renderFilters();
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
