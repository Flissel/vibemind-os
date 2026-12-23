// Modified for VibeMind (Flissel/rowboat vibemind): new module (ticket #330, Task 17); human presence by origin (unattended, currentHumanPresent, announcedAsProgram); active brand of the owner request (currentOrganisation).
// Which kind of key authenticated the request a handler is running for. The auth middleware
// (server.ts) runs the rest of the request inside runWithAuth; handlers read currentAuthKind().
// Outside a request (a direct call) it is null, which callers treat like a scoped key (fail closed).
// Human presence by origin: the context also records whether the caller announced itself as a
// program (x-rowboat-human: absent). currentHumanPresent() is the one rule for whether the runs a
// caller starts are attended and whether its answers are the human's.
import { AsyncLocalStorage } from 'node:async_hooks';

export type AuthKind = 'owner' | 'scoped';

// unattended: the caller announced itself as a program (x-rowboat-human absent).
// pathPrefixes: the folders a scoped key's file channels are limited to
// (path-scope.ts); absent for every key without such a list.
// organisation (VibeMind, active brand): the validated header
// x-vibemind-organisation of a full owner-key request (server.ts); absent otherwise.
export interface AuthScope {
  unattended?: boolean;
  pathPrefixes?: readonly string[];
  organisation?: string;
}

interface AuthStore {
  kind: AuthKind;
  unattended: boolean;
  pathPrefixes?: readonly string[];
  organisation?: string;
}

const storage = new AsyncLocalStorage<AuthStore>();

export function runWithAuth<T>(kind: AuthKind, fn: () => T, scope?: AuthScope): T {
  const store: AuthStore = { kind, unattended: scope?.unattended === true };
  if (scope?.pathPrefixes) store.pathPrefixes = [...scope.pathPrefixes];
  if (scope?.organisation) store.organisation = scope.organisation;
  return storage.run(store, fn);
}

export function currentAuthKind(): AuthKind | null {
  return storage.getStore()?.kind ?? null;
}

// The one rule for reading x-rowboat-human (HUMAN_ABSENT_HEADER), for HTTP calls (server.ts) and
// the live channel (ws-hub.ts): any such header, whatever its value or spelling (empty,
// repeated), announces the caller as a program; only its absence leaves the owner key the human.
export function announcedAsProgram(headerValue: string | string[] | undefined): boolean {
  return headerValue !== undefined;
}

// A human is present only behind the owner key that did not announce itself as a program.
// Outside a request: false (fail closed).
export function currentHumanPresent(): boolean {
  const ctx = storage.getStore();
  return ctx !== undefined && ctx.kind === 'owner' && !ctx.unattended;
}

/** The path limit of the key this request runs for, or null when it has none. */
export function currentPathPrefixes(): readonly string[] | null {
  return storage.getStore()?.pathPrefixes ?? null;
}

/**
 * The active brand the full owner key sent with this request, or null. Only the
 * owner key carries one: a restricted caller never does, whatever was passed.
 * An owner caller that announced itself as a program may still name a brand.
 */
export function currentOrganisation(): string | null {
  const store = storage.getStore();
  return store?.kind === 'owner' ? store.organisation ?? null : null;
}
