// VibeMind addition: models:listImageModels is served by the server, so a
// renderer hosted outside the Electron shell gets the image-model picker too.
import fs from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import { afterAll, describe, expect, it, vi } from 'vitest';

// WorkDir is resolved when @x/core loads, so point it at a temp dir first
// and import everything that touches core dynamically.
const workDir = await fs.mkdtemp(path.join(os.tmpdir(), 'rowboat-bild-modelle-'));
process.env.ROWBOAT_WORKDIR = workDir;

// The catalog itself asks the connected providers; here it is a fixed answer,
// so the test reaches no network.
const mocks = vi.hoisted(() => ({
  katalog: {
    providers: [
      { id: 'beispiel-anbieter', flavor: 'openai', status: 'ok' as const, models: ['bild-modell-1'] },
      { id: 'zweiter-anbieter', flavor: 'ollama', status: 'error' as const, error: 'nicht erreichbar', models: [] },
    ],
  },
}));
const getImageModelCatalog = vi.hoisted(() => vi.fn(async () => mocks.katalog));
vi.mock('@x/core/dist/models/catalog.js', async (importOriginal) => ({
  ...(await importOriginal<Record<string, unknown>>()),
  getImageModelCatalog,
}));

afterAll(async () => {
  await fs.rm(workDir, { recursive: true, force: true });
});

describe('models:listImageModels auf dem Server', () => {
  it('ist ein /rpc-Kanal', async () => {
    const { isRpcChannel } = await import('./channels.js');
    expect(isRpcChannel('models:listImageModels')).toBe(true);
  });

  it('liefert den Bild-Katalog des Kerns unveraendert', async () => {
    const { createCoreRpcHandlers } = await import('./core-deps.js');
    const handlers = createCoreRpcHandlers();
    const antwort = await handlers['models:listImageModels'](null);
    expect(antwort).toEqual(mocks.katalog);
    expect(getImageModelCatalog).toHaveBeenCalledTimes(1);
  }, 60_000);
});
