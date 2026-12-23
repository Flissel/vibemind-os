// Modified for VibeMind (Flissel/rowboat vibemind): new test module. The active
// brand of the surrounding app travels as the request header
// x-vibemind-organisation. Only the full owner key may set it; the send handlers
// mix it into the run's config, and a brand in the request body never reaches
// the core. Real server over loopback, real handlers, a recording sessions stub.
import fs from 'node:fs/promises';
import { request as httpRequest } from 'node:http';
import os from 'node:os';
import path from 'node:path';
import { afterAll, afterEach, beforeAll, describe, expect, it, vi } from 'vitest';
import type { RowboatServer } from './server.js';

const workDir = await fs.mkdtemp(path.join(os.tmpdir(), 'rowboat-organisation-'));
process.env.ROWBOAT_WORKDIR = workDir;

const container = (await import('@x/core/dist/di/container.js')).default;
const { currentHumanPresent, currentOrganisation, runWithAuth } = await import('./auth-context.js');

const HEADER = 'x-vibemind-organisation';
const INVALID = 'Marke B';

type Call = { method: 'sendMessage' | 'sendOrQueueMessage'; config: Record<string, unknown> };
const calls: Call[] = [];
const sessionsStub = {
  listSessions: () => [],
  sendMessage: async (_sessionId: string, _input: unknown, config: Record<string, unknown>) => {
    calls.push({ method: 'sendMessage', config });
    return { turnId: 't1' };
  },
  sendOrQueueMessage: async (_sessionId: string, _input: unknown, config: Record<string, unknown>) => {
    calls.push({ method: 'sendOrQueueMessage', config });
    return { queued: false as const, turnId: 't1' };
  },
};
// awilix resolver object without importing awilix here.
container.register({ sessions: { resolve: () => sessionsStub, isLeakSafe: true } as never });

const message = (config: Record<string, unknown> = {}) => ({
  sessionId: 's1',
  input: { role: 'user', content: 'go' },
  config: { agent: { agentId: 'copilot' }, ...config },
});

describe('auth context: organisation', () => {
  it('is null outside a request', () => {
    expect(currentOrganisation()).toBeNull();
  });

  it('carries the owner request brand', () => {
    expect(runWithAuth('owner', () => currentOrganisation(), { organisation: 'markeb' })).toBe('markeb');
    expect(runWithAuth('owner', () => currentOrganisation())).toBeNull();
  });

  it('never gives a brand to a restricted caller', () => {
    expect(runWithAuth('scoped', () => currentOrganisation(), { organisation: 'markeb' })).toBeNull();
  });

  // Merge with human presence by origin: one store carries both. An owner
  // caller that announced itself as a program keeps its brand but has no human.
  it('carries brand and human presence side by side', () => {
    const read = () => [currentOrganisation(), currentHumanPresent()];
    expect(runWithAuth('owner', read, { unattended: true, organisation: 'markeb' })).toEqual(['markeb', false]);
    expect(runWithAuth('owner', read, { organisation: 'markeb' })).toEqual(['markeb', true]);
    expect(runWithAuth('scoped', read, { unattended: false, organisation: 'markeb' })).toEqual([null, false]);
  });
});

describe('server: header x-vibemind-organisation', () => {
  let server: RowboatServer;
  let base: string;
  let scoped: string;
  let handlers: import('./channels.js').RpcHandlers;

  beforeAll(async () => {
    const { createRowboatServer } = await import('./server.js');
    const { createCoreRpcHandlers } = await import('./core-deps.js');
    const { addScopedKey } = await import('./auth.js');
    scoped = await addScopedKey(workDir, 'marken-bote', ['sessions:sendOrQueueMessage', 'sessions:sendMessage']);
    handlers = createCoreRpcHandlers();
    server = await createRowboatServer({
      workDir,
      handlers,
      events: { subscribeTurnEvents: () => () => undefined, subscribeSessionEvents: () => () => undefined },
      resolveWorkspacePath: (rel) => path.join(workDir, rel),
      serverVersion: 'test',
      port: 0,
    });
    base = `http://127.0.0.1:${server.port}`;
  }, 60_000);

  afterEach(() => {
    calls.length = 0;
    vi.restoreAllMocks();
  });

  afterAll(async () => {
    await server?.close();
    await fs.rm(workDir, { recursive: true, force: true });
  });

  const call = async (channel: string, body: unknown, token: string, headers: Record<string, string> = {}) => {
    const res = await fetch(`${base}/rpc/${channel}`, {
      method: 'POST',
      headers: { ...headers, authorization: `Bearer ${token}`, 'content-type': 'application/json' },
      body: JSON.stringify(body),
    });
    const text = await res.text();
    return { status: res.status, text, json: JSON.parse(text) as { error?: { code?: string } } };
  };

  it('owner key with the header: the core gets config.organisation', async () => {
    const queued = await call('sessions:sendOrQueueMessage', message(), server.key, { [HEADER]: 'markeb' });
    expect(queued.status).toBe(200);
    const direct = await call('sessions:sendMessage', message(), server.key, { [HEADER]: 'markeb' });
    expect(direct.status).toBe(200);
    expect(calls.map((c) => [c.method, c.config.organisation])).toEqual([
      ['sendOrQueueMessage', 'markeb'],
      ['sendMessage', 'markeb'],
    ]);
  });

  it('without the header the config has no organisation field', async () => {
    expect((await call('sessions:sendOrQueueMessage', message(), server.key)).status).toBe(200);
    expect((await call('sessions:sendMessage', message(), server.key)).status).toBe(200);
    expect(calls).toHaveLength(2);
    for (const c of calls) expect('organisation' in c.config, c.method).toBe(false);
  });

  it('an invalid or empty header is 400 invalid_organisation and the core is not called', async () => {
    const logged: string[] = [];
    for (const level of ['log', 'info', 'warn', 'error', 'debug'] as const) {
      vi.spyOn(console, level).mockImplementation((...args: unknown[]) => {
        logged.push(args.map(String).join(' '));
      });
    }
    for (const value of [INVALID, '', '   ', 'markeB', 'a', 'markeb!']) {
      for (const channel of ['sessions:sendOrQueueMessage', 'sessions:sendMessage']) {
        const res = await call(channel, message(), server.key, { [HEADER]: value });
        expect(res.status, `${channel} ${JSON.stringify(value)}`).toBe(400);
        expect(res.json.error?.code).toBe('invalid_organisation');
      }
    }
    // Any RPC request of the owner, not only a send.
    const list = await call('sessions:list', {}, server.key, { [HEADER]: INVALID });
    expect(list.status).toBe(400);
    expect(list.json.error?.code).toBe('invalid_organisation');
    expect(calls).toHaveLength(0);
    expect(logged.join('\n')).not.toContain(INVALID);
  });

  it('a header sent twice is 400', async () => {
    const status = await new Promise<number>((resolve, reject) => {
      const body = JSON.stringify(message());
      const req = httpRequest(
        `${base}/rpc/sessions:sendOrQueueMessage`,
        {
          method: 'POST',
          headers: {
            authorization: `Bearer ${server.key}`,
            'content-type': 'application/json',
            'content-length': Buffer.byteLength(body),
            [HEADER]: ['markeb', 'markeb'],
          },
        },
        (res) => {
          res.resume();
          resolve(res.statusCode ?? 0);
        },
      );
      req.on('error', reject);
      req.end(body);
    });
    expect(status).toBe(400);
    expect(calls).toHaveLength(0);
  });

  it('a valid header on another channel passes', async () => {
    const list = await call('sessions:list', {}, server.key, { [HEADER]: 'markeb' });
    expect(list.status).toBe(200);
  });

  it('a scoped key: the header is not looked at, not even for validity', async () => {
    expect((await call('sessions:sendOrQueueMessage', message(), scoped, { [HEADER]: 'markeb' })).status).toBe(200);
    expect((await call('sessions:sendOrQueueMessage', message(), scoped, { [HEADER]: INVALID })).status).toBe(200);
    expect((await call('sessions:sendMessage', message(), scoped, { [HEADER]: 'markeb' })).status).toBe(200);
    expect(calls).toHaveLength(3);
    for (const c of calls) expect('organisation' in c.config, c.method).toBe(false);
  });

  it('the owner key lowered with x-rowboat-principal: restricted ignores the header', async () => {
    const lowered = { 'x-rowboat-principal': 'restricted' };
    expect((await call('sessions:sendOrQueueMessage', message(), server.key, { ...lowered, [HEADER]: 'markeb' })).status).toBe(200);
    expect((await call('sessions:sendOrQueueMessage', message(), server.key, { ...lowered, [HEADER]: INVALID })).status).toBe(200);
    expect((await call('sessions:sendMessage', message(), server.key, { ...lowered, [HEADER]: 'markeb' })).status).toBe(200);
    expect(calls).toHaveLength(3);
    for (const c of calls) expect('organisation' in c.config, c.method).toBe(false);
  });

  it('an organisation in the request body never reaches the core', async () => {
    const body = message({ organisation: 'acme' });
    expect((await call('sessions:sendOrQueueMessage', body, server.key)).status).toBe(200);
    expect((await call('sessions:sendMessage', body, server.key)).status).toBe(200);
    expect((await call('sessions:sendOrQueueMessage', body, scoped)).status).toBe(200);
    expect((await call('sessions:sendOrQueueMessage', body, server.key, { [HEADER]: 'markeb' })).status).toBe(200);
    expect(calls.map((c) => c.config.organisation)).toEqual([undefined, undefined, undefined, 'markeb']);
    expect(calls.slice(0, 3).every((c) => !('organisation' in c.config))).toBe(true);
  });

  // Merge with human presence by origin: both send handlers carry the brand
  // of the header and humanAvailable of the caller; neither comes from the body.
  it('brand and human presence travel together; humanAvailable never comes from the body', async () => {
    const program = { 'x-rowboat-human': '1' };
    const body = message({ humanAvailable: true, organisation: 'acme' });
    expect((await call('sessions:sendOrQueueMessage', body, server.key, { [HEADER]: 'markeb' })).status).toBe(200);
    expect((await call('sessions:sendMessage', body, server.key, { ...program, [HEADER]: 'markeb' })).status).toBe(200);
    expect((await call('sessions:sendOrQueueMessage', body, server.key, program)).status).toBe(200);
    expect((await call('sessions:sendMessage', body, scoped, { [HEADER]: 'markeb' })).status).toBe(200);
    expect(calls.map((c) => [c.method, c.config.organisation, c.config.humanAvailable])).toEqual([
      ['sendOrQueueMessage', 'markeb', true],
      ['sendMessage', 'markeb', false],
      ['sendOrQueueMessage', undefined, false],
      ['sendMessage', undefined, false],
    ]);
  });

  it('a direct handler call (no request) drops a body organisation', async () => {
    const config = { agent: { agentId: 'copilot' }, organisation: 'acme' } as never;
    await handlers['sessions:sendOrQueueMessage']!({ sessionId: 's1', input: { role: 'user', content: 'go' }, config } as never);
    await handlers['sessions:sendMessage']!({ sessionId: 's1', input: { role: 'user', content: 'go' }, config } as never);
    expect(calls).toHaveLength(2);
    for (const c of calls) expect('organisation' in c.config, c.method).toBe(false);
  });
});
