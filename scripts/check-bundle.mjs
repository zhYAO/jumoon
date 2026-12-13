import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { runInNewContext } from 'node:vm';
import { gzipSync } from 'node:zlib';

const read = (path) => readFileSync(new URL('../dist/' + path.replace(/^\//, ''), import.meta.url));
const entry = [...read('index.html').toString().matchAll(/<script\b[^>]*\bsrc="([^"]+)"/g)].map(m => m[1]);
const helper = entry.find(path => path.includes('preload_helper'));
assert(helper && entry.length > 1, 'Missing Umi entry or preload manifest');

// Follow the generated preload map. The entry and dashboard share chunks.
const scripts = new Set(entry);
for (const pathname of ['/', '/analytics']) {
  const loaded = [];
  const document = {
    createElement: () => ({ setAttribute() {} }),
    head: { appendChild: node => { if (node.src) loaded.push(node.src); } },
  };
  runInNewContext(read(helper).toString(), { location: { pathname }, document }, { timeout: 1000 });
  assert(loaded.length, 'No preload scripts for ' + pathname);
  loaded.forEach(src => scripts.add(src));
}
const bytes = [...scripts].reduce((sum, path) => sum + gzipSync(read(path), { level: 6 }).length, 0);
console.log('Entry + analytics JS (gzip-6)', bytes, 'bytes');
assert(bytes <= 800 * 1024, 'Entry + analytics JS exceeds 800 KiB');
