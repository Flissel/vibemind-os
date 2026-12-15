// Modified for VibeMind (Flissel/rowboat vibemind): new test module. Path limit
// for scoped keys on Linux: exact letter case, real symlinks (file and folder),
// hard links and names that only Windows rewrites. Runs only on Linux; the
// general cases live in path-scope.test.ts and path-scope-server.test.ts.
import fs from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import { afterAll, beforeAll, describe, expect, it } from 'vitest';
import { pathScopeRefusal } from './path-scope.js';

const onLinux = process.platform === 'linux';
const PREFIX = 'knowledge/Konzepte/';

async function tmpDir(tag: string): Promise<string> {
  return fs.mkdtemp(path.join(os.tmpdir(), `rowboat-pfad-linux-${tag}-`));
}

describe.runIf(onLinux)('pathScopeRefusal on Linux', () => {
  let root: string;
  let outside: string;
  const prefixes = [PREFIX];
  const refused = (channel: string, args: unknown, r = root, p: readonly string[] = prefixes) =>
    pathScopeRefusal(channel, args, p, r);
  const k = (...parts: string[]) => path.join(root, 'knowledge', 'Konzepte', ...parts);

  beforeAll(async () => {
    root = await tmpDir('root');
    outside = await tmpDir('aussen');
    await fs.mkdir(k('Unterordner'), { recursive: true });
    await fs.mkdir(path.join(root, 'knowledge', 'konzepte'), { recursive: true });
    await fs.mkdir(path.join(root, 'knowledge', 'Andere'), { recursive: true });
    await fs.mkdir(path.join(root, 'knowledge', 'Konzepte-fremd'), { recursive: true });
    await fs.writeFile(k('a.md'), 'a');
    await fs.writeFile(k('x.html'), '<p>x</p>');
    await fs.writeFile(k('Unterordner', 'u.md'), 'u');
    await fs.writeFile(path.join(root, 'knowledge', 'konzepte', 'x.html'), '<p>klein</p>');
    await fs.writeFile(path.join(root, 'knowledge', 'Andere', 'nachbar.md'), 'n');
    await fs.writeFile(path.join(outside, 'geheim.md'), 'g');
  });

  afterAll(async () => {
    await fs.rm(root, { recursive: true, force: true });
    await fs.rm(outside, { recursive: true, force: true });
  });

  describe('letter case is exact', () => {
    it('knowledge/konzepte/ is refused while that folder really exists', async () => {
      for (const ch of ['workspace:readFile', 'workspace:writeFile', 'workspace:remove']) {
        expect(await refused(ch, { path: 'knowledge/konzepte/x.html', data: '' }), ch).not.toBeNull();
      }
      expect(await refused('workspace:readdir', { path: 'knowledge/konzepte' })).not.toBeNull();
      expect(await refused('workspace:mkdir', { path: 'knowledge/konzepte/neu' })).not.toBeNull();
    });

    it('knowledge/konzepte/ is refused when no such folder exists', async () => {
      const r = await tmpDir('ohne-klein');
      await fs.mkdir(path.join(r, 'knowledge', 'Konzepte'), { recursive: true });
      await fs.writeFile(path.join(r, 'knowledge', 'Konzepte', 'x.html'), 'x');
      expect(await refused('workspace:readFile', { path: 'knowledge/konzepte/x.html' }, r)).not.toBeNull();
      expect(await refused('workspace:writeFile', { path: 'knowledge/konzepte/x.html', data: '' }, r)).not.toBeNull();
      expect(await refused('workspace:mkdir', { path: 'knowledge/konzepte' }, r)).not.toBeNull();
      expect(await refused('workspace:readFile', { path: 'knowledge/Konzepte/x.html' }, r)).toBeNull();
      await fs.rm(r, { recursive: true, force: true });
    });

    it('other case variants of every segment are refused', async () => {
      for (const p of ['knowledge/KONZEPTE/x.html', 'Knowledge/Konzepte/x.html', 'KNOWLEDGE/konzepte/x.html']) {
        expect(await refused('workspace:readFile', { path: p }), p).not.toBeNull();
      }
    });

    it('knowledge/Konzepte/x.html is allowed, existing or not', async () => {
      expect(await refused('workspace:readFile', { path: 'knowledge/Konzepte/x.html' })).toBeNull();
      expect(await refused('workspace:writeFile', { path: 'knowledge/Konzepte/neu.html', data: '' })).toBeNull();
    });

    it('a prefix folder that is a link to the lower-case twin grants nothing', async () => {
      const r = await tmpDir('zwilling');
      await fs.mkdir(path.join(r, 'knowledge', 'konzepte'), { recursive: true });
      await fs.writeFile(path.join(r, 'knowledge', 'konzepte', 'x.html'), 'x');
      await fs.symlink('konzepte', path.join(r, 'knowledge', 'Konzepte'));
      expect(await refused('workspace:readFile', { path: 'knowledge/Konzepte/x.html' }, r)).not.toBeNull();
      expect(await refused('workspace:writeFile', { path: 'knowledge/Konzepte/neu.html', data: '' }, r)).not.toBeNull();
      await fs.rm(r, { recursive: true, force: true });
    });

    it('a different Unicode normalization of the prefix is another folder', async () => {
      const nfc = 'knowledge/Entwürfe/';
      const nfd = 'knowledge/Entwürfe/a.md';
      expect(await refused('workspace:writeFile', { path: `${nfc}a.md`, data: '' }, root, [nfc])).toBeNull();
      expect(await refused('workspace:writeFile', { path: nfd, data: '' }, root, [nfc])).not.toBeNull();
    });
  });

  describe('real symlinks', () => {
    beforeAll(async () => {
      await fs.symlink(path.join(outside, 'geheim.md'), k('datei-raus.md'));
      await fs.symlink(outside, k('ordner-raus'));
      await fs.symlink('../Andere/nachbar.md', k('datei-nachbar.md'));
      await fs.symlink('../Andere', k('ordner-nachbar'));
      await fs.symlink('../../knowledge/Andere', k('ordner-nachbar-tief'));
      await fs.symlink(path.join(outside, 'gibt-es-nicht.md'), k('tot.md'));
      await fs.symlink('kette-2', k('kette-1'));
      await fs.symlink(path.join(outside), k('kette-2'));
      await fs.symlink('schleife-b', k('schleife-a'));
      await fs.symlink('schleife-a', k('schleife-b'));
      await fs.symlink('a.md', k('datei-drin.md'));
      await fs.symlink('Unterordner', k('ordner-drin'));
      await fs.symlink(k('Unterordner'), k('ordner-drin-abs'));
      await fs.symlink('.', k('selbst'));
    });

    it('a file symlink to outside the workspace is refused', async () => {
      expect(await refused('workspace:readFile', { path: 'knowledge/Konzepte/datei-raus.md' })).not.toBeNull();
      expect(await refused('workspace:writeFile', { path: 'knowledge/Konzepte/datei-raus.md', data: 'x' })).not.toBeNull();
      expect(await refused('workspace:stat', { path: 'knowledge/Konzepte/datei-raus.md' })).not.toBeNull();
    });

    it('a folder symlink to outside the workspace is refused, for the link and below', async () => {
      expect(await refused('workspace:readdir', { path: 'knowledge/Konzepte/ordner-raus' })).not.toBeNull();
      expect(await refused('workspace:readFile', { path: 'knowledge/Konzepte/ordner-raus/geheim.md' })).not.toBeNull();
      expect(await refused('workspace:writeFile', { path: 'knowledge/Konzepte/ordner-raus/neu/tief.md', data: 'x' })).not.toBeNull();
    });

    it('symlinks to a neighbouring folder inside the workspace are refused (relative targets)', async () => {
      expect(await refused('workspace:readFile', { path: 'knowledge/Konzepte/datei-nachbar.md' })).not.toBeNull();
      expect(await refused('workspace:readFile', { path: 'knowledge/Konzepte/ordner-nachbar/nachbar.md' })).not.toBeNull();
      expect(await refused('workspace:readFile', { path: 'knowledge/Konzepte/ordner-nachbar-tief/nachbar.md' })).not.toBeNull();
      expect(await refused('workspace:writeFile', { path: 'knowledge/Konzepte/ordner-nachbar/neu.md', data: 'x' })).not.toBeNull();
    });

    it('a dangling file symlink is refused (writing would create the target outside)', async () => {
      expect(await refused('workspace:writeFile', { path: 'knowledge/Konzepte/tot.md', data: 'x' })).not.toBeNull();
      expect(await refused('workspace:exists', { path: 'knowledge/Konzepte/tot.md' })).not.toBeNull();
    });

    it('a chain of symlinks that ends outside is refused', async () => {
      expect(await refused('workspace:readFile', { path: 'knowledge/Konzepte/kette-1/geheim.md' })).not.toBeNull();
    });

    it('a symlink loop is refused', async () => {
      expect(await refused('workspace:readFile', { path: 'knowledge/Konzepte/schleife-a' })).not.toBeNull();
      expect(await refused('workspace:writeFile', { path: 'knowledge/Konzepte/schleife-a/x.md', data: 'x' })).not.toBeNull();
    });

    it('a symlink that stays inside the prefix is allowed (file and folder, relative and absolute target)', async () => {
      expect(await refused('workspace:readFile', { path: 'knowledge/Konzepte/datei-drin.md' })).toBeNull();
      expect(await refused('workspace:writeFile', { path: 'knowledge/Konzepte/datei-drin.md', data: 'x' })).toBeNull();
      expect(await refused('workspace:readdir', { path: 'knowledge/Konzepte/ordner-drin' })).toBeNull();
      expect(await refused('workspace:readFile', { path: 'knowledge/Konzepte/ordner-drin/u.md' })).toBeNull();
      expect(await refused('workspace:writeFile', { path: 'knowledge/Konzepte/ordner-drin-abs/neu.md', data: 'x' })).toBeNull();
    });

    it('a symlink to the prefix folder itself counts as the prefix folder', async () => {
      // Listing it is fine, removing or overwriting the link is not (its real
      // path is the granted folder); what lies below it is allowed.
      expect(await refused('workspace:readdir', { path: 'knowledge/Konzepte/selbst' })).toBeNull();
      expect(await refused('workspace:remove', { path: 'knowledge/Konzepte/selbst' })).not.toBeNull();
      expect(await refused('workspace:writeFile', { path: 'knowledge/Konzepte/selbst', data: '' })).not.toBeNull();
      expect(await refused('workspace:readFile', { path: 'knowledge/Konzepte/selbst/a.md' })).toBeNull();
    });

    it('rename and copy with the target side through a symlink to outside are refused', async () => {
      for (const ch of ['workspace:rename', 'workspace:copy']) {
        expect(await refused(ch, { from: 'knowledge/Konzepte/a.md', to: 'knowledge/Konzepte/ordner-raus/a.md' }), ch).not.toBeNull();
        expect(await refused(ch, { from: 'knowledge/Konzepte/a.md', to: 'knowledge/Konzepte/ordner-nachbar/a.md' }), ch).not.toBeNull();
      }
    });
  });

  describe('hard links', () => {
    it('a file under the prefix with a second link outside the workspace is refused', async () => {
      const original = k('hart-original.md');
      await fs.writeFile(original, 'h');
      await fs.link(original, path.join(outside, 'hart-zweitname.md'));
      for (const ch of ['workspace:readFile', 'workspace:writeFile', 'workspace:stat', 'workspace:remove']) {
        expect(await refused(ch, { path: 'knowledge/Konzepte/hart-original.md', data: 'x' }), ch).not.toBeNull();
      }
      expect(await refused('workspace:copy', { from: 'knowledge/Konzepte/hart-original.md', to: 'knowledge/Konzepte/k.md' })).not.toBeNull();
      // Once the second name is gone, the file is an ordinary one again.
      await fs.rm(path.join(outside, 'hart-zweitname.md'));
      expect(await refused('workspace:readFile', { path: 'knowledge/Konzepte/hart-original.md' })).toBeNull();
    });

    it('a file outside with a second link under the prefix is refused', async () => {
      await fs.link(path.join(outside, 'geheim.md'), k('hart-geheim.md'));
      expect(await refused('workspace:readFile', { path: 'knowledge/Konzepte/hart-geheim.md' })).not.toBeNull();
      expect(await refused('workspace:writeFile', { path: 'knowledge/Konzepte/hart-geheim.md', data: 'x' })).not.toBeNull();
    });

    it('a hard link to a neighbouring workspace file is refused', async () => {
      await fs.link(path.join(root, 'knowledge', 'Andere', 'nachbar.md'), k('hart-nachbar.md'));
      expect(await refused('workspace:readFile', { path: 'knowledge/Konzepte/hart-nachbar.md' })).not.toBeNull();
    });

    it('two names both under the prefix are refused as well (no way to tell them apart)', async () => {
      await fs.writeFile(k('zwei-a.md'), 'z');
      await fs.link(k('zwei-a.md'), k('zwei-b.md'));
      expect(await refused('workspace:readFile', { path: 'knowledge/Konzepte/zwei-a.md' })).not.toBeNull();
      expect(await refused('workspace:readFile', { path: 'knowledge/Konzepte/zwei-b.md' })).not.toBeNull();
    });

    it('a symlink inside the prefix to a hard-linked file is refused', async () => {
      await fs.writeFile(k('ziel-hart.md'), 'z');
      await fs.link(k('ziel-hart.md'), path.join(outside, 'ziel-hart-zwei.md'));
      await fs.symlink('ziel-hart.md', k('weich-auf-hart.md'));
      expect(await refused('workspace:readFile', { path: 'knowledge/Konzepte/weich-auf-hart.md' })).not.toBeNull();
    });
  });

  describe('lexical cases on Linux', () => {
    it('.. in any form and absolute paths are refused', async () => {
      for (const p of [
        'knowledge/Konzepte/../Andere/nachbar.md',
        'knowledge/Konzepte/../../etc',
        'knowledge/Konzepte/..',
        '../knowledge/Konzepte/a.md',
        k('a.md'),
        '/etc/passwd',
        '//etc/passwd',
      ]) {
        expect(await refused('workspace:readFile', { path: p }), p).not.toBeNull();
      }
    });

    it('the folder boundary holds: Konzepte-fremd/ and Konzepte* names are outside', async () => {
      expect(await refused('workspace:readFile', { path: 'knowledge/Konzepte-fremd/b.md' })).not.toBeNull();
      expect(await refused('workspace:writeFile', { path: 'knowledge/Konzepte-fremd/neu.md', data: '' })).not.toBeNull();
      expect(await refused('workspace:writeFile', { path: 'knowledge/Konzepte.md', data: '' })).not.toBeNull();
      expect(await refused('workspace:readdir', { path: 'knowledge/Konzepte-fremd' })).not.toBeNull();
    });

    it('a backslash is a plain name character on Linux, not a separator', async () => {
      // Outside: one file name "Konzepte\a.md" in knowledge/, or "knowledge\Konzepte" in the root.
      expect(await refused('workspace:writeFile', { path: 'knowledge/Konzepte\\a.md', data: '' })).not.toBeNull();
      expect(await refused('workspace:writeFile', { path: 'knowledge\\Konzepte\\a.md', data: '' })).not.toBeNull();
      // Inside: a file whose name contains a backslash, below the prefix.
      expect(await refused('workspace:writeFile', { path: 'knowledge/Konzepte/b\\c.md', data: '' })).toBeNull();
    });

    it('names only Windows rewrites are ordinary names below the prefix on Linux', async () => {
      for (const p of ['knowledge/Konzepte/a.md.', 'knowledge/Konzepte/a.md ', 'knowledge/Konzepte/con.txt', 'knowledge/Konzepte/a:b.md']) {
        expect(await refused('workspace:writeFile', { path: p, data: '' }), JSON.stringify(p)).toBeNull();
      }
    });

    it('rename and copy are refused when either side is outside, in both directions', async () => {
      for (const ch of ['workspace:rename', 'workspace:copy']) {
        expect(await refused(ch, { from: 'knowledge/Konzepte/a.md', to: 'knowledge/konzepte/a.md' }), ch).not.toBeNull();
        expect(await refused(ch, { from: 'knowledge/konzepte/x.html', to: 'knowledge/Konzepte/y.html' }), ch).not.toBeNull();
        expect(await refused(ch, { from: 'knowledge/Konzepte/a.md', to: 'knowledge/Konzepte-fremd/a.md' }), ch).not.toBeNull();
        expect(await refused(ch, { from: 'knowledge/Konzepte/a.md', to: '/tmp/a.md' }), ch).not.toBeNull();
        expect(await refused(ch, { from: 'knowledge/Konzepte/a.md', to: 'knowledge/Konzepte/../Andere/a.md' }), ch).not.toBeNull();
        expect(await refused(ch, { from: 'knowledge/Konzepte/a.md', to: 'knowledge/Konzepte/Unterordner/a.md' }), ch).toBeNull();
      }
    });
  });
});

// End to end on Linux: the real server with the real workspace handlers, so a
// refusal is also checked for what reaches the disk and the response.
describe.runIf(onLinux)('server on Linux: case and links end to end', async () => {
  const workDir = await fs.mkdtemp(path.join(os.tmpdir(), 'rowboat-pfad-linux-server-'));
  const outside = await fs.mkdtemp(path.join(os.tmpdir(), 'rowboat-pfad-linux-aussen-'));
  process.env.ROWBOAT_WORKDIR = workDir;
  const LOWER = 'lower-case-twin-marker';
  const SECRET = 'outside-content-marker';
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  let server: any;
  let base = '';
  let limited = '';

  beforeAll(async () => {
    await fs.mkdir(path.join(workDir, 'knowledge', 'Konzepte'), { recursive: true });
    await fs.mkdir(path.join(workDir, 'knowledge', 'konzepte'), { recursive: true });
    await fs.writeFile(path.join(workDir, 'knowledge', 'Konzepte', 'x.html'), '<p>gross</p>');
    await fs.writeFile(path.join(workDir, 'knowledge', 'konzepte', 'x.html'), LOWER);
    await fs.writeFile(path.join(outside, 'geheim.md'), SECRET);
    await fs.symlink(path.join(outside, 'geheim.md'), path.join(workDir, 'knowledge', 'Konzepte', 'datei-raus.md'));
    await fs.symlink(path.join(outside, 'neu.md'), path.join(workDir, 'knowledge', 'Konzepte', 'tot.md'));
    await fs.link(path.join(outside, 'geheim.md'), path.join(workDir, 'knowledge', 'Konzepte', 'hart.md'));

    const { createRowboatServer } = await import('./server.js');
    const { createCoreRpcHandlers, createCoreEventSources } = await import('./core-deps.js');
    const { addScopedKey } = await import('./auth.js');
    limited = await addScopedKey(workDir, 'konzept-bote', [
      'workspace:readFile', 'workspace:writeFile', 'workspace:readdir', 'workspace:copy', 'workspace:rename',
    ], [PREFIX]);
    server = await createRowboatServer({
      workDir,
      handlers: createCoreRpcHandlers(),
      events: createCoreEventSources(),
      resolveWorkspacePath: (rel: string) => path.join(workDir, rel),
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

  const call = async (channel: string, body: unknown) => {
    const res = await fetch(`${base}/rpc/${channel}`, {
      method: 'POST',
      headers: { authorization: `Bearer ${limited}`, 'content-type': 'application/json' },
      body: JSON.stringify(body),
    });
    return { status: res.status, text: await res.text() };
  };

  it('the lower-case twin folder is refused, the granted one works', async () => {
    const lower = await call('workspace:readFile', { path: 'knowledge/konzepte/x.html' });
    expect(lower.status).toBe(403);
    expect(lower.text).not.toContain(LOWER);
    const w = await call('workspace:writeFile', { path: 'knowledge/konzepte/x.html', data: 'ueberschrieben' });
    expect(w.status).toBe(403);
    expect(await fs.readFile(path.join(workDir, 'knowledge', 'konzepte', 'x.html'), 'utf8')).toBe(LOWER);
    const cp = await call('workspace:copy', { from: 'knowledge/konzepte/x.html', to: 'knowledge/Konzepte/kopie.html' });
    expect(cp.status).toBe(403);
    const upper = await call('workspace:readFile', { path: 'knowledge/Konzepte/x.html' });
    expect(upper.status).toBe(200);
    expect(upper.text).toContain('gross');
  });

  it('a file symlink, a dangling symlink and a hard link to outside are refused', async () => {
    const r = await call('workspace:readFile', { path: 'knowledge/Konzepte/datei-raus.md' });
    expect(r.status).toBe(403);
    expect(r.text).not.toContain(SECRET);
    const d = await call('workspace:writeFile', { path: 'knowledge/Konzepte/tot.md', data: 'x' });
    expect(d.status).toBe(403);
    expect(await fs.access(path.join(outside, 'neu.md')).then(() => true, () => false)).toBe(false);
    const h = await call('workspace:readFile', { path: 'knowledge/Konzepte/hart.md' });
    expect(h.status).toBe(403);
    expect(h.text).not.toContain(SECRET);
    const hw = await call('workspace:writeFile', { path: 'knowledge/Konzepte/hart.md', data: 'x' });
    expect(hw.status).toBe(403);
    expect(await fs.readFile(path.join(outside, 'geheim.md'), 'utf8')).toBe(SECRET);
  });
});
