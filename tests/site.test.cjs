'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');

const root = path.resolve(__dirname, '..');
const read = (relative) => fs.readFileSync(path.join(root, relative), 'utf8');
const index = read('index.html');
const guide = read('docs/GUIDE.html');
const app = read('src/app.js');
const sw = read('sw.js');

test('strict CSP keeps PrintCalc self-contained', () => {
  const policy = index.match(/http-equiv="Content-Security-Policy" content="([^"]+)"/i)?.[1];
  assert.ok(policy, 'CSP meta tag present');
  for (const directive of ["default-src 'self'", "script-src 'self'", "style-src 'self'", "connect-src 'none'", "object-src 'none'", "base-uri 'none'", "form-action 'none'"]) {
    assert.ok(policy.includes(directive), `missing CSP directive: ${directive}`);
  }
  assert.doesNotMatch(policy, /unsafe-inline|unsafe-eval/i);
  const scriptTags = [...index.matchAll(/<script\b([^>]*)>([\s\S]*?)<\/script>/gi)];
  assert.equal(scriptTags.length, 2);
  for (const [, attrs, body] of scriptTags) {
    assert.match(attrs, /\bsrc="(src\/calc\.js|src\/app\.js)"/);
    assert.equal(body.trim(), '', 'application scripts are external, never inline');
  }
  assert.doesNotMatch(index, /<link[^>]+rel=["']stylesheet["'][^>]+href=["']https?:/i);
  assert.doesNotMatch(index, /<(?:img|iframe|audio|video|source)\b[^>]+(?:src|srcset)=["']https?:/i);
});

test('all local assets exist and the guide is script-free', () => {
  for (const [, ref] of index.matchAll(/\b(?:src|href)="([^"]+)"/g)) {
    if (/^(?:https?:|#|mailto:)/.test(ref)) continue;
    assert.ok(fs.existsSync(path.join(root, ref)), `missing index asset: ${ref}`);
  }
  assert.match(guide, /Content-Security-Policy/);
  assert.match(guide, /script-src 'none'/);
  assert.doesNotMatch(guide, /<script\b/i);
  assert.equal((guide.match(/class="chapter"/g) || []).length, 6, 'offline guide has six chapters');
  for (const [, ref] of guide.matchAll(/\b(?:src|href)="([^"]+)"/g)) {
    if (/^(?:https?:|#|mailto:)/.test(ref)) continue;
    assert.ok(fs.existsSync(path.join(root, 'docs', ref)), `missing guide asset: ${ref}`);
  }
});

test('calculator module is pure and app code contains no network APIs', () => {
  const calc = read('src/calc.js');
  const calcCode = calc.replace(/\/\*[\s\S]*?\*\//g, '').replace(/^\s*\/\/.*$/gm, '');
  assert.doesNotMatch(calcCode, /\bfetch\s*\(|XMLHttpRequest|WebSocket|sendBeacon|\blocalStorage\b|\bdocument\b|\bwindow\b/);
  assert.doesNotMatch(app, /\bfetch\s*\(|XMLHttpRequest|WebSocket|sendBeacon|navigator\.geolocation|indexedDB|eval\s*\(|new Function/);
  assert.doesNotMatch(index, /<script[^>]+src=["']https?:|<link[^>]+href=["']https?:[^>]+stylesheet/i);
});

test('PWA manifest, icons and offline shell are complete and same-origin', () => {
  const manifest = JSON.parse(read('manifest.webmanifest'));
  assert.equal(manifest.name, '印相尺 PrintCalc · 暗房曝光计算工具');
  assert.equal(manifest.short_name, '印相尺');
  assert.equal(manifest.start_url, './');
  assert.equal(manifest.scope, './');
  assert.equal(manifest.display, 'standalone');
  for (const icon of manifest.icons) {
    assert.ok(!/^https?:/i.test(icon.src));
    assert.ok(fs.existsSync(path.join(root, icon.src)), `missing manifest icon: ${icon.src}`);
  }
  assert.match(sw, /const CACHE = 'printcalc-static-v1\.1\.0(?:-r\d+)?'/);
  const core = [...sw.matchAll(/^\s*'([^']+)',$/gm)].map((match) => match[1]);
  assert.equal(core.length, 13, 'core cache list present');
  for (const ref of core) {
    assert.ok(fs.existsSync(ref === './' ? path.join(root, 'index.html') : path.join(root, ref)), `missing SW precache entry: ${ref}`);
  }
  assert.match(sw, /url\.origin !== self\.location\.origin/);
});

test('delivery files are present and no unfinished placeholders remain', () => {
  for (const file of ['README.md', 'LICENSE', 'CHANGELOG.md', 'docs/GUIDE.html', 'assets/favicon.svg', 'assets/icon-192.png', 'assets/icon-512.png', 'assets/apple-touch-icon.png']) {
    assert.ok(fs.statSync(path.join(root, file)).size > 0, `${file} is not empty`);
  }
  for (const file of ['index.html', 'src/app.js', 'src/calc.js', 'styles.css', 'docs/GUIDE.html']) {
    assert.doesNotMatch(read(file), /TODO|coming soon|待上线|施工中/, `unfinished placeholder in ${file}`);
  }
  assert.match(read('src/app.js'), /printcalc:workspace:v1/, 'documented localStorage key is used');
});
