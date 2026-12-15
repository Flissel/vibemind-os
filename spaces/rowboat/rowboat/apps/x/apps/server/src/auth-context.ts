// Modified for VibeMind (Flissel/rowboat vibemind): new module (ticket #330, Task 17).
// Which kind of key authenticated the request a handler is running for. The auth middleware
// (server.ts) runs the rest of the request inside runWithAuth; handlers read currentAuthKind().
// Outside a request (a direct call) it is null, which callers treat like a scoped key (fail closed).
import { AsyncLocalStorage } from 'node:async_hooks';

export type AuthKind = 'owner' | 'scoped';

// pathPrefixes: the folders a scoped key's file channels are limited to
// (path-scope.ts); absent for every key without such a list.
export interface AuthScope {
  pathPrefixes?: readonly string[];
}

const storage = new AsyncLocalStorage<{ kind: AuthKind; pathPrefixes?: readonly string[] }>();

export function runWithAuth<T>(kind: AuthKind, fn: () => T, scope?: AuthScope): T {
  const prefixes = scope?.pathPrefixes;
  return storage.run(prefixes ? { kind, pathPrefixes: [...prefixes] } : { kind }, fn);
}

export function currentAuthKind(): AuthKind | null {
  return storage.getStore()?.kind ?? null;
}

/** The path limit of the key this request runs for, or null when it has none. */
export function currentPathPrefixes(): readonly string[] | null {
  return storage.getStore()?.pathPrefixes ?? null;
}
