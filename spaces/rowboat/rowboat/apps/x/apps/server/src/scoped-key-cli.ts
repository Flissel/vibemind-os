import { addScopedKey, loadScopedKeys, removeScopedKey } from './auth.js';

// `rowboat-server scoped-key <add|list|remove>` — manage narrow-rights keys
// without a running server. `add` prints ONLY the token on stdout so it can be
// piped straight into a file; nothing else ever prints it.

export interface CliIo {
  out(line: string): void;
  err(line: string): void;
}

const USAGE = [
  'usage: scoped-key add <name> <channel,channel,...> [--path <prefix>]...',
  '                                                     prints the new token (only now);',
  '                                                     --path limits the file channels to a',
  '                                                     folder of the workspace, e.g. knowledge/Konzepte/',
  '       scoped-key list                               names, channels and paths, never tokens',
  '       scoped-key remove <name>                      revokes at once, no restart',
].join('\n');

// Splits `add` arguments into positionals and repeated `--path <prefix>`
// values. Null on an unknown flag or a --path without a value.
function parseAddArgs(args: string[]): { positional: string[]; paths: string[] } | null {
  const positional: string[] = [];
  const paths: string[] = [];
  for (let i = 0; i < args.length; i++) {
    const a = args[i];
    if (a === '--path') {
      const value = args[i + 1];
      if (value === undefined) return null;
      paths.push(value);
      i++;
    } else if (a.startsWith('--')) {
      return null;
    } else {
      positional.push(a);
    }
  }
  return { positional, paths };
}

export async function runScopedKeyCli(argv: string[], workDir: string, io: CliIo): Promise<number> {
  const [cmd, ...rest] = argv;
  try {
    const add = cmd === 'add' ? parseAddArgs(rest) : null;
    if (add && add.positional.length === 2) {
      const [name, list] = add.positional;
      const channels = list.split(',').map((c) => c.trim()).filter(Boolean);
      io.out(await addScopedKey(workDir, name, channels, add.paths.length > 0 ? add.paths : undefined));
      return 0;
    }
    if (cmd === 'list' && rest.length === 0) {
      const keys = await loadScopedKeys(workDir);
      if (keys.length === 0) io.out('(no scoped keys)');
      for (const k of keys) {
        const paths = k.pathPrefixes ? `\tpaths=${k.pathPrefixes.join(',')}` : '';
        io.out(`${k.name}\t${k.channels.join(',')}${paths}`);
      }
      return 0;
    }
    if (cmd === 'remove' && rest.length === 1) {
      if (await removeScopedKey(workDir, rest[0])) return 0;
      io.err(`no scoped key named '${rest[0]}'`);
      return 1;
    }
  } catch (err) {
    io.err(err instanceof Error ? err.message : String(err));
    return 1;
  }
  io.err(USAGE);
  return 2;
}
