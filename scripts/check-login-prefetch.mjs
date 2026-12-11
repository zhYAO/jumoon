import assert from 'node:assert/strict';
import { readFileSync, readdirSync } from 'node:fs';
import { createServer } from 'node:http';
import { createRequire } from 'node:module';
import { extname, resolve } from 'node:path';
import { chartFiles } from './chart-files.mjs';

const { chromium } = createRequire(import.meta.url)('playwright');
const root = resolve(process.argv[2] ?? 'dist');
const files = readdirSync(root);
const read = file => readFileSync(resolve(root, file), 'utf8');
const dashboard = files.find(file => /Dashboard\..*\.async\.js$/.test(file));
assert(dashboard, 'Missing dashboard');
const forbidden = chartFiles(dashboard, files, read);
const js = [];
const types = { '.html': 'text/html', '.js': 'application/javascript', '.css': 'text/css',
  '.png': 'image/png', '.webp': 'image/webp', '.svg': 'image/svg+xml' };
const server = createServer((req, res) => {
  const path = new URL(req.url, 'http://localhost').pathname;
  if (path.startsWith('/admin-api/')) {
    res.writeHead(401, { 'Content-Type': 'application/json' }).end('{"code":401,"data":null}');
    return;
  }
  const file = path === '/login' ? 'index.html' : path.slice(1);
  if (!/^[\w./-]+$/.test(file) || file.split('/').some(part => !part || part === '..')) {
    res.writeHead(400).end();
    return;
  }
  try {
    const body = readFileSync(resolve(root, file));
    if (file.endsWith('.js')) js.push({ file, bytes: body.length });
    res.writeHead(200, { 'Content-Type': types[extname(file)] ?? 'application/octet-stream' }).end(body);
  } catch {
    res.writeHead(404).end();
  }
});
await new Promise((done, reject) => server.once('error', reject).listen(0, '127.0.0.1', done));
let browser;
try {
  browser = await chromium.launch();
  const page = await browser.newPage();
  const requested = [];
  page.on('request', req => requested.push(new URL(req.url()).pathname.slice(1)));
  await page.goto('http://127.0.0.1:' + server.address().port + '/login', { waitUntil: 'networkidle' });
  await page.locator('form input[type=password]').waitFor({ state: 'visible' });
  await page.waitForLoadState('networkidle');
  console.log('Login JS requests:', js.length, 'uncompressed bytes:', js.reduce((n, item) => n + item.bytes, 0));
  assert(js.length > 0);
  for (const file of requested) {
    assert(!/PaymentsWorkspace|finance-chart-renderer|echarts/i.test(file) && !forbidden.includes(file),
      'Forbidden login request: ' + file);
  }
} finally {
  try { await browser?.close(); } finally { server.close(); }
}
