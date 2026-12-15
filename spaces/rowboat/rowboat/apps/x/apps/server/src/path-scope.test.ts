// Modified for VibeMind (Flissel/rowboat vibemind): new test module. Path limit
// for scoped keys: the prefix list in scoped-keys.json, the check a file
// channel goes through when the key carries one, and the CLI parameter.
import fs from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import { afterAll, beforeAll, describe, expect, it } from 'vitest';
import { SCOPED_KEYS_FILE, addScopedKey, findScopedKey, loadScopedKeys } from './auth.js';
import { PATH_SCOPED_CHANNELS, pathScopeRefusal, validatePathPrefixes } from './path-scope.js';
import { runScopedKeyCli } from './scoped-key-cli.js';

const HASH = 'a'.repeat(64);
const PREFIX = 'knowledge/Konzepte/';

async function tmpDir(tag: string): Promise<string> {
  return fs.mkdtemp(path.join(os.tmpdir(), `rowboat-pfad-${tag}-`));
}

// A directory link that works without extra rights: a junction on Windows,
// a plain symlink elsewhere (the type argument is ignored there).
async function tryDirLink(target: string, link: string): Promise<boolean> {
  try {
    await fs.symlink(target, link, 'junction');
    return true;
  } catch {
    return false;
  }
}

describe('validatePathPrefixes', () => {
  it('accepts relative folder prefixes', () => {
    expect(validatePathPrefixes(['knowledge/Konzepte/', 'notes'])).toEqual(['knowledge/Konzepte/', 'notes']);
  });

  it.each([
    ['not a list', 'knowledge/'],
    ['empty list', []],
    ['empty entry', ['']],
    ['blank entry', ['  ']],
    ['non-string', [42]],
    ['dot-dot', ['knowledge/../config/']],
    ['dot-dot alone', ['..']],
    ['absolute posix', ['/etc/']],
    ['absolute windows', ['C:\\Users\\']],
    ['drive-relative', ['C:knowledge']],
    ['unc', ['\\\\server\\share']],
    ['backslash', ['knowledge\\Konzepte']],
    ['dot segment', ['./knowledge/']],
    ['only dot', ['.']],
    ['empty segment', ['knowledge//Konzepte/']],
    ['stream syntax', ['knowledge/x:y/']],
    ['trailing dot in a segment', ['knowledge./']],
    ['control character', ['knowledge/\u0000x/']],
  ])('rejects %s', (_label, value) => {
    expect(() => validatePathPrefixes(value)).toThrow();
  });
});

describe('scoped-keys.json with a prefix list', () => {
  it('loads a valid list and keeps it', async () => {
    const dir = await tmpDir('load');
    await fs.writeFile(
      path.join(dir, SCOPED_KEYS_FILE),
      JSON.stringify({ keys: [{ name: 'konzept-bote', sha256: HASH, channels: ['workspace:readFile'], pathPrefixes: [PREFIX] }] }),
    );
    const keys = await loadScopedKeys(dir);
    expect(keys).toHaveLength(1);
    expect(keys[0].pathPrefixes).toEqual([PREFIX]);
  });

  it.each([
    ['dot-dot', ['knowledge/../']],
    ['absolute', ['/tmp/']],
    ['empty list', []],
    ['not a list', 'knowledge/'],
    ['null', null],
  ])('an invalid list (%s) makes the file unreadable: no scoped keys at all', async (_label, value) => {
    const dir = await tmpDir('bad');
    await fs.writeFile(
      path.join(dir, SCOPED_KEYS_FILE),
      JSON.stringify({
        keys: [
          { name: 'gut', sha256: HASH, channels: ['todo:get'] },
          { name: 'schlecht', sha256: 'b'.repeat(64), channels: ['workspace:readFile'], pathPrefixes: value },
        ],
      }),
    );
    expect(await loadScopedKeys(dir)).toEqual([]);
  });

  it('a key without a list loads exactly as before (no pathPrefixes field)', async () => {
    const dir = await tmpDir('ohne');
    await addScopedKey(dir, 'freigabe-bote', ['todo:get']);
    const raw = JSON.parse(await fs.readFile(path.join(dir, SCOPED_KEYS_FILE), 'utf8')) as { keys: Array<Record<string, unknown>> };
    expect(Object.keys(raw.keys[0]).sort()).toEqual(['channels', 'name', 'sha256']);
    const keys = await loadScopedKeys(dir);
    expect(keys[0]).not.toHaveProperty('pathPrefixes');
  });

  it('addScopedKey stores the list and checks it like the loader', async () => {
    const dir = await tmpDir('add');
    const token = await addScopedKey(dir, 'konzept-bote', ['workspace:readFile', 'workspace:writeFile'], [PREFIX]);
    const keys = await loadScopedKeys(dir);
    expect(findScopedKey(token, keys)?.pathPrefixes).toEqual([PREFIX]);
    await expect(addScopedKey(dir, 'x', ['workspace:readFile'], ['../aussen/'])).rejects.toThrow(/path/i);
    await expect(addScopedKey(dir, 'x', ['workspace:readFile'], ['/abs/'])).rejects.toThrow(/path/i);
    await expect(addScopedKey(dir, 'x', ['workspace:readFile'], [])).rejects.toThrow(/path/i);
  });

  it('addScopedKey refuses channels a path-limited key could never use', async () => {
    const dir = await tmpDir('kanal');
    await expect(addScopedKey(dir, 'x', ['todo:get'], [PREFIX])).rejects.toThrow(/todo:get/);
    await expect(addScopedKey(dir, 'x', ['workspace:getRoot'], [PREFIX])).rejects.toThrow(/workspace:getRoot/);
    expect(await loadScopedKeys(dir)).toEqual([]);
  });
});

describe('scoped-key cli --path', () => {
  const capture = () => {
    const out: string[] = [];
    const err: string[] = [];
    return { out, err, io: { out: (s: string) => out.push(s), err: (s: string) => err.push(s) } };
  };

  it('add with repeated --path stores the prefixes and prints only the token', async () => {
    const dir = await tmpDir('cli');
    const c = capture();
    const code = await runScopedKeyCli(
      ['add', 'konzept-bote', 'workspace:readFile,workspace:writeFile', '--path', PREFIX, '--path', 'knowledge/Entwuerfe/'],
      dir,
      c.io,
    );
    expect(code).toBe(0);
    expect(c.out).toHaveLength(1);
    const keys = await loadScopedKeys(dir);
    const key = findScopedKey(c.out[0].trim(), keys);
    expect(key?.pathPrefixes).toEqual([PREFIX, 'knowledge/Entwuerfe/']);

    const l = capture();
    expect(await runScopedKeyCli(['list'], dir, l.io)).toBe(0);
    expect(l.out.join('\n')).toContain(PREFIX);
    expect(l.out.join('\n')).not.toContain(c.out[0].trim());
  });

  it('flags may come before the positional arguments', async () => {
    const dir = await tmpDir('cli2');
    const c = capture();
    expect(await runScopedKeyCli(['add', '--path', PREFIX, 'bote', 'workspace:readFile'], dir, c.io)).toBe(0);
    expect((await loadScopedKeys(dir))[0].pathPrefixes).toEqual([PREFIX]);
  });

  it('a bad prefix, a missing value or an unknown flag fails without writing a key', async () => {
    const dir = await tmpDir('cli3');
    const c = capture();
    expect(await runScopedKeyCli(['add', 'bote', 'workspace:readFile', '--path', '../x/'], dir, c.io)).toBe(1);
    expect(await runScopedKeyCli(['add', 'bote', 'workspace:readFile', '--path'], dir, c.io)).toBe(2);
    expect(await runScopedKeyCli(['add', 'bote', 'workspace:readFile', '--pfad', PREFIX], dir, c.io)).toBe(2);
    expect(c.out).toEqual([]);
    expect(await loadScopedKeys(dir)).toEqual([]);
  });

  it('add without --path behaves as before', async () => {
    const dir = await tmpDir('cli4');
    const c = capture();
    expect(await runScopedKeyCli(['add', 'bote', 'todo:get'], dir, c.io)).toBe(0);
    const keys = await loadScopedKeys(dir);
    expect(keys[0]).not.toHaveProperty('pathPrefixes');
    const l = capture();
    await runScopedKeyCli(['list'], dir, l.io);
    expect(l.out).toEqual(['bote\ttodo:get']);
  });
});

describe('pathScopeRefusal', () => {
  let root: string;
  let outside: string;
  const prefixes = [PREFIX];
  const refused = (channel: string, args: unknown) => pathScopeRefusal(channel, args, prefixes, root);

  beforeAll(async () => {
    root = await tmpDir('root');
    outside = await tmpDir('aussen');
    await fs.mkdir(path.join(root, 'knowledge', 'Konzepte', 'Unterordner'), { recursive: true });
    await fs.mkdir(path.join(root, 'knowledge', 'Konzepte-fremd'), { recursive: true });
    await fs.mkdir(path.join(root, 'knowledge', 'Andere'), { recursive: true });
    await fs.writeFile(path.join(root, 'knowledge', 'Konzepte', 'a.md'), 'a');
    await fs.writeFile(path.join(root, 'knowledge', 'Konzepte-fremd', 'b.md'), 'b');
    await fs.writeFile(path.join(outside, 'geheim.md'), 'x');
  });

  afterAll(async () => {
    await fs.rm(root, { recursive: true, force: true });
    await fs.rm(outside, { recursive: true, force: true });
  });

  it('allows reads and writes under the prefix, existing or not yet', async () => {
    expect(await refused('workspace:readFile', { path: 'knowledge/Konzepte/a.md' })).toBeNull();
    expect(await refused('workspace:stat', { path: 'knowledge/Konzepte/Unterordner' })).toBeNull();
    expect(await refused('workspace:writeFile', { path: 'knowledge/Konzepte/neu/tief/c.md', data: '' })).toBeNull();
    expect(await refused('workspace:remove', { path: 'knowledge/Konzepte/a.md' })).toBeNull();
    expect(await refused('workspace:rename', { from: 'knowledge/Konzepte/a.md', to: 'knowledge/Konzepte/b.md' })).toBeNull();
  });

  it('the prefix folder itself may be listed, checked and created, not removed, moved or overwritten', async () => {
    for (const p of ['knowledge/Konzepte', 'knowledge/Konzepte/']) {
      expect(await refused('workspace:readdir', { path: p })).toBeNull();
      expect(await refused('workspace:exists', { path: p })).toBeNull();
      expect(await refused('workspace:stat', { path: p })).toBeNull();
      expect(await refused('workspace:mkdir', { path: p })).toBeNull();
      expect(await refused('workspace:remove', { path: p })).not.toBeNull();
      expect(await refused('workspace:writeFile', { path: p, data: '' })).not.toBeNull();
      expect(await refused('workspace:rename', { from: p, to: 'knowledge/Konzepte/x' })).not.toBeNull();
    }
  });

  it('refuses a neighbouring folder, the parent and the workspace root', async () => {
    expect(await refused('workspace:readFile', { path: 'knowledge/Andere/x.md' })).not.toBeNull();
    expect(await refused('workspace:readdir', { path: 'knowledge' })).not.toBeNull();
    expect(await refused('workspace:readdir', { path: '' })).not.toBeNull();
    expect(await refused('workspace:readFile', { path: 'server-key' })).not.toBeNull();
  });

  it('the prefix ends at a folder boundary: Konzepte-fremd is not under Konzepte/', async () => {
    expect(await refused('workspace:readFile', { path: 'knowledge/Konzepte-fremd/b.md' })).not.toBeNull();
    expect(await refused('workspace:readFile', { path: 'knowledge/Konzepteb.md' })).not.toBeNull();
  });

  it('refuses .. in any form', async () => {
    for (const p of [
      'knowledge/Konzepte/../Andere/x.md',
      'knowledge/Konzepte/../../server-key',
      'knowledge/Konzepte/..',
      'knowledge\\Konzepte\\..\\..\\server-key',
      'knowledge/Konzepte/.../x',
    ]) {
      expect(await refused('workspace:readFile', { path: p }), p).not.toBeNull();
    }
  });

  it('refuses absolute paths, even ones that point under the prefix', async () => {
    const abs = path.join(root, 'knowledge', 'Konzepte', 'a.md');
    expect(await refused('workspace:readFile', { path: abs })).not.toBeNull();
    expect(await refused('workspace:readFile', { path: '/etc/passwd' })).not.toBeNull();
    expect(await refused('workspace:readFile', { path: 'C:\\Windows\\win.ini' })).not.toBeNull();
    expect(await refused('workspace:readFile', { path: 'C:knowledge/Konzepte/a.md' })).not.toBeNull();
    expect(await refused('workspace:readFile', { path: '\\\\localhost\\c$\\x' })).not.toBeNull();
  });

  it('rename and copy are refused when either side is outside', async () => {
    for (const ch of ['workspace:rename', 'workspace:copy']) {
      expect(await refused(ch, { from: 'knowledge/Konzepte/a.md', to: 'knowledge/Andere/a.md' }), ch).not.toBeNull();
      expect(await refused(ch, { from: 'knowledge/Andere/a.md', to: 'knowledge/Konzepte/a.md' }), ch).not.toBeNull();
      expect(await refused(ch, { from: 'knowledge/Konzepte/a.md', to: 'knowledge/Konzepte/kopie.md' }), ch).toBeNull();
    }
  });

  it('refuses channels without a path argument and unknown argument shapes', async () => {
    expect(await refused('workspace:getRoot', null)).not.toBeNull();
    expect(await refused('todo:get', {})).not.toBeNull();
    expect(await refused('workspace:exportCopy', { path: 'knowledge/Konzepte/a.md' })).not.toBeNull();
    expect(await refused('knowledge:history', { path: 'Konzepte/a.md' })).not.toBeNull();
    expect(await refused('workspace:readFile', null)).not.toBeNull();
    expect(await refused('workspace:readFile', {})).not.toBeNull();
    expect(await refused('workspace:readFile', { path: 42 })).not.toBeNull();
    expect(await refused('workspace:rename', { from: 'knowledge/Konzepte/a.md' })).not.toBeNull();
  });

  it('only the known file channels are path-checkable', () => {
    expect([...PATH_SCOPED_CHANNELS.keys()].sort()).toEqual([
      'workspace:copy', 'workspace:exists', 'workspace:mkdir', 'workspace:readFile', 'workspace:readdir',
      'workspace:remove', 'workspace:rename', 'workspace:stat', 'workspace:writeFile',
    ]);
  });

  it('a link inside the prefix that points outside is refused (target and below)', async (ctx) => {
    const link = path.join(root, 'knowledge', 'Konzepte', 'raus');
    if (!(await tryDirLink(outside, link))) {
      ctx.skip(); // no right to create a directory link here (should not happen: junctions need none)
      return;
    }
    expect(await refused('workspace:readdir', { path: 'knowledge/Konzepte/raus' })).not.toBeNull();
    expect(await refused('workspace:readFile', { path: 'knowledge/Konzepte/raus/geheim.md' })).not.toBeNull();
    expect(await refused('workspace:writeFile', { path: 'knowledge/Konzepte/raus/neu.md', data: 'x' })).not.toBeNull();
    expect(await refused('workspace:writeFile', { path: 'knowledge/Konzepte/raus/neu/tief.md', data: 'x' })).not.toBeNull();
    expect(await refused('workspace:remove', { path: 'knowledge/Konzepte/raus' })).not.toBeNull();
    expect(await refused('workspace:copy', { from: 'knowledge/Konzepte/raus/geheim.md', to: 'knowledge/Konzepte/k.md' })).not.toBeNull();
  });

  it('a file link inside the prefix that points outside is refused', async (ctx) => {
    const link = path.join(root, 'knowledge', 'Konzepte', 'datei-link.md');
    try {
      await fs.symlink(path.join(outside, 'geheim.md'), link, 'file');
    } catch {
      // Windows without developer mode or admin rights cannot create file
      // symlinks; the directory case above covers the same resolution path.
      ctx.skip();
      return;
    }
    expect(await refused('workspace:readFile', { path: 'knowledge/Konzepte/datei-link.md' })).not.toBeNull();
    expect(await refused('workspace:writeFile', { path: 'knowledge/Konzepte/datei-link.md', data: 'x' })).not.toBeNull();
  });

  it('a dangling link inside the prefix is refused', async (ctx) => {
    const gone = path.join(outside, 'gibt-es-nicht');
    const link = path.join(root, 'knowledge', 'Konzepte', 'tot');
    if (!(await tryDirLink(gone, link))) {
      ctx.skip();
      return;
    }
    expect(await refused('workspace:writeFile', { path: 'knowledge/Konzepte/tot/x.md', data: 'x' })).not.toBeNull();
    expect(await refused('workspace:stat', { path: 'knowledge/Konzepte/tot' })).not.toBeNull();
  });

  it('a hard link to a file outside is refused', async (ctx) => {
    const link = path.join(root, 'knowledge', 'Konzepte', 'hart.md');
    try {
      await fs.link(path.join(outside, 'geheim.md'), link);
    } catch {
      ctx.skip(); // the temp folders sit on different volumes
      return;
    }
    expect(await refused('workspace:readFile', { path: 'knowledge/Konzepte/hart.md' })).not.toBeNull();
    expect(await refused('workspace:writeFile', { path: 'knowledge/Konzepte/hart.md', data: 'x' })).not.toBeNull();
  });

  it('a prefix whose folder is itself a link to outside grants nothing', async (ctx) => {
    const r = await tmpDir('linkpraefix');
    await fs.mkdir(path.join(r, 'knowledge'), { recursive: true });
    if (!(await tryDirLink(outside, path.join(r, 'knowledge', 'Konzepte')))) {
      ctx.skip();
      return;
    }
    expect(await pathScopeRefusal('workspace:readFile', { path: 'knowledge/Konzepte/geheim.md' }, prefixes, r)).not.toBeNull();
    await fs.rm(r, { recursive: true, force: true });
  });

  it('a workspace root reached through a link still works for paths inside', async (ctx) => {
    const holder = await tmpDir('wurzel');
    const linkedRoot = path.join(holder, 'wurzel');
    if (!(await tryDirLink(root, linkedRoot))) {
      ctx.skip();
      return;
    }
    expect(await pathScopeRefusal('workspace:readFile', { path: 'knowledge/Konzepte/a.md' }, prefixes, linkedRoot)).toBeNull();
    expect(await pathScopeRefusal('workspace:readFile', { path: 'knowledge/Andere/x.md' }, prefixes, linkedRoot)).not.toBeNull();
    await fs.rm(holder, { recursive: true, force: true });
  });

  it('letter case follows the file system', async () => {
    const lower = await refused('workspace:readFile', { path: 'knowledge/konzepte/a.md' });
    if (process.platform === 'win32') {
      // Windows compares names without case: the same folder.
      expect(lower).toBeNull();
    } else if (process.platform === 'linux') {
      // Linux: another (here missing) folder, outside the prefix.
      expect(lower).not.toBeNull();
    }
  });

  it('on Windows, names Windows rewrites are refused (trailing dot, stream, device name)', async (ctx) => {
    if (process.platform !== 'win32') {
      ctx.skip();
      return;
    }
    expect(await refused('workspace:readFile', { path: 'knowledge/Konzepte/a.md.' })).not.toBeNull();
    expect(await refused('workspace:readFile', { path: 'knowledge/Konzepte/a.md:stream' })).not.toBeNull();
    expect(await refused('workspace:writeFile', { path: 'knowledge/Konzepte/NUL', data: '' })).not.toBeNull();
    expect(await refused('workspace:writeFile', { path: 'knowledge/Konzepte/con.txt', data: '' })).not.toBeNull();
  });
});
