const {test} = require('node:test');
const assert = require('node:assert/strict');
const {project, cloudAt} = require('../static/sky-map.js');

test('the looking-up chart puts east on the left and overhead at the center', () => {
    assert.deepEqual(project(90, 180), [300, 300]);
    assert.deepEqual(project(0, 0), [300, 40]);
    assert.equal(project(0, 90)[0], 40);
    assert.equal(project(0, 270)[0], 560);
    assert.equal(project(0, 180)[1], 560);
    assert.equal(project(0, 0, 90)[0], 40);
});

test('site weather uses the same instant even across a repeated local hour', () => {
    const site = {times: ['2026-11-01T01:00:00-04:00', '2026-11-01T01:00:00-05:00'], clouds: [0, 1]};
    assert.equal(cloudAt(site, '2026-11-01T05:30:00Z'), 0.5);
    assert.equal(cloudAt(site, '2026-11-01T06:00:00Z'), 1);
    assert.equal(cloudAt(site, '2026-11-01T06:30:00Z'), null);
    assert.equal(cloudAt({...site, clouds: null}, '2026-11-01T05:30:00Z'), null);
});
