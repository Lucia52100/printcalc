const test = require('node:test');
const assert = require('node:assert/strict');
const P = require('../src/calc.js');

function near(actual, expected, epsilon = 1e-9) {
  assert.ok(Math.abs(actual - expected) <= epsilon, `${actual} ≉ ${expected}`);
}

test('defaults are immutable and describe a 5× → 8×, f/8 → f/11 enlargement', () => {
  assert.ok(Object.isFrozen(P.DEFAULTS));
  assert.ok(Object.isFrozen(P.DEFAULTS.enlarge));
  const r = P.calculateEnlarge(P.DEFAULTS.enlarge);
  assert.equal(r.ok, true);
  assert.equal(r.oldTime, 12);
  assert.equal(r.totalTime, undefined);
  near(r.magnificationFactor, 2.25);
  near(r.apertureFactor, 1.890625);
  near(r.totalFactor, 4.25390625);
  near(r.resultTime, 51.046875);
  near(r.stopsDelta, Math.log2(4.25390625));
});

test('enlargement uses (m+1), not m alone', () => {
  const r = P.calculateEnlarge({
    oldTime: 10, oldMag: 5, newMag: 8, oldAperture: 8, newAperture: 8,
  });
  near(r.magnificationFactor, 2.25);
  assert.notEqual(r.magnificationFactor, Math.pow(8 / 5, 2));
  near(r.resultTime, 22.5);
});

test('identical enlargement settings preserve exposure time', () => {
  const r = P.calculateEnlarge({
    oldTime: '8.5', oldMag: '6', newMag: '6', oldAperture: '11', newAperture: '11',
  });
  near(r.totalFactor, 1);
  near(r.resultTime, 8.5);
  near(r.stopsDelta, 0);
});

test('halving magnification makes the exposure shorter', () => {
  const r = P.calculateEnlarge({
    oldTime: 20, oldMag: 8, newMag: 3, oldAperture: 8, newAperture: 8,
  });
  near(r.magnificationFactor, Math.pow(4 / 9, 2));
  near(r.resultTime, 20 * 16 / 81);
  assert.ok(r.resultTime < 20);
});

test('stopping down increases exposure by the square of the f-number ratio', () => {
  const r = P.calculateEnlarge({
    oldTime: 5, oldMag: 4, newMag: 4, oldAperture: 5.6, newAperture: 11,
  });
  near(r.apertureFactor, Math.pow(11 / 5.6, 2));
  near(r.resultTime, 5 * Math.pow(11 / 5.6, 2));
});

test('opening the aperture and reducing magnification both reduce time', () => {
  const r = P.calculateEnlarge({
    oldTime: 40, oldMag: 8, newMag: 4, oldAperture: 16, newAperture: 8,
  });
  assert.ok(r.magnificationFactor < 1);
  assert.ok(r.apertureFactor < 1);
  assert.ok(r.stopsDelta < 0);
  assert.ok(r.resultTime < 40);
});

test('enlargement accepts each inclusive range boundary', () => {
  for (const [key, value] of [['oldTime', 0.1], ['oldTime', 7200], ['newMag', 0.1], ['newAperture', 128]]) {
    const r = P.calculateEnlarge({ ...P.DEFAULTS.enlarge, [key]: value });
    assert.equal(r.ok, true, `${key}=${value}`);
  }
});

test('enlargement rejects every malformed or out-of-range field', () => {
  for (const [key, value] of [
    ['oldTime', '0'], ['oldTime', '-1'], ['oldTime', 'many'], ['oldTime', ''],
    ['oldMag', '0'], ['oldMag', '40.1'], ['newMag', '0.09'],
    ['oldAperture', '0.69'], ['newAperture', '129'], ['newMag', '1e2'],
  ]) {
    const r = P.calculateEnlarge({ ...P.DEFAULTS.enlarge, [key]: value });
    assert.equal(r.ok, false, `${key}=${value}`);
    assert.equal(r.errors[0].field, key);
    assert.match(r.errors[0].message, /。$/);
  }
});

test('local burn adds 2^stops minus one times the base exposure', () => {
  const r = P.calculateLocal({ method: 'burn', baseTime: 12, stops: 1 });
  assert.equal(r.ok, true);
  assert.equal(r.method, 'burn');
  near(r.extraTime, 12);
  near(r.totalTime, 24);
  near(r.localExposure, 24);
  near(r.retainedFraction, 0.5);
});

test('fractional burn returns the true added time', () => {
  const r = P.calculateLocal({ method: 'burn', baseTime: 10, stops: 0.5 });
  near(r.factor, Math.sqrt(2));
  near(r.extraTime, 10 * (Math.sqrt(2) - 1));
  near(r.totalTime, 10 * Math.sqrt(2));
});

test('local dodge masks a fraction of the original base exposure', () => {
  const r = P.calculateLocal({ method: 'dodge', baseTime: 12, stops: 1 });
  near(r.dodgeTime, 6);
  near(r.localExposure, 6);
  near(r.totalTime, 12);
});

test('two-stop dodge leaves one quarter of the exposure', () => {
  const r = P.calculateLocal({ method: 'dodge', baseTime: 30, stops: 2 });
  near(r.localExposure, 7.5);
  near(r.dodgeTime, 22.5);
  near(r.totalTime, 30);
});

test('local adjustment boundary values parse correctly', () => {
  const burn = P.calculateLocal({ method: 'burn', baseTime: '0.1', stops: '5' });
  assert.equal(burn.ok, true);
  near(burn.factor, 32);
  near(burn.extraTime, 3.1);
  const dodge = P.calculateLocal({ method: 'dodge', baseTime: '7200', stops: '0.1' });
  assert.equal(dodge.ok, true);
  near(dodge.localExposure, 7200 * Math.pow(2, -0.1));
});

test('local adjustment rejects bad times, stops, and method', () => {
  for (const changes of [
    { baseTime: 0 }, { baseTime: '7200.1' }, { baseTime: 'abc' },
    { stops: 0 }, { stops: 5.01 }, { stops: '' }, { method: 'flash' },
  ]) {
    const r = P.calculateLocal({ ...P.DEFAULTS.local, ...changes });
    assert.equal(r.ok, false, JSON.stringify(changes));
  }
});

test('default test strip spans three stops in seven equal log steps', () => {
  const r = P.calculateStrip(P.DEFAULTS.strip);
  assert.equal(r.ok, true);
  near(r.spanStops, 3);
  near(r.stepStops, 0.5);
  const expected = [4, Math.pow(2, 2.5), 8, Math.pow(2, 3.5), 16, Math.pow(2, 4.5), 32];
  r.rows.forEach((row, index) => {
    assert.equal(row.number, index + 1);
    near(row.exposure, expected[index]);
    near(row.revealAt, index === r.rows.length - 1 ? 0 : 32 - expected[index]);
  });
  near(r.rows[1].stepFromPrevious, Math.pow(2, 2.5) - 4);
});

test('unequal endpoint ratios produce geometric intermediate exposures', () => {
  const r = P.calculateStrip({ shortest: 6, longest: 24, strips: 5 });
  near(r.spanStops, 2);
  near(r.stepStops, 0.5);
  near(r.rows[2].exposure, 12);
  near(r.rows[2].revealAt, 12);
  for (let i = 1; i < r.rows.length; i += 1) {
    near(r.rows[i].exposure / r.rows[i - 1].exposure, Math.pow(2, 0.5));
  }
});

test('two strips are just the chosen endpoints', () => {
  const r = P.calculateStrip({ shortest: 2, longest: 16, strips: 2 });
  assert.deepEqual(r.rows.map((row) => row.exposure), [2, 16]);
  near(r.rows[0].revealAt, 14);
  near(r.rows[1].revealAt, 0);
  near(r.stepStops, 3);
});

test('twelve strips stay strictly increasing and end at both inputs', () => {
  const r = P.calculateStrip({ shortest: 0.5, longest: 64, strips: 12 });
  assert.equal(r.rows.length, 12);
  assert.equal(r.rows[0].exposure, 0.5);
  assert.equal(r.rows[11].exposure, 64);
  for (let i = 1; i < r.rows.length; i += 1) {
    assert.ok(r.rows[i].exposure > r.rows[i - 1].exposure);
    assert.ok(r.rows[i].revealAt < r.rows[i - 1].revealAt);
  }
});

test('test strip rejects equal, descending, malformed, and fractional counts', () => {
  for (const [changes, field] of [
    [{ longest: 4 }, 'longest'], [{ longest: 3 }, 'longest'], [{ longest: 'NaNs' }, 'longest'],
    [{ shortest: 0 }, 'shortest'], [{ shortest: '3601' }, 'shortest'], [{ longest: 7201 }, 'longest'],
    [{ strips: '1' }, 'strips'], [{ strips: '13' }, 'strips'], [{ strips: '3.5' }, 'strips'],
  ]) {
    const r = P.calculateStrip({ ...P.DEFAULTS.strip, ...changes });
    assert.equal(r.ok, false, JSON.stringify(changes));
    assert.ok(r.errors.some((issue) => issue.field === field), field);
  }
});

test('parser does not silently accept empty strings, whitespace junk, or exponents', () => {
  for (const value of ['', ' ', '3s', '0x10', 'Infinity', '1e2', '-2', '+2', null, undefined, {}]) {
    assert.equal(P.parseNumber(value), null, String(value));
  }
  assert.equal(P.parseNumber(' .25 '), 0.25);
});
