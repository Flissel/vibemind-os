// Modified for VibeMind (Flissel/rowboat vibemind): new test module. Path limit
// for scoped keys, end to end: a real server over loopback with the real
// workspace handlers (and their protected-entry guard) on a temp workspace.
import fs from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import { afterAll, beforeAll, describe, expect, it } from 'vitest';
import type { RowboatServer } from './server.js';

const workDir = await fs.mkdtemp(path.join(os.tmpdir(), 'rowboat-pfad-server-'));
const outside = await fs.mkdtemp(path.join(os.tmpdir(), 'rowboat-pfad-aussen-'));
process.env.ROWBOAT_WORKDIR = workDir;

const SECRET = 'outside-content-marker';
const KEY_MARKER = 'cipher-key-content-marker';
const FILE_CHANNELS = [
  'workspace:exists', 'workspace:stat', 'workspace:readdir', 'workspace:readFile',
  'workspace:writeFile', 'workspace:mkdir', 'workspace:rename', 'workspace:copy', 'workspace:remove',
];

describe('server: scoped key with a path limit', () => {
  let server: RowboatServer;
  let base: string;
  let limited: string;
  let configLimited: string;
  let unlimited: string;
  let linkMade = false;

  beforeAll(async () => {
    await fs.mkdir(path.join(workDir, 'knowledge', 'Konzepte'), { recursive: true });
    await fs.mkdir(path.join(workDir, 'knowledge', 'Konzepte-fremd'), { recursive: true });
    await fs.mkdir(path.join(workDir, 'knowledge', 'Andere'), { recursive: true });
    await fs.mkdir(path.join(workDir, 'config'), { recursive: true });
    await fs.writeFile(path.join(workDir, 'knowledge', 'Konzepte', 'idee.md'), '# Idee\n');
    await fs.writeFile(path.join(workDir, 'knowledge', 'Konzepte-fremd', 'fremd.md'), 'fremd');
    await fs.writeFile(path.join(workDir, 'knowledge', 'Andere', 'nachbar.md'), 'nachbar');
    await fs.writeFile(path.join(workDir, 'config', 'mcp.json'), '{"mcpServers":{}}');
    await fs.writeFile(path.join(workDir, 'cipher-key'), KEY_MARKER);
    await fs.writeFile(path.join(outside, 'geheim.md'), SECRET);
    try {
      await fs.symlink(outside, path.join(workDir, 'knowledge', 'Konzepte', 'raus'), 'junction');
      linkMade = true;
    } catch {
      linkMade = false;
    }

    const { createRowboatServer } = await import('./server.js');
    const { createCoreRpcHandlers, createCoreEventSources } = await import('./core-deps.js');
    const { addScopedKey } = await import('./auth.js');
    limited = await addScopedKey(workDir, 'konzept-bote', FILE_CHANNELS, ['knowledge/Konzepte/']);
    configLimited = await addScopedKey(workDir, 'config-bote', FILE_CHANNELS, ['config/']);
    unlimited = await addScopedKey(workDir, 'alt-bote', FILE_CHANNELS);
    server = await createRowboatServer({
      workDir,
      handlers: createCoreRpcHandlers(),
      events: createCoreEventSources(),
      resolveWorkspacePath: (rel) => path.join(workDir, rel),
      serverVersion: 'test',
      port: 0,
    });
    base = `http://127.0.0.1:${server.port}`;
  }, 60_000);

  afterAll(async () => {
    await server?.close();
    await fs.rm(workDir, { recursive: true, force: true });
    await fs.rm(outside, { recursive: true, force: true });
  });

  const call = async (channel: string, body: unknown, token: string) => {
    const res = await fetch(`${base}/rpc/${channel}`, {
      method: 'POST',
      headers: { authorization: `Bearer ${token}`, 'content-type': 'application/json' },
      body: JSON.stringify(body),
    });
    const text = await res.text();
    return { status: res.status, text, json: JSON.parse(text) as Record<string, unknown> & { error?: { code?: string; message?: string } } };
  };
  const exists = (rel: string) => fs.access(path.join(workDir, rel)).then(() => true, () => false);

  it('reads and writes under the prefix', async () => {
    const read = await call('workspace:readFile', { path: 'knowledge/Konzepte/idee.md' }, limited);
    expect(read.status).toBe(200);
    expect(read.json.data).toBe('# Idee\n');

    const write = await call('workspace:writeFile', { path: 'knowledge/Konzepte/neu/notiz.md', data: 'hallo' }, limited);
    expect(write.status).toBe(200);
    expect(await fs.readFile(path.join(workDir, 'knowledge', 'Konzepte', 'neu', 'notiz.md'), 'utf8')).toBe('hallo');

    const list = await call('workspace:readdir', { path: 'knowledge/Konzepte' }, limited);
    expect(list.status).toBe(200);
  });

  it('refuses the neighbouring folder, the parent and the root (no handler runs)', async () => {
    const r = await call('workspace:readFile', { path: 'knowledge/Andere/nachbar.md' }, limited);
    expect(r.status).toBe(403);
    expect(r.text).not.toContain('nachbar');
    expect(r.json.error).toEqual({ code: 'forbidden', message: 'key not allowed for this path' });
    expect((await call('workspace:readdir', { path: 'knowledge' }, limited)).status).toBe(403);
    expect((await call('workspace:readdir', { path: '' }, limited)).status).toBe(403);
    const w = await call('workspace:writeFile', { path: 'knowledge/Andere/x.md', data: 'x' }, limited);
    expect(w.status).toBe(403);
    expect(await exists('knowledge/Andere/x.md')).toBe(false);
  });

  it('refuses .. and absolute paths', async () => {
    for (const p of ['knowledge/Konzepte/../Andere/nachbar.md', 'knowledge/Konzepte/../../cipher-key']) {
      const r = await call('workspace:readFile', { path: p }, limited);
      expect(r.status, p).toBe(403);
      expect(r.text).not.toContain(KEY_MARKER);
    }
    const abs = await call('workspace:readFile', { path: path.join(outside, 'geheim.md') }, limited);
    expect(abs.status).toBe(403);
    expect(abs.text).not.toContain(SECRET);
    const absInside = await call('workspace:readFile', { path: path.join(workDir, 'knowledge', 'Konzepte', 'idee.md') }, limited);
    expect(absInside.status).toBe(403);
  });

  it('the prefix trick Konzepte-fremd/ is refused', async () => {
    const r = await call('workspace:readFile', { path: 'knowledge/Konzepte-fremd/fremd.md' }, limited);
    expect(r.status).toBe(403);
    expect(r.text).not.toContain('fremd.md"');
  });

  it('a protected entry under the prefix stays protected', async () => {
    const read = await call('workspace:readFile', { path: 'config/mcp.json' }, configLimited);
    expect(read.status).not.toBe(200);
    expect(read.json.error?.message).toMatch(/protected workspace entries/);
    const write = await call('workspace:writeFile', { path: 'config/mcp.json', data: '{}' }, configLimited);
    expect(write.status).not.toBe(200);
    expect(await fs.readFile(path.join(workDir, 'config', 'mcp.json'), 'utf8')).toBe('{"mcpServers":{}}');
  });

  it('a link inside the prefix that points outside is refused', async (ctx) => {
    if (!linkMade) {
      ctx.skip();
      return;
    }
    const r = await call('workspace:readFile', { path: 'knowledge/Konzepte/raus/geheim.md' }, limited);
    expect(r.status).toBe(403);
    expect(r.text).not.toContain(SECRET);
    const w = await call('workspace:writeFile', { path: 'knowledge/Konzepte/raus/neu.md', data: 'x' }, limited);
    expect(w.status).toBe(403);
    expect(await fs.access(path.join(outside, 'neu.md')).then(() => true, () => false)).toBe(false);
    const rm = await call('workspace:remove', { path: 'knowledge/Konzepte/raus/geheim.md', opts: { trash: false } }, limited);
    expect(rm.status).toBe(403);
    expect(await fs.readFile(path.join(outside, 'geheim.md'), 'utf8')).toBe(SECRET);
  });

  it('rename and copy with one side outside are refused; both inside works', async () => {
    const out1 = await call('workspace:copy', { from: 'knowledge/Andere/nachbar.md', to: 'knowledge/Konzepte/kopie.md' }, limited);
    expect(out1.status).toBe(403);
    expect(await exists('knowledge/Konzepte/kopie.md')).toBe(false);
    const out2 = await call('workspace:copy', { from: 'knowledge/Konzepte/idee.md', to: 'knowledge/Andere/kopie.md', overwrite: true }, limited);
    expect(out2.status).toBe(403);
    expect(await exists('knowledge/Andere/kopie.md')).toBe(false);
    const out3 = await call('workspace:rename', { from: 'knowledge/Konzepte/idee.md', to: 'knowledge/Andere/idee.md' }, limited);
    expect(out3.status).toBe(403);
    expect(await exists('knowledge/Konzepte/idee.md')).toBe(true);
    const out4 = await call('workspace:rename', { from: 'knowledge/Andere/nachbar.md', to: 'knowledge/Konzepte/nachbar.md' }, limited);
    expect(out4.status).toBe(403);
    expect(await exists('knowledge/Andere/nachbar.md')).toBe(true);

    const inside = await call('workspace:copy', { from: 'knowledge/Konzepte/idee.md', to: 'knowledge/Konzepte/idee-kopie.md', overwrite: true }, limited);
    expect(inside.status).toBe(200);
    expect(await exists('knowledge/Konzepte/idee-kopie.md')).toBe(true);
    const moved = await call('workspace:rename', { from: 'knowledge/Konzepte/idee-kopie.md', to: 'knowledge/Konzepte/idee-zwei.md' }, limited);
    expect(moved.status).toBe(200);
    expect(await exists('knowledge/Konzepte/idee-zwei.md')).toBe(true);
  });

  it('remove is checked too', async () => {
    const r = await call('workspace:remove', { path: 'knowledge/Andere/nachbar.md', opts: { trash: false } }, limited);
    expect(r.status).toBe(403);
    expect(await exists('knowledge/Andere/nachbar.md')).toBe(true);
    const own = await call('workspace:remove', { path: 'knowledge/Konzepte/idee-zwei.md', opts: { trash: false } }, limited);
    expect(own.status).toBe(200);
    expect(await exists('knowledge/Konzepte/idee-zwei.md')).toBe(false);
  });

  it('a key without a list behaves as before', async () => {
    const r = await call('workspace:readFile', { path: 'knowledge/Andere/nachbar.md' }, unlimited);
    expect(r.status).toBe(200);
    expect(r.json.data).toBe('nachbar');
    const root = await call('workspace:readdir', { path: '' }, unlimited);
    expect(root.status).toBe(200);
    const prot = await call('workspace:readFile', { path: 'cipher-key' }, unlimited);
    expect(prot.status).not.toBe(200);
    expect(prot.text).not.toContain(KEY_MARKER);
  });

  it('the owner key is not limited', async () => {
    const r = await call('workspace:readFile', { path: 'knowledge/Andere/nachbar.md' }, server.key);
    expect(r.status).toBe(200);
  });
});
