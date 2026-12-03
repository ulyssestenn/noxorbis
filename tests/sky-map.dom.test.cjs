/* Exercise the real page and chart script against real Flask map responses. */
const {test} = require('node:test');
const assert = require('node:assert/strict');
const {readFileSync} = require('node:fs');
const {execFile, execFileSync} = require('node:child_process');
const {promisify} = require('node:util');
const path = require('node:path');
const {JSDOM, VirtualConsole} = require('jsdom');
const run = promisify(execFile);
const root = path.resolve(__dirname, '..');
const python = process.env.PYTHON || 'python3';

const pageFixture = `
from datetime import datetime, timedelta, timezone
import app
from noxorbis import geocode, lightpollution, weather, darksites
class Clock(datetime):
    @classmethod
    def now(cls, tz=None):
        return cls(2026, 1, 10, 12, tzinfo=timezone.utc).astimezone(tz)
app.datetime = Clock
geocode.timezone_at = lambda *a: 'America/New_York'
lightpollution.lookup = lambda *a: lightpollution.SkyBrightness(9, 'Atlas (test fixture)')
darksites.find = lambda *a: darksites.DarkSite(42.77, -72.76, lightpollution.SkyBrightness(.45, 'Atlas (test fixture)'), 146, 'WNW')
def forecast(lat, lon, start, end):
    return weather.Forecast([start + timedelta(hours=h) for h in range(25)], [20 if lon > -72 else 0] * 25)
weather.forecast = forecast
with app.app.test_client() as c:
    r = c.get('/sky?lat=42.3601&lon=-71.0589&tz=America/New_York&name=Boston&date=2026-01-15&travel=100')
    assert r.status_code == 200
    print(r.get_data(as_text=True))
`;
const api = `
import json, sys
from app import app
with app.test_client() as c:
    r = c.get(sys.argv[1])
    print(json.dumps({'status': r.status_code, 'body': r.json}))
`;

async function waitFor(predicate) {
    const deadline = Date.now() + 10000;
    while (!predicate()) {
        if (Date.now() > deadline) throw new Error('Map UI did not reach the expected state');
        await new Promise(resolve => setTimeout(resolve, 20));
    }
}

test('map controls, darker-site gains, selection, weather and retries work together', async () => {
    const html = execFileSync(python, ['-c', pageFixture], {cwd: root, encoding: 'utf8', maxBuffer: 2e6});
    const console = new VirtualConsole();
    const errors = [];
    console.on('jsdomError', e => errors.push(e.message));
    const dom = new JSDOM(html, {url: 'http://noxorbis.test/sky', runScripts: 'outside-only', virtualConsole: console});
    const window = dom.window;
    const document = window.document;
    const get = id => document.getElementById(id);
    const change = id => get(id).dispatchEvent(new window.Event('change', {bubbles: true}));
    const settled = () => !get('sky-map').hasAttribute('aria-busy');
    let mode = 'normal';
    let fetches = 0;
    window.matchMedia = () => ({matches: true});
    window.HTMLElement.prototype.scrollIntoView = () => {};
    window.fetch = async url => {
        fetches++;
        if (mode === 'error') throw new Error('Service unavailable');
        const parsed = new URL(url, 'http://noxorbis.test');
        if (mode === 'overcast') parsed.searchParams.set('cloud', '1');
        if (mode === 'no-forecast') parsed.searchParams.delete('cloud');
        const {stdout} = await run(python, ['-c', api, parsed.pathname + parsed.search], {cwd: root, maxBuffer: 2e6});
        const response = JSON.parse(stdout);
        return {ok: response.status === 200, json: async () => response.body};
    };
    try {
        // Without JavaScript, both lists and their chart links remain readable.
        assert.equal(document.querySelector('.observing-tabs').hidden, true);
        assert.equal(get('list-home').hidden, false);
        assert.equal(get('list-dark').hidden, false);
        window.eval(readFileSync(path.join(root, 'static/observing-lists.js'), 'utf8'));
        assert.equal(document.querySelector('.observing-tabs').getAttribute('role'), 'tablist');
        assert.equal(get('list-tab-home').getAttribute('aria-selected'), 'true');
        assert.equal(get('list-home').hidden, false);
        assert.equal(get('list-dark').hidden, true);
        get('list-tab-dark').click();
        assert.equal(get('list-home').hidden, true);
        assert.equal(get('list-dark').hidden, false);
        const homeIds = new Set([...get('list-home').querySelectorAll('.object-id')].map(n => n.textContent));
        const darkIds = [...get('list-dark').querySelectorAll('.object-id')].map(n => n.textContent);
        assert.ok(darkIds.length > 0);
        assert.ok(darkIds.every(id => !homeIds.has(id)), 'the darker list contains only newly visible targets');
        assert.equal(Number(get('list-tab-dark').querySelector('.count').textContent), darkIds.length);
        get('list-tab-dark').dispatchEvent(new window.KeyboardEvent('keydown', {key: 'ArrowRight', bubbles: true}));
        assert.equal(document.activeElement.id, 'list-tab-home');
        assert.equal(get('list-home').hidden, false);
        assert.equal(get('list-tab-dark').tabIndex, -1);
        get('list-tab-home').dispatchEvent(new window.KeyboardEvent('keydown', {key: 'End', bubbles: true}));
        assert.equal(document.activeElement.id, 'list-tab-dark');
        get('list-tab-dark').dispatchEvent(new window.KeyboardEvent('keydown', {key: 'Home', bubbles: true}));
        assert.equal(document.activeElement.id, 'list-tab-home');

        window.eval(readFileSync(path.join(root, 'static/sky-map.js'), 'utf8'));
        await waitFor(() => settled() && get('map-status').textContent.includes('naked-eye stars'));
        assert.equal(get('sky-map').hidden, false);
        assert.equal(get('map-google-link').hidden, true);
        assert.equal(get('map-pollution-link').href, 'https://www.lightpollutionmap.info/#zoom=8&lat=42.3601&lon=-71.0589');
        const requestsBeforeTabs = fetches;
        get('list-tab-dark').click(); get('list-tab-home').click();
        assert.equal(fetches, requestsBeforeTabs, 'switching lists does not recalculate the map');
        assert.ok(document.querySelectorAll('.map-star').length > 400);
        assert.match(get('map-weather').textContent, /20%.*gaps/);
        const nightlyMoonPicture = document.querySelector('.moon-phase-picture').outerHTML;
        const config = JSON.parse(get('sky-map-data').textContent);
        const homePlan = config.sites.home.window;
        assert.ok(homePlan.available);
        assert.equal(get('window-time').textContent, homePlan.time_label);
        get('map-window').click(); await waitFor(settled);
        const chartInstant = config.times[Number(get('map-time').value)];
        assert.equal(Date.parse(chartInstant), Date.parse(homePlan.at));

        // Layer controls change presentation without changing conditions or
        // hiding the Moon, planets or navigation stars.
        const starCount = document.querySelectorAll('.map-star').length;
        const planetCount = document.querySelectorAll('circle.map-target').length;
        const deepMarkers = [...document.querySelectorAll('.map-deepsky')];
        assert.ok(deepMarkers.length > 0);
        const deepIds = new Set(deepMarkers.map(m => m.closest('.map-marker').dataset.object));
        const deepLabels = () => [...document.querySelectorAll('.map-target-label')].filter(n => deepIds.has(n.textContent));
        const requestsBeforeLayers = fetches;
        assert.equal(get('map-deepsky').checked, true);
        assert.equal(get('map-deepsky-labels').checked, false);
        assert.equal(deepLabels().length, 0);
        get('map-deepsky-labels').checked = true; change('map-deepsky-labels');
        assert.ok(deepLabels().length > 0);
        get('map-deepsky-labels').checked = false; change('map-deepsky-labels');
        get('map-deepsky').checked = false; change('map-deepsky');
        assert.equal(document.querySelectorAll('.map-deepsky').length, 0);
        assert.equal(get('map-deepsky-labels').disabled, true);
        assert.equal(document.querySelectorAll('.map-star').length, starCount);
        assert.equal(document.querySelectorAll('circle.map-target').length, planetCount);
        const selectedDeep = [...deepIds][0];
        get('map-object').value = selectedDeep; change('map-object');
        assert.equal(get('map-deepsky').checked, true);
        assert.equal(get('map-deepsky-labels').checked, false);
        assert.ok([...document.querySelectorAll('.map-target-label')].some(n => n.textContent === selectedDeep));
        assert.equal(fetches, requestsBeforeLayers);
        get('map-deepsky').checked = false; change('map-deepsky');
        document.querySelector(`.map-jump[data-map-site="home"][data-map-object="${selectedDeep}"]`).click();
        await waitFor(settled);
        assert.equal(get('map-deepsky').checked, true);
        get('map-deepsky').checked = false; change('map-deepsky');

        get('map-site').value = 'dark'; change('map-site');
        await waitFor(settled);
        assert.equal(get('map-google-link').hidden, false);
        assert.equal(get('map-google-link').href, 'https://www.google.com/maps/search/?api=1&query=42.7700%2C-72.7600');
        assert.equal(get('map-pollution-link').href, 'https://www.lightpollutionmap.info/#zoom=8&lat=42.7700&lon=-72.7600');
        assert.equal(get('window-time').textContent, config.sites.dark.window.time_label);
        assert.match(get('window-heading').textContent, /darker location/);
        assert.equal(document.querySelectorAll('.map-deepsky').length, 0);
        get('map-deepsky').checked = true; change('map-deepsky');
        get('map-new').checked = true; change('map-new');
        await waitFor(() => settled() && document.querySelectorAll('.map-gain').length > 0);
        assert.ok(document.querySelectorAll('.map-star').length > 1500);
        assert.match(get('map-weather').textContent, /0%/);

        const time = get('map-clock').textContent;
        get('map-later').click(); await waitFor(settled);
        assert.notEqual(get('map-clock').textContent, time);
        assert.equal(document.querySelector('.moon-phase-picture').outerHTML, nightlyMoonPicture);
        get('map-object').value = 'Jupiter'; change('map-object');
        assert.match(get('map-detail').textContent, /Jupiter.*above the horizon/s);
        assert.match(get('map-detail').textContent, /What to expect/);
        assert.match(get('map-detail').textContent, /cloud belts.*optical aid/);
        const namedStar = [...get('map-object').querySelectorAll('optgroup[label="Named stars"] option')]
            .find(o => o.value === 'HIP11767');
        assert.ok(namedStar);
        get('map-object').value = namedStar.value; change('map-object');
        const starLink = [...get('map-detail').querySelectorAll('a')].find(a => a.textContent === 'About');
        assert.equal(starLink.href, 'https://en.wikipedia.org/wiki/Polaris');
        assert.match(get('map-detail').textContent, /point of light/);
        get('map-zoom-in').click();
        assert.notEqual(get('sky-chart').getAttribute('viewBox'), '0 0 600 600');
        get('map-rotate-left').click();
        get('map-reset').click();
        assert.equal(get('sky-chart').getAttribute('viewBox'), '0 0 600 600');
        document.querySelector('.map-jump[data-map-site="home"][data-map-object="Jupiter"]').click();
        await waitFor(settled);
        assert.equal(get('map-site').value, 'home');
        assert.equal(get('map-google-link').hidden, true);
        assert.equal(get('map-pollution-link').href, 'https://www.lightpollutionmap.info/#zoom=8&lat=42.3601&lon=-71.0589');
        assert.equal(get('map-object').value, 'Jupiter');

        mode = 'overcast'; get('map-later').click(); await waitFor(settled);
        assert.match(get('map-status').textContent, /No observing expected/);
        assert.equal(document.querySelectorAll('.map-star, .map-target').length, 0);
        assert.equal(get('map-empty').hidden, false);

        mode = 'error'; get('map-later').click(); await waitFor(settled);
        assert.equal(get('map-retry').hidden, false);
        assert.equal(document.querySelectorAll('.map-marker').length, 0);
        mode = 'normal'; get('map-retry').click(); await waitFor(settled);
        assert.equal(get('map-retry').hidden, true);
        assert.ok(document.querySelectorAll('.map-star').length > 0);
        mode = 'no-forecast'; get('map-later').click(); await waitFor(settled);
        assert.match(get('map-weather').textContent, /Assuming clear skies.*forecast unavailable/);
        assert.ok(document.querySelectorAll('.map-star').length > 0);
        assert.deepEqual(errors, []);
    } finally {
        window.close();
    }
});

test('a target with no catalog magnitude shows its sourced estimate in the map detail', async () => {
    const fixture = pageFixture
        .replaceAll('America/New_York', 'Australia/Sydney')
        .replace('lat=42.3601&lon=-71.0589', 'lat=-33.87&lon=151.21')
        .replace('name=Boston&date=2026-01-15&travel=100', 'name=Sydney&date=2026-05-15&sky=dark');
    const html = execFileSync(python, ['-c', fixture], {cwd: root, encoding: 'utf8', maxBuffer: 2e6});
    const dom = new JSDOM(html, {url: 'http://noxorbis.test/sky', runScripts: 'outside-only'});
    const {window} = dom;
    const get = id => window.document.getElementById(id);
    window.fetch = async url => {
        const {stdout} = await run(python, ['-c', api, url], {cwd: root, maxBuffer: 2e6});
        const response = JSON.parse(stdout);
        return {ok: response.status === 200, json: async () => response.body};
    };
    try {
        window.eval(readFileSync(path.join(root, 'static/sky-map.js'), 'utf8'));
        await waitFor(() => !get('sky-map').hasAttribute('aria-busy'));
        const config = JSON.parse(get('sky-map-data').textContent);
        const index = config.times.findIndex(t => Date.parse(t) === Date.parse('2026-05-15T10:00:00Z'));
        assert.ok(index >= 0);
        get('map-time').value = String(index);
        get('map-time').dispatchEvent(new window.Event('change'));
        await waitFor(() => !get('sky-map').hasAttribute('aria-busy'));
        get('map-object').value = 'NGC 4755';
        get('map-object').dispatchEvent(new window.Event('change'));
        const detail = get('map-detail');
        assert.match(detail.textContent, /Jewel Box Cluster/);
        assert.match(detail.textContent, /Approximate observing magnitude ≈4\.2/);
        assert.match(detail.textContent, /OpenNGC magnitude unavailable/);
        assert.match(detail.textContent, /Binoculars separate members/);
        const source = [...detail.querySelectorAll('a')].find(a => a.textContent === 'NASA observing guide');
        assert.ok(source.href.endsWith('/caldwell-94/'));
    } finally {
        window.close();
    }
});

test('red-light mode, list filter chips, and interactive cloud hours work cleanly', async () => {
    const html = execFileSync(python, ['-c', pageFixture], {cwd: root, encoding: 'utf8', maxBuffer: 2e6});
    const dom = new JSDOM(html, {url: 'http://noxorbis.test/sky', runScripts: 'outside-only'});
    const {window} = dom;
    const {document} = window;
    const get = id => document.getElementById(id);
    window.matchMedia = () => ({matches: true});
    window.HTMLElement.prototype.scrollIntoView = () => {};
    window.fetch = async url => {
        const {stdout} = await run(python, ['-c', api, url], {cwd: root, maxBuffer: 2e6});
        const response = JSON.parse(stdout);
        return {ok: response.status === 200, json: async () => response.body};
    };
    try {
        window.eval(readFileSync(path.join(root, 'static/app.js'), 'utf8'));
        const toggle = get('redlight-toggle');
        assert.equal(toggle.hidden, false);
        assert.equal(toggle.getAttribute('aria-pressed'), 'false');
        toggle.click();
        assert.equal(document.documentElement.dataset.theme, 'redlight');
        assert.equal(toggle.getAttribute('aria-pressed'), 'true');
        assert.equal(window.localStorage.getItem('noxorbis-theme'), 'redlight');
        toggle.click();
        assert.equal(document.documentElement.dataset.theme, undefined);
        assert.equal(toggle.getAttribute('aria-pressed'), 'false');
        assert.equal(window.localStorage.getItem('noxorbis-theme'), null);

        window.eval(readFileSync(path.join(root, 'static/observing-lists.js'), 'utf8'));
        const filterBar = get('observing-filters');
        assert.equal(filterBar.hidden, false);
        const easyChip = filterBar.querySelector('button[data-filter="easy"]');
        assert.ok(easyChip);
        easyChip.click();
        assert.equal(easyChip.getAttribute('aria-pressed'), 'true');
        const visibleRows = [...get('list-home').querySelectorAll('tbody tr')].filter(r => !r.hidden);
        assert.ok(visibleRows.length > 0);
        assert.ok(visibleRows.every(r => r.dataset.rating === 'Easy'));

        window.eval(readFileSync(path.join(root, 'static/sky-map.js'), 'utf8'));
        await waitFor(() => !get('sky-map').hasAttribute('aria-busy'));
        const cloudBtn = document.querySelectorAll('.cloud-hour[data-cloud-time]')[1];
        assert.ok(cloudBtn);
        cloudBtn.click();
        await waitFor(() => !get('sky-map').hasAttribute('aria-busy'));
        assert.equal(cloudBtn.getAttribute('aria-pressed'), 'true');
    } finally {
        window.close();
    }
});
