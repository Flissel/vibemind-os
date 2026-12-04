// VibeMind addition: the channel manifest a host outside the Electron shell
// (VibeMind) reads to know which renderer channels the server serves.
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { describe, expect, it } from 'vitest';
import { ipc } from '@x/shared';
import { buildKanalManifest } from './kanal-manifest.js';

const manifest = buildKanalManifest();
const manifestDatei = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '../../../kanal-manifest.json');

describe('Kanal-Manifest', () => {
  it('jede Liste ist sortiert und ohne Doppelte', () => {
    for (const liste of [manifest.invoke, manifest.push, manifest.server, manifest.serverPush]) {
      expect(liste.length).toBeGreaterThan(0);
      expect(new Set(liste).size).toBe(liste.length);
      expect(liste).toEqual([...liste].sort());
    }
  });

  it('invoke und push teilen keinen Kanal und decken zusammen alle Kanaele ab', () => {
    const push = new Set(manifest.push);
    expect(manifest.invoke.filter((c) => push.has(c))).toEqual([]);
    expect([...manifest.invoke, ...manifest.push].sort()).toEqual(Object.keys(ipc.ipcSchemas).sort());
  });

  it('server ist Teil von invoke, serverPush Teil von push', () => {
    const invoke = new Set(manifest.invoke);
    const push = new Set(manifest.push);
    expect(manifest.server.filter((c) => !invoke.has(c))).toEqual([]);
    expect(manifest.serverPush.filter((c) => !push.has(c))).toEqual([]);
  });

  it('turns:subscribe/unsubscribe laufen ueber WS, nicht ueber /rpc', () => {
    expect(manifest.invoke).toContain('turns:subscribe');
    expect(manifest.server).not.toContain('turns:subscribe');
    expect(manifest.server).not.toContain('turns:unsubscribe');
  });

  it('der Server bedient die Bildmodell-Liste', () => {
    expect(manifest.server).toContain('models:listImageModels');
  });

  it('die eingecheckte kanal-manifest.json ist aktuell (sonst: pnpm --filter @x/server kanal-manifest)', () => {
    const datei = JSON.parse(fs.readFileSync(manifestDatei, 'utf8'));
    expect(datei).toEqual(manifest);
  });
});
