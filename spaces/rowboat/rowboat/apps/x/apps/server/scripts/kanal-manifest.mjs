/**
 * VibeMind addition: writes the channel manifest (src/kanal-manifest.ts) as JSON.
 *
 * Usage:  npm run build (workspace deps first) → npm run kanal-manifest
 * Output: apps/x/kanal-manifest.json, or stdout with `node scripts/kanal-manifest.mjs -`
 */

import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { buildKanalManifest } from '../dist/kanal-manifest.js';

const here = path.dirname(fileURLToPath(import.meta.url));
const ziel = process.argv[2] ?? path.join(here, '..', '..', '..', 'kanal-manifest.json');
const json = `${JSON.stringify(buildKanalManifest(), null, 2)}\n`;

if (ziel === '-') {
  process.stdout.write(json);
} else {
  fs.writeFileSync(ziel, json);
  console.log(`kanal-manifest written to ${ziel}`);
}
