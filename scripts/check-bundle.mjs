import assert from 'node:assert/strict';
import { readFileSync, readdirSync } from 'node:fs';
import { join, posix } from 'node:path';
import { parseArgs } from 'node:util';
import { gzipSync } from 'node:zlib';

const { values } = parseArgs({ options: {
  dist: { type: 'string', default: 'dist' },
  'require-gz': { type: 'boolean' },
} });

function listFiles(dir = '') {
  return readdirSync(join(values.dist, dir), { withFileTypes: true }).flatMap(entry => {
    const file = posix.join(dir, entry.name);
    return entry.isDirectory() ? listFiles(file) : [file];
  });
}

const files = new Set(listFiles());
const read = file => readFileSync(join(values.dist, file), 'utf8');
const hash = /\.[a-f0-9]{8,}(?:\.(?:async|chunk))?\.(?:css|js)$/i;
for (const file of files) {
  if (/\.(?:css|js)$/.test(file)) assert(hash.test(file), 'Missing content hash: ' + file);
  if (values['require-gz'] && /\.(?:css|js|svg)$/.test(file)) {
    assert(files.has(file + '.gz'), 'Missing gzip sidecar: ' + file);
  }
}

const html = read('index.html');
assert(!/PaymentsWorkspace/i.test(html), 'Payment reference in index.html');
const entries = new Set();
for (const [tag] of html.matchAll(/<(?:script|link)\b[^>]*>/gi)) {
  const url = tag.match(/\b(?:src|href)=["']([^"']+)["']/i)?.[1];
  if (!url) continue;
  const file = new URL(url, 'https://bundle.invalid/').pathname.slice(1);
  if (!/\.(?:css|js)$/.test(file)) continue;
  assert(files.has(file), 'Missing HTML asset: ' + url);
  if (file.endsWith('.js')) entries.add(file);
}

function findFile(collection, pattern) {
  const matches = [...collection].filter(file => pattern.test(file));
  assert.equal(matches.length, 1, 'Expected one asset matching ' + pattern);
  return matches[0];
}

const umi = findFile(entries, /^umi\..*\.js$/);
const helper = findFile(entries, /^preload_helper\..*\.js$/);
// Umi 4 encodes f as [filename, webpack chunk ID] pairs and r as indices into f.
const manifest = read(helper).match(/\bf:(\[\[.*?\]\]),r:(\{[^}]*\})/s);
assert(manifest, 'Unsupported Umi preload manifest in ' + helper);
const assets = JSON.parse(manifest[1]);
const routes = JSON.parse(manifest[2]);
function routeFiles(path) {
  assert(routes[path]?.length, 'Missing route: ' + path);
  const resources = routes[path].map(index => assets[index][0]);
  for (const file of resources) assert(files.has(file), 'Missing route asset: ' + file);
  return resources.filter(file => file.endsWith('.js'));
}

const payments = findFile(routeFiles('/finance/payments'), /PaymentsWorkspace\..*\.js$/);
const paymentId = assets.find(([file]) => file === payments)[1];
// Webpack emits numeric startup prefetch lists even though the chunk filename
// also appears (legitimately) in its lazy-loading URL table.
for (const file of entries) {
  if (file === helper) continue;
  const source = read(file);
  for (const [, ids] of source.matchAll(/\[([\d,\s]+)\]\.map\(\w+\.E\)/g)) {
    assert(!ids.split(',').map(Number).includes(paymentId), 'Payment startup prefetch in ' + file);
  }
  assert(!/<link\b[^>]*PaymentsWorkspace/i.test(source), 'Payment resource hint in ' + file);
}
const login = routeFiles('/login');
assert(!login.includes(payments), 'Payment chunk in login manifest');

// With data, the dashboard loads the named chart renderer and its vendor chunks.
// Read their IDs from the emitted import, since chunk IDs change between builds.
function chartFiles(dashboard) {
  const chunks = new Map();
  for (const file of files) {
    if (!file.endsWith('.async.js')) continue;
    const ids = read(file).match(/\.push\(\[\[([\d,\s]+)\]/)?.[1];
    assert(ids, 'Unsupported webpack chunk: ' + file);
    for (const id of ids.split(',')) chunks.set(Number(id), file);
  }
  const renderer = findFile(files, /(?:^|\/)finance-chart-renderer\..*\.async\.js$/);
  const imports = read(dashboard).matchAll(/(?:Promise\.all\(\[([^\]]+)\]\)|(\w+\.e\(\d+\)))\.then\(/g);
  for (const [, group, single] of imports) {
    const dependencies = [...(group ?? single).matchAll(/\.e\((\d+)\)/g)]
      .map(([, id]) => chunks.get(Number(id)));
    if (dependencies.includes(renderer)) {
      assert(dependencies.every(Boolean), 'Missing chart dependency');
      return dependencies;
    }
  }
  throw new Error('Chart import missing in ' + dashboard);
}

const sizes = new Map();
function report(label, resources, budget = Infinity) {
  let total = 0;
  for (const file of new Set(resources)) {
    if (!sizes.has(file)) sizes.set(file, gzipSync(readFileSync(join(values.dist, file)), { level: 6 }).length);
    total += sizes.get(file);
  }
  console.log(label + '  ' + total + ' B (gzip-6)');
  assert(total <= budget, label + ' exceeds ' + budget + ' B');
}

const home = [...entries, ...routeFiles('/')];
const analytics = [...home, ...routeFiles('/analytics')];
const dashboard = findFile(analytics, /p__Finance__Dashboard\..*\.async\.js$/);
report(umi, [umi]);
report('/login', [...entries, ...login]);
report('/ -> /analytics', analytics);
report('/ -> /analytics (with charts)', [...analytics, ...chartFiles(dashboard)], 800 * 1024);
report('/ -> /campaigns', [...home, ...routeFiles('/campaigns')], 800 * 1024);
