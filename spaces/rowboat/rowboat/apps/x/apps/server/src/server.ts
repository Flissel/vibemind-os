// Modified for VibeMind (Flissel/rowboat vibemind): ?token= only for GET/HEAD, never for RPC POSTs (#330, fix round 2); auth kind for handlers (#330, Task 17); any x-rowboat-human header lowers the owner key (human presence by origin); header x-vibemind-organisation (active brand) for the owner key.
import type { Server as HttpServer } from 'node:http';
import os from 'node:os';
import { createAdaptorServer } from '@hono/node-server';
import { Hono } from 'hono';
import { TurnOrganisation, type TurnBusEvent } from '@x/shared/dist/turns.js';
import type { SessionBusEvent } from '@x/shared/dist/sessions.js';
import { WorkspaceChangeEvent } from '@x/shared/dist/workspace.js';
import { z } from 'zod';
import { extractBearer, findScopedKey, loadOrCreateServerKey, loadScopedKeys, tokenMatches } from './auth.js';
import { announcedAsProgram, currentPathPrefixes, runWithAuth } from './auth-context.js';
// The leaf module, not restricted-principal.js: this file must not load the core.
import { HUMAN_ABSENT_HEADER } from '@x/core/dist/security/human-presence-header.js';
import type { RpcHandlers } from './channels.js';
import { loadServerConfig } from './config.js';
import { acquireWorkdirLock } from './lock.js';
import { createRpcRoutes } from './router.js';
import { pathScopeRefusal } from './path-scope.js';
import { createWorkspaceRoutes } from './workspace-route.js';
import { createWsHub, type WsHub, type PushChannel } from './ws-hub.js';
import { setCapabilityTransport } from './capabilities.js';

// Assembles the transport: HTTP router + workspace files + WS event hub on
// one node:http server. Deliberately does NOT boot @x/core — the host (today
// Electron main in-process, later the standalone headless entrypoint) owns
// exactly one core instance and hands its handler map and event buses in.
// That inversion is what keeps the strangler-fig slice split-brain-free.

export interface EventSources {
  subscribeTurnEvents(listener: (e: TurnBusEvent) => void): () => void;
  subscribeSessionEvents(listener: (e: SessionBusEvent) => void): () => void;
  subscribeWorkspaceEvents?(listener: (e: z.infer<typeof WorkspaceChangeEvent>) => void): () => void;
  subscribeKnowledgeEvents?(listener: () => void): () => void;
  subscribeOAuthEvents?(listener: (e: unknown) => void): () => void;
  subscribeComposioEvents?(listener: (e: unknown) => void): () => void;
  subscribeChatgptEvents?(listener: (e: unknown) => void): () => void;
  subscribeTerminalEvents?(listener: (e: { channel: 'terminal:data' | 'terminal:exit'; payload: unknown }) => void): () => void;
  subscribeTtsChunks?(listener: (e: unknown) => void): () => void;
  subscribeSpacesEvents?(listener: (e: unknown) => void): () => void;
  /** Multiplexed renderer feeds (todo, runs, code runs, trackers, …). */
  subscribeFeedEvents?(listener: (e: { channel: PushChannel; payload: unknown }) => void): () => void;
}

export interface RowboatServerOptions {
  workDir: string;
  handlers: RpcHandlers;
  events: EventSources;
  resolveWorkspacePath: (relPath: string) => string;
  serverVersion: string;
  /** Test overrides; production callers rely on config/server.json. */
  port?: number;
  host?: string;
  helloTimeoutMs?: number;
}

export interface RowboatServer {
  port: number;
  host: string;
  lanEnabled: boolean;
  key: string;
  hub: WsHub;
  close(): Promise<void>;
}

const PORT_FALLBACK_ATTEMPTS = 10;

function listenOnce(server: HttpServer, host: string, port: number): Promise<void> {
  return new Promise((resolve, reject) => {
    const onError = (err: Error) => {
      server.off('listening', onListening);
      reject(err);
    };
    const onListening = () => {
      server.off('error', onError);
      resolve();
    };
    server.once('error', onError);
    server.once('listening', onListening);
    server.listen(port, host);
  });
}

// DNS-rebinding guard: a hostile page can point its own domain at 127.0.0.1
// and fetch with the browser happily sending that domain as Host. Bearer auth
// already stops it reading anything, but rejecting foreign Hosts outright is
// cheap defense-in-depth. The set is the machine's own names and addresses.
export function buildAllowedHosts(): Set<string> {
  const hosts = new Set(['localhost', '127.0.0.1', '[::1]', '::1', os.hostname().toLowerCase()]);
  for (const infos of Object.values(os.networkInterfaces())) {
    for (const info of infos ?? []) {
      hosts.add(info.family === 'IPv6' ? `[${info.address.toLowerCase()}]` : info.address);
    }
  }
  return hosts;
}

export function hostAllowed(hostHeader: string | undefined, allowed: Set<string>): boolean {
  if (!hostHeader) return false;
  // Strip the port: "name:3220" or "[::1]:3220".
  const host = hostHeader.replace(/:\d+$/, '').toLowerCase();
  return allowed.has(host);
}

// A scoped key may only POST /rpc/<channel> for its own channels. The raw
// path is judged (one segment, no slashes); the channel is compared decoded,
// the same way the router decodes it.
export function scopedRouteAllowed(method: string, rawPath: string, channels: string[]): boolean {
  if (method !== 'POST') return false;
  const m = /^\/rpc\/([^/]+)$/.exec(rawPath);
  if (!m) return false;
  let channel: string;
  try {
    channel = decodeURIComponent(m[1]);
  } catch {
    return false;
  }
  return channels.includes(channel);
}

// VibeMind (active brand): the surrounding app names its active brand in this
// header; the core sets a tool's `marke` from it, so it never comes from a body.
const ORGANISATION_HEADER = 'x-vibemind-organisation';
const INVALID_ORGANISATION = Symbol('invalid organisation');

// Absent: null (no active brand). Present: the brand, or INVALID_ORGANISATION
// when it is empty after trimming, breaks the short-name rule, or came more than
// once (repeated headers arrive joined with ", ", which the rule refuses).
function organisationHeader(raw: string | undefined): string | null | typeof INVALID_ORGANISATION {
  if (raw === undefined) return null;
  const parsed = TurnOrganisation.safeParse(raw.trim());
  return parsed.success ? parsed.data : INVALID_ORGANISATION;
}

/** Is the process answering on this port another rowboat-server? */
async function isRowboatServer(port: number): Promise<boolean> {
  try {
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), 1500);
    const res = await fetch(`http://127.0.0.1:${port}/health`, { signal: controller.signal });
    clearTimeout(timer);
    const body = (await res.json().catch(() => null)) as { name?: string } | null;
    return body?.name === 'rowboat-server';
  } catch {
    return false;
  }
}

export async function createRowboatServer(opts: RowboatServerOptions): Promise<RowboatServer> {
  const config = await loadServerConfig(opts.workDir);
  const key = await loadOrCreateServerKey(opts.workDir);
  const host = opts.host ?? (config.lanEnabled ? '0.0.0.0' : '127.0.0.1');
  const startPort = opts.port ?? config.port;

  // Whoever hosts the transport owns core for this workdir — a second host is
  // a split-brain, not a peer. Held until close().
  const releaseLock = await acquireWorkdirLock(opts.workDir);

  const allowedHosts = buildAllowedHosts();
  const app = new Hono();
  app.use('*', async (c, next) => {
    if (!hostAllowed(c.req.header('host'), allowedHosts)) {
      return c.json({ error: { code: 'forbidden', message: 'unrecognized Host header' } }, 403);
    }
    await next();
    c.header('x-rowboat-api-version', '0');
  });

  // Unauthenticated on purpose: the phone probes candidate URLs with it
  // during pairing, before it can prove it holds the key.
  app.get('/health', (c) =>
    c.json({ ok: true, name: 'rowboat-server', apiVersion: 0, serverVersion: opts.serverVersion }),
  );

  app.use('*', async (c, next) => {
    // VibeMind (#330, fix round 2, review N2): ?token= exists for browser
    // WebSocket clients (handled by ws-hub) and plain GETs; a state-changing
    // request must carry the key in the Authorization header.
    const readOnly = c.req.method === 'GET' || c.req.method === 'HEAD';
    const token = extractBearer(c.req.header('authorization'), readOnly ? c.req.query('token') : null);
    // VibeMind (#330, Task 17): the handlers see which kind of key this was
    // (auth-context.ts); only the owner key is a human write path.
    // Human presence by origin: x-rowboat-human announces the caller as a
    // program — its runs are unattended and its answers delegated
    // (currentHumanPresent). Any such header counts, whatever its value or
    // spelling (empty, repeated); only its absence leaves the owner key the
    // human. It only lowers; a scoped key is never the human anyway. The
    // live channel (ws-hub.ts) reads it with the same helper.
    const unattended = announcedAsProgram(c.req.header(HUMAN_ABSENT_HEADER));
    if (token && tokenMatches(token, key)) {
      // Fix round 1 (review I-1/I-2): the owner key may lower itself to a
      // restricted caller — the Electron main process does so for calls it
      // forwards from the embed bridge (x-rowboat-principal: restricted).
      // A header can never raise a caller's rights.
      const restricted = c.req.header('x-rowboat-principal') === 'restricted';
      if (restricted) {
        // A lowered owner key carries no brand: its header is never looked at.
        await runWithAuth('scoped', () => next(), { unattended });
        return;
      }
      // VibeMind (active brand): only the full owner key may name the brand a
      // run acts for; every other caller's header is never looked at.
      const organisation = organisationHeader(c.req.header(ORGANISATION_HEADER));
      if (organisation === INVALID_ORGANISATION) {
        // The value is never echoed or logged.
        return c.json({ error: { code: 'invalid_organisation', message: `invalid ${ORGANISATION_HEADER} header` } }, 400);
      }
      await runWithAuth('owner', () => next(), organisation ? { unattended, organisation } : { unattended });
      return;
    }
    const scoped = token ? findScopedKey(token, await loadScopedKeys(opts.workDir)) : null;
    if (!scoped) {
      return c.json({ error: { code: 'unauthorized', message: 'missing or invalid bearer token' } }, 401);
    }
    if (!scopedRouteAllowed(c.req.method, new URL(c.req.url).pathname, scoped.channels)) {
      return c.json({ error: { code: 'forbidden', message: 'key not allowed for this route' } }, 403);
    }
    await runWithAuth('scoped', () => next(), { unattended, pathPrefixes: scoped.pathPrefixes });
  });

  // A scoped key with a path limit (path-scope.ts): every call is checked on
  // its validated arguments against the key's folders before a handler runs.
  app.route('/', createRpcRoutes(opts.handlers, {
    authorizeCall: async (channel, args) => {
      const prefixes = currentPathPrefixes();
      return prefixes ? pathScopeRefusal(channel, args, prefixes, opts.workDir) : null;
    },
  }));
  app.route('/', createWorkspaceRoutes(opts.resolveWorkspacePath));

  const httpServer = createAdaptorServer({ fetch: app.fetch }) as HttpServer;

  try {
    for (let attempt = 0; ; attempt++) {
      const tryPort = startPort + attempt;
      try {
        await listenOnce(httpServer, host, tryPort);
        break;
      } catch (err) {
        const code = (err as NodeJS.ErrnoException).code;
        if (code !== 'EADDRINUSE' || attempt >= PORT_FALLBACK_ATTEMPTS - 1) throw err;
        // Colliding with another rowboat-server means two hosts are live —
        // that must fail loudly, never quietly bind one port over.
        if (tryPort !== 0 && (await isRowboatServer(tryPort))) {
          throw new Error(
            `another rowboat-server is already listening on port ${tryPort} — refusing to start a second instance`,
          );
        }
        console.warn(`[server] port ${tryPort} is taken by another app; trying ${tryPort + 1}`);
      }
    }
  } catch (err) {
    await releaseLock();
    throw err;
  }
  const address = httpServer.address();
  const boundPort = typeof address === 'object' && address ? address.port : startPort;

  const hub = createWsHub();
  setCapabilityTransport({
    request: (capability, payload, opts) => hub.requestCapability(capability, payload, opts),
    broadcast: (capability, payload) => hub.broadcastCapability(capability, payload),
    hasCapableClient: (capability) => hub.hasCapableClient(capability),
  });
  hub.attach(httpServer, {
    serverKey: key,
    serverVersion: opts.serverVersion,
    helloTimeoutMs: opts.helloTimeoutMs,
    allowedHosts,
  });

  const unsubscribers = [
    opts.events.subscribeTurnEvents((e) => hub.handleTurnEvent(e)),
    opts.events.subscribeSessionEvents((e) => hub.broadcast('sessions:events', e)),
    opts.events.subscribeWorkspaceEvents?.((e) => hub.broadcast('workspace:didChange', e)),
    opts.events.subscribeKnowledgeEvents?.(() => hub.broadcast('knowledge:didCommit', {})),
    opts.events.subscribeSpacesEvents?.((e) => hub.broadcast('spaces:events', e)),
    opts.events.subscribeFeedEvents?.((e) => hub.broadcast(e.channel, e.payload)),
    opts.events.subscribeOAuthEvents?.((e) => hub.broadcast('oauth:didConnect', e)),
    opts.events.subscribeComposioEvents?.((e) => hub.broadcast('composio:didConnect', e)),
    opts.events.subscribeChatgptEvents?.((e) => hub.broadcast('chatgpt:statusChanged', e)),
    opts.events.subscribeTerminalEvents?.((e) => hub.broadcast(e.channel, e.payload)),
    opts.events.subscribeTtsChunks?.((e) => hub.broadcast('voice:tts-chunk', e)),
  ];

  return {
    port: boundPort,
    host,
    lanEnabled: config.lanEnabled,
    key,
    hub,
    close: async () => {
      for (const unsub of unsubscribers) unsub?.();
      hub.close();
      // close() alone waits for keep-alive sockets that may never end (the
      // forwarder's fetch pool, idle browser preconnects) — destroy them so
      // shutdown resolves promptly instead of hanging the process.
      await new Promise<void>((resolve) => {
        httpServer.close(() => resolve());
        httpServer.closeIdleConnections();
        httpServer.closeAllConnections();
      });
      await releaseLock();
    },
  };
}
