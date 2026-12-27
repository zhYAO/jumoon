import { readdirSync, readFileSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';
import { gzipSync } from 'node:zlib';

// Keep the original files for clients that do not accept gzip and for range requests.
function compress(directory) {
  for (const entry of readdirSync(directory, { withFileTypes: true })) {
    const path = join(directory, entry.name);
    if (entry.isDirectory()) compress(path);
    else if (entry.isFile() && /\.(js|css|svg)$/.test(path)) {
      writeFileSync(path + '.gz', gzipSync(readFileSync(path), { level: 6 }));
    }
  }
}

compress('dist');
