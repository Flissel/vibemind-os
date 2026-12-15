// Modified for VibeMind (Flissel/rowboat vibemind): new module. Path limit for
// scoped keys: an entry of scoped-keys.json may carry `pathPrefixes`, folders
// relative to the workspace root (e.g. "knowledge/Konzepte/"). A key with such
// a list may only use the file channels below, and only on paths that lie
// under one of its prefixes after resolution. Everything else is refused
// (fails closed): channels without a path argument, unknown argument shapes,
// "..", absolute paths, names Windows rewrites, and links (symlinks,
// junctions, hard links) that lead outside. The protected-entry guard of the
// handlers (core-deps.ts guardRestrictedCallers) still applies on top.
import fs from 'node:fs/promises';
import path from 'node:path';

interface PathChannel {
  /** Argument names that carry a workspace-relative path. */
  args: readonly string[];
  /** May the call name the prefix folder itself (not only what lies below)? */
  prefixFolderAllowed: boolean;
}

// The only channels a path-limited key may use. Reading, listing, checking and
// creating the prefix folder is fine; removing, moving, copying onto or
// overwriting it is not (it would take or replace the whole granted folder).
export const PATH_SCOPED_CHANNELS: ReadonlyMap<string, PathChannel> = new Map([
  ['workspace:exists', { args: ['path'], prefixFolderAllowed: true }],
  ['workspace:stat', { args: ['path'], prefixFolderAllowed: true }],
  ['workspace:readdir', { args: ['path'], prefixFolderAllowed: true }],
  ['workspace:readFile', { args: ['path'], prefixFolderAllowed: false }],
  ['workspace:mkdir', { args: ['path'], prefixFolderAllowed: true }],
  ['workspace:writeFile', { args: ['path'], prefixFolderAllowed: false }],
  ['workspace:remove', { args: ['path'], prefixFolderAllowed: false }],
  ['workspace:rename', { args: ['from', 'to'], prefixFolderAllowed: false }],
  ['workspace:copy', { args: ['from', 'to'], prefixFolderAllowed: false }],
]);

const MAX_PREFIXES = 64;
const MAX_PREFIX_LENGTH = 512;
// eslint-disable-next-line no-control-regex
const CONTROL_RE = /[\u0000-\u001f\u007f]/;
// Windows device names, with or without an extension ("NUL", "con.txt").
const DEVICE_NAME_RE = /^(con|prn|aux|nul|com[0-9¹²³]|lpt[0-9¹²³]|conin\$|conout\$)(\..*)?$/i;

/**
 * Checks a prefix list as stored in scoped-keys.json and returns a copy.
 * Throws on anything but a non-empty list of plain relative folder paths:
 * forward slashes only, no "..", ".", empty segments, absolute or drive
 * paths, ":" or control characters, no segment ending in "." or " ".
 */
export function validatePathPrefixes(value: unknown): string[] {
  if (!Array.isArray(value) || value.length === 0) throw new Error('pathPrefixes must be a non-empty list');
  if (value.length > MAX_PREFIXES) throw new Error(`pathPrefixes: at most ${MAX_PREFIXES} entries`);
  return value.map((p: unknown) => {
    if (typeof p !== 'string') throw new Error('pathPrefixes: every entry must be a string');
    const problem = prefixProblem(p);
    if (problem) throw new Error(`bad path prefix '${printable(p)}': ${problem}`);
    return p;
  });
}

function prefixProblem(p: string): string | null {
  if (p.trim().length === 0) return 'empty';
  if (p.length > MAX_PREFIX_LENGTH) return 'too long';
  if (CONTROL_RE.test(p)) return 'control character';
  if (p.includes('\\')) return 'use "/" as separator';
  if (p.includes(':')) return 'no drive or stream syntax';
  if (p.startsWith('/') || path.posix.isAbsolute(p) || path.win32.isAbsolute(p)) return 'must be relative';
  if (p.includes('..')) return 'no ".."';
  const segments = p.endsWith('/') ? p.slice(0, -1).split('/') : p.split('/');
  for (const s of segments) {
    if (s === '' || s === '.') return 'empty or "." segment';
    if (/[. ]$/.test(s) || /^ /.test(s)) return 'segment starts with a space or ends with "." or a space';
    if (DEVICE_NAME_RE.test(s)) return 'reserved device name';
  }
  return null;
}

function printable(p: string): string {
  // eslint-disable-next-line no-control-regex
  return p.replace(/[\u0000-\u001f\u007f]/g, '?').slice(0, 80);
}

const IS_WINDOWS = process.platform === 'win32';

// Letter case as the file system treats it: Windows compares without case,
// Linux (and anything else) exactly. Only paths already passed through the
// real-path resolution are compared, so existing parts carry their true case.
function fold(p: string): string {
  return IS_WINDOWS ? p.toLowerCase() : p;
}

function isInsideOrEqual(target: string, base: string): 'inside' | 'equal' | null {
  const t = fold(path.normalize(target));
  const b = fold(path.normalize(base)).replace(/[\\/]+$/, '');
  if (t === b) return 'equal';
  return t.startsWith(b + path.sep) ? 'inside' : null;
}

/** Why a relative path argument is refused before any resolution, or null. */
function relPathProblem(rel: string): string | null {
  if (rel.length === 0) return 'empty path (the workspace root)';
  if (CONTROL_RE.test(rel)) return 'control character';
  if (path.posix.isAbsolute(rel) || path.win32.isAbsolute(rel) || /^[a-zA-Z]:/.test(rel)) return 'absolute path';
  if (rel.includes('..')) return '".." in path';
  if (IS_WINDOWS) {
    if (rel.includes(':')) return 'stream or drive syntax';
    for (const s of rel.split(/[\\/]/)) {
      if (s === '' || s === '.') continue;
      if (/[. ]$/.test(s)) return 'name ending in "." or a space';
      if (DEVICE_NAME_RE.test(s)) return 'reserved device name';
    }
  }
  return null;
}

class Refused extends Error {}

/**
 * Real path of `target`: links (symlinks, junctions, alias drives) resolved
 * for the part that exists, the missing rest appended as written. An entry
 * that exists but cannot be resolved (a dangling or looping link) is refused.
 */
async function realPathOf(target: string): Promise<{ real: string; exists: boolean }> {
  const missing: string[] = [];
  let current = target;
  for (;;) {
    try {
      const real = await fs.realpath(current);
      return { real: path.join(real, ...missing.reverse()), exists: missing.length === 0 };
    } catch (err) {
      const code = (err as NodeJS.ErrnoException).code;
      if (code !== 'ENOENT' && code !== 'ENOTDIR') throw new Refused(`cannot resolve path (${code ?? 'error'})`);
      // Something is there but does not resolve: a dangling link.
      const present = await fs.lstat(current).then(() => true, (e: NodeJS.ErrnoException) => {
        if (e.code === 'ENOENT' || e.code === 'ENOTDIR') return false;
        throw new Refused(`cannot inspect path (${e.code ?? 'error'})`);
      });
      if (present) throw new Refused('link that does not resolve');
      const parent = path.dirname(current);
      if (parent === current) throw new Refused('no existing ancestor');
      missing.push(path.basename(current));
      current = parent;
    }
  }
}

function prefixSegments(prefix: string): string[] {
  return prefix.split('/').filter((s) => s.length > 0);
}

async function checkOne(
  rel: string,
  prefixes: readonly string[],
  lexRoot: string,
  realRoot: string,
  prefixFolderAllowed: boolean,
): Promise<string | null> {
  const problem = relPathProblem(rel);
  if (problem) return problem;
  const lexTarget = path.resolve(lexRoot, rel);
  // Lexical check first: nothing outside the prefixes is touched on disk, so
  // a refusal says nothing about what exists there.
  if (!prefixes.some((p) => isInsideOrEqual(lexTarget, path.join(lexRoot, ...prefixSegments(p))))) {
    return 'outside the allowed path prefixes';
  }
  const { real, exists } = await realPathOf(lexTarget);
  let allowed = false;
  for (const prefix of prefixes) {
    const segs = prefixSegments(prefix);
    const lex = isInsideOrEqual(lexTarget, path.join(lexRoot, ...segs));
    const res = isInsideOrEqual(real, path.join(realRoot, ...segs));
    if (!lex || !res) continue;
    if ((lex === 'equal' || res === 'equal') && !prefixFolderAllowed) continue;
    allowed = true;
    break;
  }
  if (!allowed) return 'outside the allowed path prefixes';
  if (exists) {
    // A file with more than one name may be a hard link to a file outside:
    // no real-path check can tell, so it is refused.
    const st = await fs.lstat(real).catch(() => null);
    if (!st) return 'cannot inspect path';
    if (!st.isDirectory() && st.nlink > 1) return 'file with more than one link';
  }
  return null;
}

/**
 * Null when a key limited to `prefixes` may make this call, otherwise the
 * reason it is refused. `args` are the validated request arguments; `root`
 * is the workspace root the handlers resolve relative paths against.
 */
export async function pathScopeRefusal(
  channel: string,
  args: unknown,
  prefixes: readonly string[],
  root: string,
): Promise<string | null> {
  const spec = PATH_SCOPED_CHANNELS.get(channel);
  if (!spec) return `channel ${channel} is not available to a path-limited key`;
  if (args === null || typeof args !== 'object' || Array.isArray(args)) return 'unexpected arguments';
  const record = args as Record<string, unknown>;
  const rels: string[] = [];
  for (const name of spec.args) {
    const value = record[name];
    if (typeof value !== 'string') return `argument ${name} is not a path`;
    rels.push(value);
  }
  if (prefixes.length === 0) return 'no path prefixes';
  try {
    const lexRoot = path.resolve(root);
    const realRoot = await fs.realpath(lexRoot);
    for (const rel of rels) {
      const reason = await checkOne(rel, prefixes, lexRoot, realRoot, spec.prefixFolderAllowed);
      if (reason) return reason;
    }
    return null;
  } catch (err) {
    if (err instanceof Refused) return err.message;
    return 'path check failed';
  }
}
