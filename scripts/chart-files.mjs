import assert from 'node:assert/strict';

// With data, the dashboard loads the named chart renderer and its vendor chunks.
// Read their IDs from the emitted import, since chunk IDs change between builds.
export function chartFiles(dashboard, files, read) {
  const chunks = new Map();
  for (const file of files) {
    if (!file.endsWith('.async.js')) continue;
    const ids = read(file).match(/\.push\(\[\[([\d,\s]+)\]/)?.[1];
    assert(ids, 'Unsupported webpack chunk: ' + file);
    for (const id of ids.split(',')) chunks.set(Number(id), file);
  }
  const renderers = [...files].filter(file => /(?:^|\/)finance-chart-renderer\..*\.async\.js$/.test(file));
  assert.equal(renderers.length, 1, 'Expected one named chart renderer');
  const [renderer] = renderers;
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
