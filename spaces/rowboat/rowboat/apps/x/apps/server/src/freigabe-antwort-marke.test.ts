// Modified for VibeMind (Flissel/rowboat vibemind): new test module. A run with
// brand markeb stops at a permission question; meanwhile the app switches to
// vibemind, so every later request carries x-vibemind-organisation: vibemind.
// The answer goes straight to the asking run (sessions:respondToPermission ->
// SessionsImpl.respondToPermission -> advanceTurn), not through the message
// queue; the run continues under its own brand from turn_created, whatever
// header the answer carries. A vibemind message queued meanwhile runs only
// afterwards, as its own turn. Real server over loopback, real handlers, a real
// SessionsImpl + TurnRuntime with a scripted model and recording tools (no
// network, no model, no process start).
import fs from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import { afterAll, beforeAll, describe, expect, it } from 'vitest';
import type { JsonValue, ResolvedAgent, ToolDescriptor, TurnEvent } from '@x/shared/dist/turns.js';
import type { z } from 'zod';
import type { RowboatServer } from './server.js';

const workDir = await fs.mkdtemp(path.join(os.tmpdir(), 'rowboat-freigabe-marke-'));
process.env.ROWBOAT_WORKDIR = workDir;

const container = (await import('@x/core/dist/di/container.js')).default;
const { TurnRuntime } = await import('@x/core/dist/runtime/turns/runtime.js');
const { InMemoryTurnRepo } = await import('@x/core/dist/runtime/turns/in-memory-turn-repo.js');
const { TurnRepoContextResolver } = await import('@x/core/dist/runtime/turns/context-resolver.js');
const { SessionsImpl } = await import('@x/core/dist/runtime/sessions/sessions.js');
const { InMemorySessionRepo } = await import('@x/core/dist/runtime/sessions/in-memory-session-repo.js');
type IModelRegistry = import('@x/core/dist/runtime/turns/model-registry.js').IModelRegistry;
type LlmStreamEvent = import('@x/core/dist/runtime/turns/model-registry.js').LlmStreamEvent;
type ToolExecutionContext = import('@x/core/dist/runtime/turns/tool-registry.js').ToolExecutionContext;

type TEvent = z.infer<typeof TurnEvent>;
const HEADER = 'x-vibemind-organisation';

function tool(name: string): z.infer<typeof ToolDescriptor> {
  return { toolId: `test:${name}`, name, description: name, inputSchema: {}, execution: 'sync', requiresHuman: false };
}
// `freigabe` always asks the human; `echo` never does.
const agent: z.infer<typeof ResolvedAgent> = {
  agentId: 'copilot',
  systemPrompt: 'SYS',
  model: { provider: 'fake', model: 'm' },
  tools: [tool('freigabe'), tool('echo')],
};

function respondCall(id: string, name: string) {
  return async function* (): AsyncGenerator<LlmStreamEvent, void, void> {
    yield {
      type: 'completed',
      message: { role: 'assistant', content: [{ type: 'tool-call' as const, toolCallId: id, toolName: name, arguments: {} as JsonValue }] },
      finishReason: 'tool-calls',
      usage: { inputTokens: 1, outputTokens: 1, totalTokens: 2 },
    };
  };
}
function respondText(text: string) {
  return async function* (): AsyncGenerator<LlmStreamEvent, void, void> {
    yield { type: 'completed', message: { role: 'assistant', content: text }, finishReason: 'stop', usage: { inputTokens: 1, outputTokens: 1, totalTokens: 2 } };
  };
}

const script: Array<() => AsyncGenerator<LlmStreamEvent, void, void>> = [];
const models: IModelRegistry = {
  async resolve(descriptor) {
    return {
      descriptor,
      encodeMessages: (messages) => messages as unknown as JsonValue[],
      stream: () => {
        const next = script.shift();
        if (!next) throw new Error('no scripted model call remaining');
        return next();
      },
    };
  },
};

// Every executed tool records the brand its context carries.
const executed: Array<{ turnId: string; tool: string; organisation: string | null }> = [];
const toolRegistry = {
  async resolve(descriptor: z.infer<typeof ToolDescriptor>) {
    return {
      descriptor,
      execute: async (_input: unknown, ctx: ToolExecutionContext) => {
        executed.push({ turnId: ctx.turnId, tool: descriptor.name, organisation: ctx.organisation ?? null });
        return { output: { ok: true }, isError: false };
      },
    };
  },
};

let ids = 0;
const turnRepo = new InMemoryTurnRepo();
const turnRuntime = new TurnRuntime({
  turnRepo,
  idGenerator: { next: async () => `2026-12-16T10-00-00Z-${String(++ids).padStart(7, '0')}-000` },
  clock: { now: () => '2026-12-16T10:00:00Z' },
  agentResolver: { resolve: async () => agent },
  modelRegistry: models,
  toolRegistry: toolRegistry as never,
  contextResolver: new TurnRepoContextResolver({ turnRepo }),
  permissionChecker: {
    check: async (input) => (input.toolName === 'freigabe' ? { required: true as const, request: { tool: 'freigabe' } } : { required: false as const }),
  },
  // autoPermission turns ask the classifier first; deferring leaves the question to the human.
  permissionClassifier: { classify: async (batch) => batch.requests.map((r) => ({ toolCallId: r.toolCallId, decision: 'defer' as const, reason: 'test' })) },
  lifecycleBus: { publish: () => undefined },
  turnEventBus: { publish: () => undefined, subscribe: () => () => undefined, subscribeAll: () => () => undefined },
  usageReporter: { reportModelUsage: () => undefined },
});
let sid = 0;
const sessions = new SessionsImpl({
  sessionRepo: new InMemorySessionRepo(),
  turnRuntime,
  idGenerator: { next: async () => `2026-12-16T09-00-00Z-${String(++sid).padStart(7, '0')}-000` },
  clock: { now: () => '2026-12-16T09:00:00Z' },
  sessionBus: { publish: () => undefined },
});
// awilix resolver object without importing awilix here.
container.register({ sessions: { resolve: () => sessions, isLeakSafe: true } as never });

async function until<T>(probe: () => Promise<T | undefined>, what: string): Promise<T> {
  for (let i = 0; i < 300; i++) {
    const value = await probe();
    if (value !== undefined) return value;
    await new Promise((r) => setTimeout(r, 10));
  }
  throw new Error(`timed out waiting for ${what}`);
}

async function eventsOf(turnId: string): Promise<TEvent[]> {
  return (await sessions.getTurn(turnId)).events as TEvent[];
}

function createdOf(events: TEvent[]) {
  const first = events[0];
  if (first?.type !== 'turn_created') throw new Error('no turn_created');
  return first;
}

describe('permission answer after a brand switch (VibeMind Welle 1c)', () => {
  let server: RowboatServer;
  let base: string;

  beforeAll(async () => {
    const { createRowboatServer } = await import('./server.js');
    const { createCoreRpcHandlers } = await import('./core-deps.js');
    server = await createRowboatServer({
      workDir,
      handlers: createCoreRpcHandlers(),
      events: { subscribeTurnEvents: () => () => undefined, subscribeSessionEvents: () => () => undefined },
      resolveWorkspacePath: (rel) => path.join(workDir, rel),
      serverVersion: 'test',
      port: 0,
    });
    base = `http://127.0.0.1:${server.port}`;
  }, 60_000);

  afterAll(async () => {
    await server?.close();
    await fs.rm(workDir, { recursive: true, force: true });
  });

  // A dead end (the answer waiting on the run that waits on the answer) shows
  // up as this timeout instead of a hanging test.
  const call = async (channel: string, body: unknown, brand: string) => {
    const res = await fetch(`${base}/rpc/${channel}`, {
      method: 'POST',
      headers: { authorization: `Bearer ${server.key}`, 'content-type': 'application/json', [HEADER]: brand },
      body: JSON.stringify(body),
      signal: AbortSignal.timeout(10_000),
    });
    return { status: res.status, json: JSON.parse(await res.text()) as Record<string, unknown> };
  };

  it('the run keeps markeb after the answer under vibemind; the vibemind message runs afterwards as its own turn', async () => {
    script.push(
      respondCall('A', 'freigabe'), // turn 1 (markeb): asks the human
      respondText('fertig'), //         turn 1 after the answer
      respondCall('B', 'echo'), //      turn 2 (vibemind), promoted from the queue
      respondText('fertig'),
    );
    const sessionId = await sessions.createSession({ title: 'Freigabe nach Markenwechsel' });
    const body = (content: string) => ({ sessionId, input: { role: 'user', content }, config: { agent: { agentId: 'copilot' } } });

    const first = await call('sessions:sendOrQueueMessage', body('Video für markeb'), 'markeb');
    expect(first.status).toBe(200);
    const turn1 = await until(async () => (await sessions.getSession(sessionId)).latestTurnId ?? undefined, 'turn 1');
    await until(
      async () => ((await eventsOf(turn1)).some((e) => e.type === 'turn_suspended') ? true : undefined),
      'the permission question',
    );
    expect(createdOf(await eventsOf(turn1)).config.organisation).toBe('markeb');

    // The app switched brands: the next message and the answer carry vibemind.
    const queued = await call('sessions:sendOrQueueMessage', body('jetzt für vibemind'), 'vibemind');
    expect(queued.status).toBe(200);
    expect(queued.json).toMatchObject({ queued: true });

    const answer = await call('sessions:respondToPermission', { turnId: turn1, toolCallId: 'A', decision: 'allow' }, 'vibemind');
    expect(answer.status).toBe(200);

    // The answered run went on and finished under its own brand ...
    const log1 = await eventsOf(turn1);
    expect(log1.some((e) => e.type === 'turn_completed')).toBe(true);
    expect(log1.find((e) => e.type === 'tool_permission_resolved')).toMatchObject({ decision: 'allow', source: 'human' });
    expect(log1.some((e) => e.type === 'input_added')).toBe(false);
    expect(createdOf(log1).config.organisation).toBe('markeb');

    // ... and only then the queued vibemind message ran as its own turn.
    const turn2 = await until(async () => {
      const state = await sessions.getSession(sessionId);
      const id = state.turns[1]?.turnId;
      if (!id) return undefined;
      return (await eventsOf(id)).some((e) => e.type === 'turn_completed') ? id : undefined;
    }, 'turn 2');
    expect(createdOf(await eventsOf(turn2)).config.organisation).toBe('vibemind');
    expect(executed).toEqual([
      { turnId: turn1, tool: 'freigabe', organisation: 'markeb' },
      { turnId: turn2, tool: 'echo', organisation: 'vibemind' },
    ]);
    expect(sessions.listQueued(sessionId)).toEqual([]);
    expect(script).toHaveLength(0);
  }, 30_000);
});
