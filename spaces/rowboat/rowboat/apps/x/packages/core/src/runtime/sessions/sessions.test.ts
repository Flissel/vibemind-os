// Modified for VibeMind (Flissel/rowboat vibemind): SendMessageConfig.channel pass-through (Teil E); human presence by origin.
import { projectSessionComposition } from '../../code-mode/sessions/composition.js';
import { describe, expect, it, vi } from "vitest";
import type { z } from "zod";
import type { SessionBusEvent, SessionEvent } from "@x/shared/dist/sessions.js";
import type {
    ResolvedAgent,
    TurnEvent,
    TurnStreamEvent,
} from "@x/shared/dist/turns.js";
import type {
    CreateTurnInput,
    ITurnRuntime,
    TakeAddedInputs,
    Turn,
    TurnExecution,
    TurnExternalInput,
    TurnOutcome,
} from "../turns/api.js";
import { TurnInputError } from "../turns/api.js";
import { HotStream } from "../turns/stream.js";
import { TurnNotSettledError } from "./api.js";
import { InMemorySessionRepo } from "./in-memory-session-repo.js";
import type { ISessionRepo } from "./repo.js";
import { SessionsImpl } from "./sessions.js";

type TEvent = z.infer<typeof TurnEvent>;

const TS = "2026-07-02T10:00:00Z";
const FIXTURE_MODEL = { provider: "openai", model: "gpt-fixture" };
const FIXTURE_AGENT: z.infer<typeof ResolvedAgent> = {
    agentId: "copilot",
    systemPrompt: "SYS",
    model: FIXTURE_MODEL,
    tools: [],
};

function user(text: string) {
    return { role: "user" as const, content: text };
}

function assistantText(text: string) {
    return { role: "assistant" as const, content: text };
}

function completedOutcome(): TurnOutcome {
    return {
        status: "completed",
        output: assistantText("ok"),
        finishReason: "stop",
        usage: {},
    };
}

function createdEvent(turnId: string, input: CreateTurnInput): TEvent {
    return {
        type: "turn_created",
        schemaVersion: 1,
        turnId,
        ts: TS,
        sessionId: input.sessionId ?? null,
        agent: { requested: input.agent, resolved: FIXTURE_AGENT },
        context: input.context,
        input: input.input,
        analytics: input.analytics,
        config: {
            autoPermission: input.config.autoPermission ?? false,
            humanAvailable: input.config.humanAvailable,
            maxModelCalls: input.config.maxModelCalls ?? 20,
            ...(input.config.channel ? { channel: input.config.channel } : {}),
            ...(input.config.organisation ? { organisation: input.config.organisation } : {}),
        },
    };
}

// Minimal valid event logs reducing to each turn status.
function turnLog(
    turnId: string,
    sessionId: string,
    status: "idle" | "completed" | "failed" | "cancelled" | "suspended",
): TEvent[] {
    const created: TEvent = createdEvent(turnId, {
        agent: { agentId: "copilot" },
        sessionId,
        context: [],
        input: user("hi"),
        config: { humanAvailable: true },
    });
    const requested: TEvent = {
        type: "model_call_requested",
        turnId,
        ts: TS,
        modelCallIndex: 0,
        request: { messages: ['input'], parameters: {} },
    };
    switch (status) {
        case "idle":
            return [created];
        case "completed":
            return [
                created,
                requested,
                {
                    type: "model_call_completed",
                    turnId,
                    ts: TS,
                    modelCallIndex: 0,
                    message: assistantText("ok"),
                    finishReason: "stop",
                    usage: {},
                },
                {
                    type: "turn_completed",
                    turnId,
                    ts: TS,
                    output: assistantText("ok"),
                    finishReason: "stop",
                    usage: {},
                },
            ];
        case "failed":
            return [
                created,
                requested,
                { type: "model_call_failed", turnId, ts: TS, modelCallIndex: 0, error: "boom" },
                { type: "turn_failed", turnId, ts: TS, error: "boom", usage: {} },
            ];
        case "cancelled":
            return [
                created,
                { type: "turn_cancelled", turnId, ts: TS, usage: {} },
            ];
        case "suspended":
            return [
                created,
                requested,
                {
                    type: "model_call_completed",
                    turnId,
                    ts: TS,
                    modelCallIndex: 0,
                    message: {
                        role: "assistant",
                        content: [
                            {
                                type: "tool-call",
                                toolCallId: "B",
                                toolName: "fetch",
                                arguments: {},
                            },
                        ],
                    },
                    finishReason: "tool-calls",
                    usage: {},
                },
                {
                    type: "tool_invocation_requested",
                    turnId,
                    ts: TS,
                    toolCallId: "B",
                    toolId: "tool.fetch",
                    toolName: "fetch",
                    execution: "async",
                    input: {},
                },
                {
                    type: "turn_suspended",
                    turnId,
                    ts: TS,
                    pendingPermissions: [],
                    pendingAsyncTools: [
                        { toolCallId: "B", toolId: "tool.fetch", toolName: "fetch", input: {} },
                    ],
                    usage: {},
                },
            ];
    }
}

type AdvanceScript = (call: {
    turnId: string;
    input?: TurnExternalInput;
    signal?: AbortSignal;
}) =>
    | { events?: TurnStreamEvent[]; outcome: TurnOutcome }
    | { error: unknown }
    | { untilAbort: true }
    | { pending: Promise<TurnOutcome> };

class FakeTurnRuntime implements ITurnRuntime {
    createTurnInputs: CreateTurnInput[] = [];
    advanceCalls: Array<{
        turnId: string;
        input?: TurnExternalInput;
        takeInputs?: TakeAddedInputs;
    }> = [];
    logs = new Map<string, TEvent[]>();
    createError?: Error;
    script?: AdvanceScript;
    // When set, session turns get an inherited agent snapshot (like the real
    // runtime does for identical predecessors).
    inheritSnapshots = false;
    private n = 0;

    async createTurn(input: CreateTurnInput): Promise<string> {
        if (this.createError) {
            throw this.createError;
        }
        this.createTurnInputs.push(input);
        this.n += 1;
        const turnId = `2026-07-02T10-00-00Z-${String(this.n).padStart(7, "0")}-000`;
        const created = createdEvent(turnId, input);
        if (
            this.inheritSnapshots &&
            created.type === "turn_created" &&
            !Array.isArray(input.context)
        ) {
            created.agent = {
                ...created.agent,
                resolved: {
                    agentId: FIXTURE_AGENT.agentId,
                    model: FIXTURE_MODEL,
                    inheritedFrom: input.context.previousTurnId,
                },
            };
        }
        this.logs.set(turnId, [created]);
        return turnId;
    }

    advanceTurn(
        turnId: string,
        input?: TurnExternalInput,
        options?: { signal?: AbortSignal; takeInputs?: TakeAddedInputs },
    ): TurnExecution {
        this.advanceCalls.push({ turnId, input, takeInputs: options?.takeInputs });
        const stream = new HotStream<TurnStreamEvent, TurnOutcome>();
        const result = this.script?.({ turnId, input, signal: options?.signal }) ?? {
            outcome: completedOutcome(),
        };
        if ("error" in result) {
            stream.fail(result.error);
        } else if ("pending" in result) {
            void result.pending.then(
                (outcome) => stream.end(outcome),
                (error: unknown) => stream.fail(error),
            );
        } else if ("untilAbort" in result) {
            const signal = options?.signal;
            if (!signal) {
                throw new Error("untilAbort script requires a signal");
            }
            const finish = () => stream.end({ status: "cancelled", usage: {} });
            if (signal.aborted) {
                finish();
            } else {
                signal.addEventListener("abort", finish, { once: true });
            }
        } else {
            for (const event of result.events ?? []) {
                stream.push(event);
            }
            stream.end(result.outcome);
        }
        return { events: stream.events, outcome: stream.outcome };
    }

    async getTurn(turnId: string): Promise<Turn> {
        const log = this.logs.get(turnId);
        if (!log) {
            throw new Error(`turn not found: ${turnId}`);
        }
        return { turnId, events: structuredClone(log) };
    }

    async deleteTurn(turnId: string): Promise<void> {
        this.logs.delete(turnId);
    }

    setLog(turnId: string, events: TEvent[]): void {
        this.logs.set(turnId, events);
    }
}

class RecordingBus {
    events: SessionBusEvent[] = [];
    publish(event: SessionBusEvent): void {
        this.events.push(event);
    }
}

class FakeIdGen {
    private n = 0;
    async next(): Promise<string> {
        this.n += 1;
        return `2026-07-02T09-00-00Z-${String(this.n).padStart(7, "0")}-000`;
    }
}

class FakeClock {
    now(): string {
        return TS;
    }
}

// Wrapper to simulate a crash between turn-file creation and session append.
class FlakySessionRepo implements ISessionRepo {
    failNextAppend = false;
    constructor(private readonly inner: InMemorySessionRepo) {}
    create(event: Parameters<InMemorySessionRepo["create"]>[0]) {
        return this.inner.create(event);
    }
    read(sessionId: string) {
        return this.inner.read(sessionId);
    }
    async append(
        sessionId: string,
        events: Array<z.infer<typeof SessionEvent>>,
    ): Promise<void> {
        if (this.failNextAppend) {
            this.failNextAppend = false;
            throw new Error("disk full");
        }
        return this.inner.append(sessionId, events);
    }
    withLock<T>(sessionId: string, fn: () => Promise<T>): Promise<T> {
        return this.inner.withLock(sessionId, fn);
    }
    listSessionIds() {
        return this.inner.listSessionIds();
    }
    delete(sessionId: string) {
        return this.inner.delete(sessionId);
    }
}

function makeSessions(opts: { sessionCompositionPins?: ConstructorParameters<typeof SessionsImpl>[0]['sessionCompositionPins']; repo?: ISessionRepo; fake?: FakeTurnRuntime; beforeSessionStart?: (id: string) => Promise<void> } = {}) {
    const repo = opts.repo ?? new InMemorySessionRepo();
    const fake = opts.fake ?? new FakeTurnRuntime();
    const bus = new RecordingBus();
    const sessions = new SessionsImpl({
        sessionRepo: repo,
        turnRuntime: fake,
        idGenerator: new FakeIdGen(),
        clock: new FakeClock(),
        sessionBus: bus,
        beforeSessionStart: opts.beforeSessionStart,
        sessionCompositionPins: opts.sessionCompositionPins,
    });
    return { sessions, repo, fake, bus };
}

const flush = () => new Promise<void>((resolve) => setTimeout(resolve, 0));

describe("createSession and listing", () => {
    it("persists session_created and publishes an index entry with status none", async () => {
        const { sessions, repo, bus } = makeSessions();
        const sessionId = await sessions.createSession({ title: "My chat" });
        const events = await (repo as InMemorySessionRepo).read(sessionId);
        expect(events).toEqual([
            expect.objectContaining({
                type: "session_created",
                schemaVersion: 1,
                sessionId,
                title: "My chat",
            }),
        ]);
        expect(sessions.listSessions()).toEqual([
            expect.objectContaining({
                sessionId,
                title: "My chat",
                turnCount: 0,
                latestTurnStatus: "none",
            }),
        ]);
        expect(bus.events).toEqual([
            expect.objectContaining({ kind: "index-changed", sessionId }),
        ]);
    });

    it("stamps a session origin on session_created and folds it into the index entry", async () => {
        const { sessions, repo } = makeSessions();
        const origin = {
            kind: "space_thread" as const,
            orgId: "org-1",
            spaceId: "space-1",
            threadRootId: "root-1",
            spaceName: "Roadboard",
        };
        const sessionId = await sessions.createSession({ title: "SSO first?", origin });
        const [created] = await (repo as InMemorySessionRepo).read(sessionId);
        expect(created).toEqual(expect.objectContaining({ type: "session_created", origin }));
        expect(sessions.listSessions()).toEqual([
            expect.objectContaining({ sessionId, title: "SSO first?", origin }),
        ]);
    });
});

// VibeMind Teil E: a completed log whose turn ran as a channel run.
function channelLog(turnId: string, sessionId: string): TEvent[] {
    const log = turnLog(turnId, sessionId, "completed");
    const created = log[0] as Extract<TEvent, { type: "turn_created" }>;
    log[0] = { ...created, config: { ...created.config, channel: { readOnlyMcpTools: [] } } };
    return log;
}

describe("sendMessage (13.3)", () => {
    // Modified for VibeMind (Flissel/rowboat vibemind): channel flag pass-through (Teil E).
    it("passes the channel-run restriction to the turn; omits it otherwise", async () => {
        const { sessions, fake } = makeSessions();
        const sessionId = await sessions.createSession();
        await sessions.sendMessage(sessionId, user("hi"), {
            agent: { agentId: "copilot" },
            autoPermission: true,
            channel: { readOnlyMcpTools: ["wissen"] },
        });
        expect(fake.createTurnInputs[0].config).toEqual({
            humanAvailable: true,
            autoPermission: true,
            channel: { readOnlyMcpTools: ["wissen"] },
        });
    });

    // VibeMind Welle 1c: the surrounding app's active brand rides on the turn.
    it("passes the message's organisation to the turn; omits it otherwise", async () => {
        const { sessions, fake } = makeSessions();
        const sessionId = await sessions.createSession();
        const first = await sessions.sendMessage(sessionId, user("hi"), {
            agent: { agentId: "copilot" },
            autoPermission: true,
            organisation: "markeb",
        });
        expect(fake.createTurnInputs[0].config).toEqual({
            humanAvailable: true,
            autoPermission: true,
            organisation: "markeb",
        });
        fake.setLog(first.turnId, turnLog(first.turnId, sessionId, "completed"));
        // No inheritance between turns of a session: a message without a
        // brand starts a turn without one.
        await sessions.sendMessage(sessionId, user("again"), {
            agent: { agentId: "copilot" },
            autoPermission: true,
        });
        expect(fake.createTurnInputs[1].config).toEqual({
            humanAvailable: true,
            autoPermission: true,
        });
    });

    it("a desktop turn right after a channel turn runs without automatic permission", async () => {
        const { sessions, fake } = makeSessions();
        const sessionId = await sessions.createSession();
        const first = await sessions.sendMessage(sessionId, user("from telegram"), {
            agent: { agentId: "copilot" },
            autoPermission: true,
            channel: { readOnlyMcpTools: [] },
        });
        fake.setLog(first.turnId, channelLog(first.turnId, sessionId));
        const second = await sessions.sendMessage(sessionId, user("from desktop"), {
            agent: { agentId: "copilot" },
            autoPermission: true,
        });
        expect(fake.createTurnInputs[1].config).toEqual({
            humanAvailable: true,
            autoPermission: false,
        });
        fake.setLog(second.turnId, turnLog(second.turnId, sessionId, "completed"));
        // Only the turn directly after the channel turn is downgraded.
        await sessions.sendMessage(sessionId, user("again"), {
            agent: { agentId: "copilot" },
            autoPermission: true,
        });
        expect(fake.createTurnInputs[2].config).toEqual({
            humanAvailable: true,
            autoPermission: true,
        });
    });

    it("a channel turn after a channel turn keeps its own settings", async () => {
        const { sessions, fake } = makeSessions();
        const sessionId = await sessions.createSession();
        const channelConfig = {
            agent: { agentId: "copilot" },
            autoPermission: true,
            channel: { readOnlyMcpTools: [] },
        };
        const one = await sessions.sendMessage(sessionId, user("one"), channelConfig);
        fake.setLog(one.turnId, channelLog(one.turnId, sessionId));
        await sessions.sendMessage(sessionId, user("two"), channelConfig);
        expect(fake.createTurnInputs[1].config).toMatchObject({ autoPermission: true });
    });

    it("first message: inline empty context, config on the turn, denormalized ref, default title", async () => {
        const { sessions, repo, fake } = makeSessions();
        const sessionId = await sessions.createSession();
        const { turnId } = await sessions.sendMessage(sessionId, user("Fix the bug in parser"), {
            agent: { agentId: "copilot", overrides: { model: { provider: "x", model: "y" } } },
            useCase: "todo_item_agent",
            subUseCase: "manual",
            autoPermission: true,
            maxModelCalls: 5,
        });

        expect(fake.createTurnInputs[0]).toEqual({
            agent: { agentId: "copilot", overrides: { model: { provider: "x", model: "y" } } },
            sessionId,
            context: [],
            input: user("Fix the bug in parser"),
            analytics: {
                useCase: "todo_item_agent",
                subUseCase: "manual",
            },
            config: { humanAvailable: true, autoPermission: true, maxModelCalls: 5 },
        });

        const events = await (repo as InMemorySessionRepo).read(sessionId);
        expect(events[1]).toEqual(
            expect.objectContaining({
                type: "turn_appended",
                turnId,
                sessionSeq: 1,
                agentId: "copilot",
                model: FIXTURE_MODEL, // resolved, not requested override input
            }),
        );
        expect(events[2]).toEqual(
            expect.objectContaining({
                type: "title_changed",
                title: "Fix the bug in parser",
            }),
        );
        expect(fake.advanceCalls).toEqual([
            { turnId, input: undefined, takeInputs: expect.any(Function) },
        ]);
    });

    it("subsequent messages reference the latest turn and skip the title", async () => {
        const { sessions, repo, fake } = makeSessions();
        const sessionId = await sessions.createSession();
        const first = await sessions.sendMessage(sessionId, user("one"), {
            agent: { agentId: "copilot" },
        });
        fake.setLog(first.turnId, turnLog(first.turnId, sessionId, "completed"));

        const second = await sessions.sendMessage(sessionId, user("two"), {
            agent: { agentId: "copilot" },
        });
        expect(fake.createTurnInputs[1].context).toEqual({
            previousTurnId: first.turnId,
        });
        const events = await (repo as InMemorySessionRepo).read(sessionId);
        const appends = events.filter((e) => e.type === "turn_appended");
        expect(appends.map((e) => (e.type === "turn_appended" ? e.sessionSeq : 0))).toEqual([1, 2]);
        expect(appends[1]).toEqual(
            expect.objectContaining({ turnId: second.turnId }),
        );
        expect(events.filter((e) => e.type === "title_changed")).toHaveLength(1);
    });

    it("rejects while the latest turn is idle or suspended; allows all terminal statuses", async () => {
        const { sessions, fake } = makeSessions();
        const sessionId = await sessions.createSession();
        const { turnId } = await sessions.sendMessage(sessionId, user("one"), {
            agent: { agentId: "copilot" },
        });

        for (const status of ["idle", "suspended"] as const) {
            fake.setLog(turnId, turnLog(turnId, sessionId, status));
            const attempt = sessions.sendMessage(sessionId, user("nope"), {
                agent: { agentId: "copilot" },
            });
            await expect(attempt).rejects.toThrowError(TurnNotSettledError);
            await expect(attempt).rejects.toMatchObject({
                sessionId,
                turnId,
                turnStatus: status,
            });
        }

        let latest = turnId;
        for (const status of ["completed", "failed", "cancelled"] as const) {
            fake.setLog(latest, turnLog(latest, sessionId, status));
            const result = await sessions.sendMessage(sessionId, user(`after ${status}`), {
                agent: { agentId: "copilot" },
            });
            latest = result.turnId;
        }
    });

    it("denormalizes the model correctly for inherited agent snapshots", async () => {
        const { sessions, repo, fake } = makeSessions();
        fake.inheritSnapshots = true;
        const sessionId = await sessions.createSession();
        const first = await sessions.sendMessage(sessionId, user("one"), {
            agent: { agentId: "copilot" },
        });
        fake.setLog(first.turnId, turnLog(first.turnId, sessionId, "completed"));

        const second = await sessions.sendMessage(sessionId, user("two"), {
            agent: { agentId: "copilot" },
        });
        // The second turn's created event carries an inherited snapshot; the
        // session still denormalizes the concrete model onto turn_appended,
        // and status derivation reduces the inherited log fine.
        const created = fake.logs.get(second.turnId)?.[0];
        expect(
            created?.type === "turn_created" && "inheritedFrom" in created.agent.resolved,
        ).toBe(true);
        const events = await (repo as InMemorySessionRepo).read(sessionId);
        const appended = events.filter((e) => e.type === "turn_appended");
        expect(appended[1]).toMatchObject({ model: FIXTURE_MODEL });
        expect(sessions.listSessions()[0].lastModel).toEqual(FIXTURE_MODEL);
    });

    it("serializes concurrent sends: exactly one wins", async () => {
        const { sessions, repo } = makeSessions();
        const sessionId = await sessions.createSession();
        const results = await Promise.allSettled([
            sessions.sendMessage(sessionId, user("a"), { agent: { agentId: "copilot" } }),
            sessions.sendMessage(sessionId, user("b"), { agent: { agentId: "copilot" } }),
        ]);
        expect(results.filter((r) => r.status === "fulfilled")).toHaveLength(1);
        const rejected = results.find((r) => r.status === "rejected");
        expect((rejected as PromiseRejectedResult).reason).toBeInstanceOf(
            TurnNotSettledError,
        );
        const events = await (repo as InMemorySessionRepo).read(sessionId);
        expect(events.filter((e) => e.type === "turn_appended")).toHaveLength(1);
    });
});

describe("write ordering and crash simulation (13.4)", () => {
    it("a failed session append leaves a benign orphan turn and no advance; retry works", async () => {
        const inner = new InMemorySessionRepo();
        const flaky = new FlakySessionRepo(inner);
        const { sessions, fake } = makeSessions({ repo: flaky });
        const sessionId = await sessions.createSession();

        flaky.failNextAppend = true;
        await expect(
            sessions.sendMessage(sessionId, user("one"), { agent: { agentId: "copilot" } }),
        ).rejects.toThrowError("disk full");

        // Turn file exists (orphan), session unchanged, nothing advanced.
        expect(fake.logs.size).toBe(1);
        expect(fake.advanceCalls).toHaveLength(0);
        expect(await inner.read(sessionId)).toHaveLength(1);

        // Retry produces a fresh turn at sessionSeq 1.
        const { turnId } = await sessions.sendMessage(sessionId, user("one again"), {
            agent: { agentId: "copilot" },
        });
        const events = await inner.read(sessionId);
        expect(events.filter((e) => e.type === "turn_appended")).toEqual([
            expect.objectContaining({ turnId, sessionSeq: 1 }),
        ]);
    });

    it("a failed createTurn leaves the session untouched", async () => {
        const { sessions, repo, fake } = makeSessions();
        const sessionId = await sessions.createSession();
        fake.createError = new Error("agent resolution failed");
        await expect(
            sessions.sendMessage(sessionId, user("one"), { agent: { agentId: "ghost" } }),
        ).rejects.toThrowError("agent resolution failed");
        expect(await (repo as InMemorySessionRepo).read(sessionId)).toHaveLength(1);
        expect(fake.advanceCalls).toHaveLength(0);
    });
});

describe("external input routing (13.5)", () => {
    async function setupSuspended() {
        const fixture = makeSessions();
        const sessionId = await fixture.sessions.createSession();
        const { turnId } = await fixture.sessions.sendMessage(sessionId, user("go"), {
            agent: { agentId: "copilot" },
        });
        fixture.fake.setLog(turnId, turnLog(turnId, sessionId, "suspended"));
        fixture.fake.advanceCalls.length = 0;
        return { ...fixture, sessionId, turnId };
    }

    it("respondToPermission advances with a permission_decision input", async () => {
        const { sessions, fake, turnId } = await setupSuspended();
        await sessions.respondToPermission(turnId, "tc1", "allow", { scope: "once" }, "human");
        expect(fake.advanceCalls).toEqual([
            {
                turnId,
                input: {
                    type: "permission_decision",
                    toolCallId: "tc1",
                    decision: "allow",
                    metadata: { scope: "once" },
                    answeredBy: "human",
                },
                takeInputs: expect.any(Function),
            },
        ]);
    });

    // VibeMind #330 (Task 17 fix round 1): who answered reaches the runtime.
    it("respondToPermission passes a delegated answer through as answeredBy", async () => {
        const { sessions, fake, turnId } = await setupSuspended();
        await sessions.respondToPermission(turnId, "tc1", "deny", undefined, "delegated");
        expect(fake.advanceCalls).toEqual([
            {
                turnId,
                input: { type: "permission_decision", toolCallId: "tc1", decision: "deny", answeredBy: "delegated" },
                takeInputs: expect.any(Function),
            },
        ]);
    });

    // Task 17 fix round 3 (review m-1): answeredBy has no default; a call that
    // does not say who answered reaches the runtime as delegated.
    it("respondToPermission without answeredBy passes delegated", async () => {
        const { sessions, fake, turnId } = await setupSuspended();
        await sessions.respondToPermission(turnId, "tc1", "allow", undefined, undefined as unknown as "human");
        expect(fake.advanceCalls).toMatchObject([
            { turnId, input: { type: "permission_decision", toolCallId: "tc1", decision: "allow", answeredBy: "delegated" } },
        ]);
    });

    it("respondToAskHuman is a dedicated async_tool_result wrapper", async () => {
        const { sessions, fake, turnId } = await setupSuspended();
        await sessions.respondToAskHuman(turnId, "B", "the answer is 42");
        expect(fake.advanceCalls).toEqual([
            {
                turnId,
                input: {
                    type: "async_tool_result",
                    toolCallId: "B",
                    result: { output: "the answer is 42", isError: false },
                },
                takeInputs: expect.any(Function),
            },
        ]);
    });

    // VibeMind (human presence by origin): only a human answers an ask-human
    // question. A delegated answer is refused and never reaches the turn.
    it("respondToAskHuman refuses a delegated answer; the turn never sees it", async () => {
        const { sessions, fake, turnId } = await setupSuspended();
        await expect(
            sessions.respondToAskHuman(turnId, "B", "the answer is 42", "delegated"),
        ).rejects.toThrow(/only a human/i);
        expect(fake.advanceCalls).toEqual([]);
    });

    it("respondToAskHuman with an explicit human answer advances as before", async () => {
        const { sessions, fake, turnId } = await setupSuspended();
        await sessions.respondToAskHuman(turnId, "B", "the answer is 42", "human");
        expect(fake.advanceCalls).toMatchObject([
            {
                turnId,
                input: {
                    type: "async_tool_result",
                    toolCallId: "B",
                    result: { output: "the answer is 42", isError: false },
                },
            },
        ]);
    });

    it("deliverAsyncToolResult passes the result through verbatim", async () => {
        const { sessions, fake, turnId } = await setupSuspended();
        await sessions.deliverAsyncToolResult(turnId, "B", {
            output: { rows: 3 },
            isError: false,
        });
        expect(fake.advanceCalls[0].input).toEqual({
            type: "async_tool_result",
            toolCallId: "B",
            result: { output: { rows: 3 }, isError: false },
        });
    });

    it("turn-runtime input rejections pass through", async () => {
        const { sessions, fake, turnId } = await setupSuspended();
        fake.script = () => ({ error: new TurnInputError("no pending async tool call X") });
        await expect(
            sessions.deliverAsyncToolResult(turnId, "X", { output: "x", isError: false }),
        ).rejects.toThrowError(TurnInputError);
    });
});

describe("stopTurn and resumeTurn", () => {
    it("aborts an actively running advance instead of issuing a cancel input", async () => {
        const { sessions, fake } = makeSessions();
        fake.script = () => ({ untilAbort: true });
        const sessionId = await sessions.createSession();
        const { turnId } = await sessions.sendMessage(sessionId, user("go"), {
            agent: { agentId: "copilot" },
        });
        expect(fake.advanceCalls).toHaveLength(1);
        await sessions.stopTurn(turnId);
        // No second advance: the running invocation's signal was aborted.
        expect(fake.advanceCalls).toHaveLength(1);
    });

    it("cancels an at-rest turn through a cancel input", async () => {
        const { sessions, fake } = makeSessions();
        const sessionId = await sessions.createSession();
        const { turnId } = await sessions.sendMessage(sessionId, user("go"), {
            agent: { agentId: "copilot" },
        });
        await flush();
        fake.setLog(turnId, turnLog(turnId, sessionId, "suspended"));
        fake.advanceCalls.length = 0;
        await sessions.stopTurn(turnId, "user stop");
        expect(fake.advanceCalls).toEqual([
            {
                turnId,
                input: { type: "cancel", reason: "user stop" },
                takeInputs: expect.any(Function),
            },
        ]);
    });

    it("resumeTurn re-enters the latest turn with no input", async () => {
        const { sessions, fake } = makeSessions();
        const sessionId = await sessions.createSession();
        const { turnId } = await sessions.sendMessage(sessionId, user("go"), {
            agent: { agentId: "copilot" },
        });
        await flush();
        fake.advanceCalls.length = 0;
        await sessions.resumeTurn(sessionId);
        expect(fake.advanceCalls).toEqual([
            { turnId, input: undefined, takeInputs: expect.any(Function) },
        ]);
    });

    // VibeMind (human presence by origin): a caller that is not the human
    // resumes only an unattended turn. The turn's humanAvailable is read from
    // its turn_created, the same source steering reads.
    describe("resumeTurn by a caller that is not the human", () => {
        async function idleTurn(humanAvailable: boolean | undefined) {
            const { sessions, fake } = makeSessions();
            const sessionId = await sessions.createSession();
            const { turnId } = await sessions.sendMessage(sessionId, user("go"), {
                agent: { agentId: "copilot" },
                ...(humanAvailable === undefined ? {} : { humanAvailable }),
            });
            await flush();
            fake.advanceCalls.length = 0;
            return { sessions, fake, sessionId, turnId };
        }

        it("is refused for an attended turn; nothing advances", async () => {
            const { sessions, fake, sessionId } = await idleTurn(true);
            await expect(sessions.resumeTurn(sessionId, "delegated")).rejects.toThrowError(
                /only a human/i,
            );
            expect(fake.advanceCalls).toEqual([]);
        });

        it("is refused for a turn attended by default", async () => {
            const { sessions, fake, sessionId } = await idleTurn(undefined);
            await expect(sessions.resumeTurn(sessionId, "delegated")).rejects.toThrowError(
                /only a human/i,
            );
            expect(fake.advanceCalls).toEqual([]);
        });

        it("is refused when the turn's attendance cannot be read", async () => {
            const { sessions, fake, sessionId, turnId } = await idleTurn(false);
            fake.logs.delete(turnId);
            await expect(sessions.resumeTurn(sessionId, "delegated")).rejects.toThrowError(
                /only a human/i,
            );
            expect(fake.advanceCalls).toEqual([]);
        });

        it("resumes an unattended turn", async () => {
            const { sessions, fake, sessionId, turnId } = await idleTurn(false);
            await sessions.resumeTurn(sessionId, "delegated");
            expect(fake.advanceCalls).toEqual([
                { turnId, input: undefined, takeInputs: expect.any(Function) },
            ]);
        });

        it("the human resumes an attended turn as before", async () => {
            const { sessions, fake, sessionId, turnId } = await idleTurn(true);
            await sessions.resumeTurn(sessionId, "human");
            expect(fake.advanceCalls).toEqual([
                { turnId, input: undefined, takeInputs: expect.any(Function) },
            ]);
        });
    });

    it("resumeTurn on a session with no turns throws", async () => {
        const { sessions } = makeSessions();
        const sessionId = await sessions.createSession();
        await expect(sessions.resumeTurn(sessionId)).rejects.toThrowError(
            /no turns to resume/,
        );
    });

    it("aborts every live advance when a turn has concurrent invocations", async () => {
        // A suspended turn with two pending externals gets a permission
        // response (advance 1, running) and an async result (advance 2,
        // queued on the turn lock in the real runtime). Stop must abort
        // both — aborting only the latest leaves the first streaming.
        const { sessions, fake } = makeSessions();
        const signals: AbortSignal[] = [];
        fake.script = ({ signal }) => {
            signals.push(signal as AbortSignal);
            return { untilAbort: true };
        };
        const sessionId = await sessions.createSession();
        const { turnId } = await sessions.sendMessage(sessionId, user("go"), {
            agent: { agentId: "copilot" },
        });
        const delivery = sessions
            .deliverAsyncToolResult(turnId, "B", { output: "done", isError: false })
            .catch(() => undefined);
        await flush();
        expect(fake.advanceCalls).toHaveLength(2);
        await sessions.stopTurn(turnId);
        await delivery;
        expect(signals.map((s) => s.aborted)).toEqual([true, true]);
        // Abort path only — no third advance carrying a cancel input.
        expect(fake.advanceCalls).toHaveLength(2);
    });

    it("an earlier advance settling does not untrack a later one", async () => {
        // Advance 1 settles while advance 2 is still live. Its cleanup must
        // remove only its own entry: stop must still find and abort
        // advance 2 instead of falling back to a cancel input.
        const { sessions, fake } = makeSessions();
        let releaseFirst!: (outcome: TurnOutcome) => void;
        const firstOutcome = new Promise<TurnOutcome>((resolve) => {
            releaseFirst = resolve;
        });
        const signals: AbortSignal[] = [];
        fake.script = ({ signal }) => {
            signals.push(signal as AbortSignal);
            if (signals.length === 1) {
                return { pending: firstOutcome };
            }
            if (signals.length === 2) {
                return { untilAbort: true };
            }
            // A cancel-input advance would land here; it must never happen.
            return { outcome: completedOutcome() };
        };
        const sessionId = await sessions.createSession();
        const { turnId } = await sessions.sendMessage(sessionId, user("go"), {
            agent: { agentId: "copilot" },
        });
        const delivery = sessions
            .deliverAsyncToolResult(turnId, "B", { output: "done", isError: false })
            .catch(() => undefined);
        await flush();
        releaseFirst(completedOutcome());
        await flush();
        await sessions.stopTurn(turnId);
        await delivery;
        expect(signals).toHaveLength(2);
        expect(signals[1].aborted).toBe(true);
        expect(fake.advanceCalls).toHaveLength(2);
    });

    it("treats a cancel input that lost the race with a settle as a successful stop", async () => {
        const { sessions, fake } = makeSessions();
        const sessionId = await sessions.createSession();
        const { turnId } = await sessions.sendMessage(sessionId, user("go"), {
            agent: { agentId: "copilot" },
        });
        await flush();
        fake.setLog(turnId, turnLog(turnId, sessionId, "completed"));
        fake.script = () => ({
            error: new TurnInputError(`turn ${turnId} is terminal; input rejected`),
        });
        await expect(sessions.stopTurn(turnId)).resolves.toEqual({
            dequeued: [],
        });
    });

    it("rethrows a cancel-input rejection when the turn is not terminal", async () => {
        const { sessions, fake } = makeSessions();
        const sessionId = await sessions.createSession();
        const { turnId } = await sessions.sendMessage(sessionId, user("go"), {
            agent: { agentId: "copilot" },
        });
        await flush();
        fake.setLog(turnId, turnLog(turnId, sessionId, "suspended"));
        fake.script = () => ({
            error: new TurnInputError("no pending async tool call B"),
        });
        await expect(sessions.stopTurn(turnId)).rejects.toThrowError(
            /no pending async tool call/,
        );
    });
});

describe("event forwarding and index maintenance (13.6, 13.7)", () => {
    it("drains the execution stream and publishes only index updates", async () => {
        // Live turn delivery is the turn event bus's job (published by the
        // runtime itself); the session bus carries index changes only. The
        // stream must still be consumed so it never buffers until settle.
        const { sessions, fake, bus } = makeSessions();
        const streamed: TurnStreamEvent[] = [
            { type: "text_delta", turnId: "x", modelCallIndex: 0, delta: "he" },
            { type: "text_delta", turnId: "x", modelCallIndex: 0, delta: "y" },
        ];
        fake.script = () => ({ events: streamed, outcome: completedOutcome() });
        const sessionId = await sessions.createSession();
        await sessions.sendMessage(sessionId, user("go"), {
            agent: { agentId: "copilot" },
        });
        await flush();
        expect(bus.events.length).toBeGreaterThan(0);
        expect(bus.events.every((e) => e.kind === "index-changed")).toBe(true);
    });

    it("outcome settlement updates the index entry's latest turn status", async () => {
        const { sessions, fake, bus } = makeSessions();
        fake.script = () => ({
            outcome: {
                status: "suspended",
                pendingPermissions: [],
                pendingAsyncTools: [
                    { toolCallId: "B", toolId: "tool.fetch", toolName: "fetch", input: {} },
                ],
                usage: {},
            },
        });
        const sessionId = await sessions.createSession();
        await sessions.sendMessage(sessionId, user("go"), {
            agent: { agentId: "copilot" },
        });
        await flush();
        expect(sessions.listSessions()[0].latestTurnStatus).toBe("suspended");
        const last = bus.events[bus.events.length - 1];
        expect(last).toMatchObject({
            kind: "index-changed",
            entry: { latestTurnStatus: "suspended" },
        });
    });

    it("setTitle appends and updates the index preserving status", async () => {
        const { sessions, repo } = makeSessions();
        const sessionId = await sessions.createSession();
        await sessions.sendMessage(sessionId, user("go"), {
            agent: { agentId: "copilot" },
        });
        await flush();
        await sessions.setTitle(sessionId, "Renamed");
        const events = await (repo as InMemorySessionRepo).read(sessionId);
        expect(events[events.length - 1]).toMatchObject({
            type: "title_changed",
            title: "Renamed",
        });
        expect(sessions.listSessions()[0]).toMatchObject({
            title: "Renamed",
            latestTurnStatus: "completed",
        });
    });

    it("deleteSession removes the file, entry, and turn files; live advances abort first", async () => {
        const { sessions, repo, fake, bus } = makeSessions();
        fake.script = () => ({ untilAbort: true });
        const sessionId = await sessions.createSession();
        const { turnId } = await sessions.sendMessage(sessionId, user("go"), {
            agent: { agentId: "copilot" },
        });

        // The advance is still live (untilAbort): deleteSession aborts it,
        // waits for it to settle, then removes both files.
        await sessions.deleteSession(sessionId);
        await expect(
            (repo as InMemorySessionRepo).read(sessionId),
        ).rejects.toThrowError(/session not found/);
        expect(sessions.listSessions()).toEqual([]);
        expect(bus.events[bus.events.length - 1]).toEqual({
            kind: "index-changed",
            sessionId,
            entry: null,
        });
        // Turn file deleted along with the session.
        expect(fake.logs.has(turnId)).toBe(false);

        await flush();
        expect(sessions.listSessions()).toEqual([]);
    });

    it("deleteSession follows sub-agent child links and deletes child turn files", async () => {
        const { sessions, fake } = makeSessions();
        const sessionId = await sessions.createSession();
        const { turnId } = await sessions.sendMessage(sessionId, user("go"), {
            agent: { agentId: "copilot" },
        });
        await flush();

        // Seed a child turn plus the durable 'subagent' tool_progress trail
        // spawn-agent records on the parent (model call → invocation →
        // progress, so the reducer accepts the log).
        const childTurnId = "2026-07-02T10-00-00Z-9999999-000";
        fake.setLog(childTurnId, [
            createdEvent(childTurnId, {
                agent: { agentId: "subagent" },
                sessionId: null,
                context: [],
                input: user("child task"),
                config: { humanAvailable: false },
            }),
        ]);
        const parentLog = fake.logs.get(turnId)!;
        fake.setLog(turnId, [
            ...parentLog,
            {
                type: "model_call_requested",
                turnId,
                ts: TS,
                modelCallIndex: 0,
                request: { messages: ["input"], parameters: {} },
            },
            {
                type: "model_call_completed",
                turnId,
                ts: TS,
                modelCallIndex: 0,
                message: {
                    role: "assistant",
                    content: [
                        {
                            type: "tool-call",
                            toolCallId: "tc-1",
                            toolName: "spawn-agent",
                            arguments: {},
                        },
                    ],
                },
                finishReason: "tool-calls",
                usage: {},
            },
            {
                type: "tool_invocation_requested",
                turnId,
                ts: TS,
                toolCallId: "tc-1",
                toolId: "tool.spawn-agent",
                toolName: "spawn-agent",
                execution: "sync",
                input: {},
            },
            {
                type: "tool_progress",
                turnId,
                ts: TS,
                toolCallId: "tc-1",
                source: "sync",
                progress: {
                    kind: "subagent",
                    childTurnId,
                    agentName: "subagent",
                    task: "child task",
                },
            },
        ] as TEvent[]);

        await sessions.deleteSession(sessionId);
        expect(fake.logs.has(turnId)).toBe(false);
        expect(fake.logs.has(childTurnId)).toBe(false);
    });
});

describe("startup scan (13.6)", () => {
    it("builds the index from session files and each latest turn; corrupt files yield errored entries", async () => {
        const repo = new InMemorySessionRepo();
        const fake = new FakeTurnRuntime();
        const s1 = "2026-07-02T09-00-00Z-0000001-000";
        const s2 = "2026-07-02T09-00-00Z-0000002-000";
        const s3 = "2026-07-02T09-00-00Z-0000003-000";
        repo.seed([
            { type: "session_created", schemaVersion: 1, sessionId: s1, ts: TS, title: "Done one" },
            {
                type: "turn_appended",
                sessionId: s1,
                ts: TS,
                turnId: "t1",
                sessionSeq: 1,
                agentId: "copilot",
                model: FIXTURE_MODEL,
            },
        ]);
        fake.setLog("t1", turnLog("t1", s1, "completed"));
        repo.seed([
            { type: "session_created", schemaVersion: 1, sessionId: s2, ts: TS },
            {
                type: "turn_appended",
                sessionId: s2,
                ts: TS,
                turnId: "t2",
                sessionSeq: 1,
                agentId: "researcher",
                model: { provider: "anthropic", model: "claude-x" },
            },
        ]);
        fake.setLog("t2", turnLog("t2", s2, "suspended"));
        repo.seedCorrupt(s3);

        const { sessions } = makeSessions({ repo, fake });
        await sessions.initialize();

        const entries = sessions.listSessions();
        expect(entries).toHaveLength(3);
        const byId = new Map(entries.map((e) => [e.sessionId, e]));
        expect(byId.get(s1)).toMatchObject({
            title: "Done one",
            turnCount: 1,
            lastAgentId: "copilot",
            lastModel: FIXTURE_MODEL,
            latestTurnStatus: "completed",
        });
        expect(byId.get(s2)).toMatchObject({
            lastAgentId: "researcher",
            latestTurnStatus: "suspended",
        });
        expect(byId.get(s3)).toMatchObject({
            latestTurnStatus: "none",
            error: expect.stringMatching(/corrupt/),
        });
    });

    it("a rebuilt index matches write-through state for the same history", async () => {
        const repo = new InMemorySessionRepo();
        const fake = new FakeTurnRuntime();
        const live = makeSessions({ repo, fake });
        const sessionId = await live.sessions.createSession();
        const { turnId } = await live.sessions.sendMessage(sessionId, user("hello world"), {
            agent: { agentId: "copilot" },
        });
        await flush();
        fake.setLog(turnId, turnLog(turnId, sessionId, "completed"));

        const rebuilt = makeSessions({ repo, fake });
        await rebuilt.sessions.initialize();
        expect(rebuilt.sessions.listSessions()).toEqual([
            expect.objectContaining({
                sessionId,
                title: "hello world",
                turnCount: 1,
                latestTurnId: turnId,
                latestTurnStatus: "completed",
            }),
        ]);
    });
});

const skillTool = {
    toolId: "builtin:file-writeText",
    name: "file-writeText",
    description: "Write",
    inputSchema: {},
    execution: "sync" as const,
    requiresHuman: false,
};

// A completed turn whose history loaded a skill mid-turn.
function skillLoadLog(
    turnId: string,
    sessionId: string,
    agent: CreateTurnInput["agent"],
    source = "organize-files",
): TEvent[] {
    const created = createdEvent(turnId, {
        agent,
        sessionId,
        context: [],
        input: user("hi"),
        config: { humanAvailable: true },
    });
    return [
        created,
        {
            type: "model_call_requested",
            turnId,
            ts: TS,
            modelCallIndex: 0,
            request: { messages: ["input"], parameters: {} },
        },
        {
            type: "model_call_completed",
            turnId,
            ts: TS,
            modelCallIndex: 0,
            message: {
                role: "assistant",
                content: [
                    {
                        type: "tool-call",
                        toolCallId: "A",
                        toolName: "loadSkill",
                        arguments: {},
                    },
                ],
            },
            finishReason: "tool-calls",
            usage: {},
        },
        {
            type: "tool_invocation_requested",
            turnId,
            ts: TS,
            toolCallId: "A",
            toolId: "builtin:loadSkill",
            toolName: "loadSkill",
            execution: "sync",
            input: {},
        },
        {
            type: "tool_result",
            turnId,
            ts: TS,
            toolCallId: "A",
            toolName: "loadSkill",
            source: "sync",
            result: { output: { success: true }, isError: false },
        },
        {
            type: "tools_extended",
            turnId,
            ts: TS,
            toolCallId: "A",
            source,
            tools: [skillTool],
        },
        {
            type: "model_call_requested",
            turnId,
            ts: TS,
            modelCallIndex: 1,
            request: { messages: ["assistant:0", "toolResult:A"], parameters: {} },
        },
        {
            type: "model_call_completed",
            turnId,
            ts: TS,
            modelCallIndex: 1,
            message: assistantText("ok"),
            finishReason: "stop",
            usage: {},
        },
        {
            type: "turn_completed",
            turnId,
            ts: TS,
            output: assistantText("ok"),
            finishReason: "stop",
            usage: {},
        },
    ];
}


describe("active-skill carry-forward", () => {
    it("the next turn's composition carries skills recorded by tools_extended", async () => {
        const { sessions, fake } = makeSessions();
        const sessionId = await sessions.createSession();
        const { turnId } = await sessions.sendMessage(sessionId, user("one"), {
            agent: { agentId: "copilot" },
        });
        await flush();
        fake.setLog(turnId, skillLoadLog(turnId, sessionId, { agentId: "copilot" }));

        await sessions.sendMessage(sessionId, user("two"), {
            agent: { agentId: "copilot" },
        });
        const second = fake.createTurnInputs[1];
        expect(second.agent).toMatchObject({
            agentId: "copilot",
            overrides: { composition: { activeSkills: ["organize-files"] } },
        });
    });

    it("does not inject activeSkills for agents without the skillCarryForward trait", async () => {
        // The resolver would ignore them anyway (real-agent-resolver gates on
        // the same trait); this pins that sessions doesn't persist an
        // ever-growing list into the requested composition either.
        const { sessions, fake } = makeSessions();
        const sessionId = await sessions.createSession();
        const { turnId } = await sessions.sendMessage(sessionId, user("one"), {
            agent: { agentId: "my-user-agent" },
        });
        await flush();
        fake.setLog(turnId, skillLoadLog(turnId, sessionId, { agentId: "my-user-agent" }));

        await sessions.sendMessage(sessionId, user("two"), {
            agent: { agentId: "my-user-agent" },
        });
        expect(fake.createTurnInputs[1].agent).toEqual({ agentId: "my-user-agent" });
    });

    it("accumulates across turns and unions with caller-supplied skills, preserving order", async () => {
        const { sessions, fake } = makeSessions();
        const sessionId = await sessions.createSession();
        const first = await sessions.sendMessage(sessionId, user("one"), {
            agent: { agentId: "copilot" },
        });
        await flush();
        fake.setLog(
            first.turnId,
            skillLoadLog(first.turnId, sessionId, { agentId: "copilot" }),
        );

        const second = await sessions.sendMessage(sessionId, user("two"), {
            agent: { agentId: "copilot" },
        });
        await flush();
        // Turn 2 carried organize-files in its request and loaded another
        // skill mid-turn.
        fake.setLog(
            second.turnId,
            skillLoadLog(
                second.turnId,
                sessionId,
                {
                    agentId: "copilot",
                    overrides: {
                        composition: { activeSkills: ["organize-files"] },
                    },
                },
                "doc-collab",
            ),
        );

        await sessions.sendMessage(sessionId, user("three"), {
            agent: {
                agentId: "copilot",
                overrides: { composition: { activeSkills: ["notify-user"] } },
            },
        });
        const third = fake.createTurnInputs[2];
        expect(third.agent).toMatchObject({
            overrides: {
                composition: {
                    activeSkills: ["organize-files", "doc-collab", "notify-user"],
                },
            },
        });
    });

    it("a session with no skill loads adds no composition key", async () => {
        const { sessions, fake } = makeSessions();
        const sessionId = await sessions.createSession();
        const { turnId } = await sessions.sendMessage(sessionId, user("one"), {
            agent: { agentId: "copilot" },
        });
        await flush();
        fake.setLog(turnId, turnLog(turnId, sessionId, "completed"));

        await sessions.sendMessage(sessionId, user("two"), {
            agent: { agentId: "copilot" },
        });
        const second = fake.createTurnInputs[1];
        expect(second.agent).toEqual({ agentId: "copilot" });
    });
});

describe("space-thread session pins", () => {
    const origin = {
        kind: "space_thread" as const,
        orgId: "org-1",
        spaceId: "01M07B68G1BQFP70TX5RPHJX89",
        threadRootId: "01M07ROOTAAAAAAAAAAAAAAAA1",
        spaceName: "Roadboard",
    };
    const pinned = {
        org: "org-1",
        spaceName: "Roadboard",
        spaceId: "01M07B68G1BQFP70TX5RPHJX89",
        threadRootId: "01M07ROOTAAAAAAAAAAAAAAAA1",
    };

    it("pins the thread and the spaces skill on the very first turn — no loadSkill round trip", async () => {
        const { sessions, fake } = makeSessions();
        const sessionId = await sessions.createSession({ title: "t", origin });
        await sessions.sendMessage(sessionId, user("@rowboat move SSO to P1"), {
            agent: { agentId: "copilot" },
        });
        expect(fake.createTurnInputs[0].agent).toEqual({
            agentId: "copilot",
            overrides: { composition: { spaceThread: pinned, activeSkills: ["spaces"] } },
        });
    });

    it("pins every turn, whoever sends into the session, and keeps caller composition", async () => {
        const { sessions, fake } = makeSessions();
        const sessionId = await sessions.createSession({ origin });
        const { turnId } = await sessions.sendMessage(sessionId, user("one"), {
            agent: { agentId: "copilot" },
        });
        await flush();
        fake.setLog(turnId, turnLog(turnId, sessionId, "completed"));
        // The person chatting in the thread pane: a plain message, no origin.
        await sessions.sendMessage(sessionId, user("two"), {
            agent: { agentId: "copilot", overrides: { composition: { searchEnabled: true } } },
        });
        expect(fake.createTurnInputs[1].agent).toMatchObject({
            overrides: { composition: { searchEnabled: true, spaceThread: pinned, activeSkills: ["spaces"] } },
        });
    });

    it("merges the pinned skill with skills the session loaded, carried ones first", async () => {
        const { sessions, fake } = makeSessions();
        const sessionId = await sessions.createSession({ origin });
        const { turnId } = await sessions.sendMessage(sessionId, user("one"), {
            agent: { agentId: "copilot" },
        });
        await flush();
        fake.setLog(turnId, skillLoadLog(turnId, sessionId, { agentId: "copilot" }));
        await sessions.sendMessage(sessionId, user("two"), { agent: { agentId: "copilot" } });
        expect(fake.createTurnInputs[1].agent).toMatchObject({
            overrides: { composition: { activeSkills: ["organize-files", "spaces"] } },
        });
    });

    it("an ordinary session gets no thread pin", async () => {
        const { sessions, fake } = makeSessions();
        const sessionId = await sessions.createSession();
        await sessions.sendMessage(sessionId, user("hi"), { agent: { agentId: "copilot" } });
        expect(fake.createTurnInputs[0].agent).toEqual({ agentId: "copilot" });
    });
});

describe("pending queue (sendOrQueueMessage, steering, promotion)", () => {
    function queueEventsOf(bus: RecordingBus) {
        return bus.events.filter((e) => e.kind === "queue-changed");
    }

    it("starts immediately on a settled session", async () => {
        const { sessions, fake } = makeSessions();
        const sessionId = await sessions.createSession();
        const result = await sessions.sendOrQueueMessage(sessionId, user("go"), {
            agent: { agentId: "copilot" },
        });
        expect(result).toMatchObject({ queued: false });
        expect(fake.createTurnInputs).toHaveLength(1);
        expect(sessions.listQueued(sessionId)).toEqual([]);
    });

    it("queues while the latest turn is non-terminal and mirrors the queue on the bus", async () => {
        const { sessions, fake, bus } = makeSessions();
        // Hold the advance open: the turn is genuinely live (an idle log with
        // no live advance would instead be reclaimed as crash-orphaned).
        fake.script = () => ({
            pending: new Promise<TurnOutcome>(() => undefined),
        });
        const sessionId = await sessions.createSession();
        await sessions.sendMessage(sessionId, user("one"), {
            agent: { agentId: "copilot" },
        });

        const result = await sessions.sendOrQueueMessage(sessionId, user("two"), {
            agent: { agentId: "copilot" },
        });
        expect(result).toMatchObject({ queued: true });
        expect(fake.createTurnInputs).toHaveLength(1); // no second turn
        const queued = sessions.listQueued(sessionId);
        expect(queued).toHaveLength(1);
        expect(queued[0].message).toEqual(user("two"));
        const mirrored = queueEventsOf(bus);
        expect(mirrored[mirrored.length - 1]).toMatchObject({
            sessionId,
            queue: [expect.objectContaining({ message: user("two") })],
        });
    });

    it("reclaims a crash-orphaned turn: cancels it and starts the new turn", async () => {
        const { sessions, fake } = makeSessions();
        const sessionId = await sessions.createSession();
        const { turnId } = await sessions.sendMessage(sessionId, user("one"), {
            agent: { agentId: "copilot" },
        });
        // The advance settled without a terminal event ever landing in the
        // log — exactly what a dead process leaves behind: an idle log and
        // no live advance.
        await flush();

        fake.script = ({ turnId: t, input }) => {
            if (input?.type === "cancel") {
                fake.setLog(t, [
                    ...turnLog(t, sessionId, "idle"),
                    { type: "turn_cancelled", turnId: t, ts: TS, reason: input.reason, usage: {} },
                ]);
                return { outcome: { status: "cancelled", usage: {} } };
            }
            return { outcome: completedOutcome() };
        };
        const result = await sessions.sendOrQueueMessage(sessionId, user("two"), {
            agent: { agentId: "copilot" },
        });

        expect(result).toMatchObject({ queued: false });
        const cancel = fake.advanceCalls.find((c) => c.input?.type === "cancel");
        expect(cancel).toMatchObject({
            turnId,
            input: { type: "cancel", reason: expect.stringContaining("interrupted") },
        });
        // The new turn chains onto the cancelled ghost; nothing stays queued.
        expect(fake.createTurnInputs).toHaveLength(2);
        expect(fake.createTurnInputs[1]).toMatchObject({
            input: user("two"),
            context: { previousTurnId: turnId },
        });
        expect(sessions.listQueued(sessionId)).toEqual([]);
    });

    it("does not reclaim a suspended turn — permission/async-tool waits still queue", async () => {
        const { sessions, fake } = makeSessions();
        const sessionId = await sessions.createSession();
        const { turnId } = await sessions.sendMessage(sessionId, user("one"), {
            agent: { agentId: "copilot" },
        });
        await flush();
        fake.setLog(turnId, turnLog(turnId, sessionId, "suspended"));

        const result = await sessions.sendOrQueueMessage(sessionId, user("two"), {
            agent: { agentId: "copilot" },
        });

        expect(result).toMatchObject({ queued: true });
        expect(fake.advanceCalls.filter((c) => c.input?.type === "cancel")).toHaveLength(0);
        expect(fake.createTurnInputs).toHaveLength(1);
    });

    it("hands the pending queue to every session advance as a steer source", async () => {
        const { sessions, fake } = makeSessions();
        fake.script = () => ({
            pending: new Promise<TurnOutcome>(() => undefined),
        });
        const sessionId = await sessions.createSession();
        await sessions.sendMessage(sessionId, user("one"), {
            agent: { agentId: "copilot" },
        });
        await sessions.sendOrQueueMessage(sessionId, user("steer me in"), {
            agent: { agentId: "copilot" },
        });

        const takeInputs = fake.advanceCalls[0].takeInputs;
        expect(takeInputs).toBeDefined();
        // The loop draining the source consumes the queue.
        expect(await takeInputs!()).toEqual([{ message: user("steer me in") }]);
        expect(sessions.listQueued(sessionId)).toEqual([]);
        // A second drain finds nothing.
        expect(await takeInputs!()).toEqual([]);
    });

    it("carries the send config's origin onto the queue entry and the steer drain", async () => {
        const origin = {
            kind: "space_mention" as const,
            orgId: "org-1",
            spaceId: "space-1",
            threadRootId: "root-1",
            messageId: "msg-1",
        };
        const { sessions, fake } = makeSessions();
        fake.script = () => ({
            pending: new Promise<TurnOutcome>(() => {}),
        });
        const sessionId = await sessions.createSession();
        await sessions.sendMessage(sessionId, user("first"), {
            agent: { agentId: "copilot" },
        });
        await sessions.sendOrQueueMessage(sessionId, user("from a thread"), {
            agent: { agentId: "copilot" },
            origin,
        });
        expect(sessions.listQueued(sessionId)).toMatchObject([{ message: user("from a thread"), origin }]);
        const takeInputs = fake.advanceCalls[0].takeInputs;
        expect(await takeInputs!()).toEqual([{ message: user("from a thread"), origin }]);
    });

    it("stamps the origin on the turn a message starts, immediately or by promotion", async () => {
        const origin = {
            kind: "space_mention" as const,
            orgId: "org-1",
            spaceId: "space-1",
            threadRootId: "root-1",
            messageId: "msg-1",
        };
        const { sessions, fake } = makeSessions();
        const sessionId = await sessions.createSession();
        // Immediate start: the config's origin is on createTurn's input.
        let settle!: (outcome: TurnOutcome) => void;
        fake.script = () => ({
            pending: new Promise<TurnOutcome>((resolve) => {
                settle = resolve;
            }),
        });
        const { turnId } = await sessions.sendMessage(sessionId, user("first"), {
            agent: { agentId: "copilot" },
            origin,
        });
        expect(fake.createTurnInputs[0]).toMatchObject({ origin });
        // Promotion: the queued entry's own origin, not the live turn's.
        await sessions.sendOrQueueMessage(sessionId, user("after you finish"), {
            agent: { agentId: "copilot" },
            origin: { ...origin, messageId: "msg-2" },
        });
        fake.script = undefined;
        fake.setLog(turnId, turnLog(turnId, sessionId, "completed"));
        settle(completedOutcome());
        await flush();
        await flush();
        expect(fake.createTurnInputs).toHaveLength(2);
        expect(fake.createTurnInputs[1]).toMatchObject({
            input: user("after you finish"),
            origin: { ...origin, messageId: "msg-2" },
        });
    });

    it("promotes the pending head into a new turn when the running turn settles", async () => {
        const { sessions, fake } = makeSessions();
        let settle!: (outcome: TurnOutcome) => void;
        fake.script = () => ({
            pending: new Promise<TurnOutcome>((resolve) => {
                settle = resolve;
            }),
        });
        const sessionId = await sessions.createSession();
        const { turnId } = await sessions.sendMessage(sessionId, user("one"), {
            agent: { agentId: "copilot" },
        });
        await sessions.sendOrQueueMessage(sessionId, user("after you finish"), {
            agent: { agentId: "copilot" },
            useCase: "todo_item_agent",
        });
        expect(sessions.listQueued(sessionId)).toHaveLength(1);

        fake.script = undefined; // the promoted turn settles synchronously
        fake.setLog(turnId, turnLog(turnId, sessionId, "completed"));
        settle(completedOutcome());
        await flush();
        await flush();

        expect(sessions.listQueued(sessionId)).toEqual([]);
        expect(fake.createTurnInputs).toHaveLength(2);
        expect(fake.createTurnInputs[1]).toMatchObject({
            input: user("after you finish"),
            context: { previousTurnId: turnId },
            analytics: { useCase: "todo_item_agent" },
        });
    });

    it("queues behind existing entries even when the session is settled, preserving arrival order", async () => {
        const { sessions, fake } = makeSessions();
        let settle!: (outcome: TurnOutcome) => void;
        fake.script = () => ({
            pending: new Promise<TurnOutcome>((resolve) => {
                settle = resolve;
            }),
        });
        const sessionId = await sessions.createSession();
        const { turnId } = await sessions.sendMessage(sessionId, user("one"), {
            agent: { agentId: "copilot" },
        });
        await sessions.sendOrQueueMessage(sessionId, user("second"), {
            agent: { agentId: "copilot" },
        });
        // The turn settles, but promotion has not run yet (its lock acquisition
        // is queued); a new send must not jump the pending entry.
        fake.setLog(turnId, turnLog(turnId, sessionId, "completed"));
        const third = await sessions.sendOrQueueMessage(sessionId, user("third"), {
            agent: { agentId: "copilot" },
        });
        expect(third).toMatchObject({ queued: true });
        expect(
            sessions.listQueued(sessionId).map((q) => q.message),
        ).toEqual([user("second"), user("third")]);
        fake.script = undefined;
        settle(completedOutcome());
        await flush();
        await flush();
        // Promotion started the head; the rest stays queued for steering.
        expect(fake.createTurnInputs[1]).toMatchObject({ input: user("second") });
        expect(
            sessions.listQueued(sessionId).map((q) => q.message),
        ).toEqual([user("third")]);
    });

    // VibeMind (human presence by origin): an unattended message never joins
    // a turn a human attends — it would run with that turn's shell, coding
    // agent and browser. It waits and becomes its own unattended turn.
    describe("steering by human presence", () => {
        async function running(humanAvailable: boolean | undefined) {
            const fixture = makeSessions();
            let settle!: (outcome: TurnOutcome) => void;
            fixture.fake.script = () => ({
                pending: new Promise<TurnOutcome>((resolve) => {
                    settle = resolve;
                }),
            });
            const sessionId = await fixture.sessions.createSession();
            const { turnId } = await fixture.sessions.sendMessage(sessionId, user("one"), {
                agent: { agentId: "copilot" },
                ...(humanAvailable === undefined ? {} : { humanAvailable }),
            });
            const takeInputs = fixture.fake.advanceCalls[0].takeInputs!;
            return { ...fixture, sessionId, turnId, takeInputs, settle: (o: TurnOutcome) => settle(o) };
        }
        const queue = (
            sessions: SessionsImpl,
            sessionId: string,
            text: string,
            humanAvailable?: boolean,
        ) =>
            sessions.sendOrQueueMessage(sessionId, user(text), {
                agent: { agentId: "copilot" },
                ...(humanAvailable === undefined ? {} : { humanAvailable }),
            });

        it("an unattended entry is not steered into an attended turn; it starts its own unattended turn after", async () => {
            const { sessions, fake, sessionId, turnId, takeInputs, settle } = await running(true);
            await queue(sessions, sessionId, "from a program", false);

            expect(await takeInputs()).toEqual([]);
            expect(sessions.listQueued(sessionId).map((q) => q.message)).toEqual([user("from a program")]);

            fake.script = undefined;
            fake.setLog(turnId, turnLog(turnId, sessionId, "completed"));
            settle(completedOutcome());
            await flush();
            await flush();
            expect(sessions.listQueued(sessionId)).toEqual([]);
            expect(fake.createTurnInputs).toHaveLength(2);
            expect(fake.createTurnInputs[1]).toMatchObject({
                input: user("from a program"),
                config: { humanAvailable: false },
            });
        });

        it("the sessions default (no humanAvailable) counts as attended", async () => {
            const { sessions, sessionId, takeInputs } = await running(undefined);
            await queue(sessions, sessionId, "from a program", false);
            expect(await takeInputs()).toEqual([]);
        });

        // Merged with the brand rule (VibeMind Welle 1c, "nothing overtakes"):
        // only the leading run steers, so an attended entry behind a held one
        // waits too and later runs in order with its own config.
        it("attended entries before a held one steer; the held one and everything behind it wait and run after, in order", async () => {
            const { sessions, fake, sessionId, turnId, takeInputs, settle } = await running(true);
            await queue(sessions, sessionId, "human 1");
            await queue(sessions, sessionId, "program", false);
            await queue(sessions, sessionId, "human 2", true);

            expect(await takeInputs()).toEqual([{ message: user("human 1") }]);
            expect(sessions.listQueued(sessionId).map((q) => q.message)).toEqual([
                user("program"),
                user("human 2"),
            ]);
            // A later drain still holds both back: nothing overtakes the held one.
            expect(await takeInputs()).toEqual([]);

            fake.setLog(turnId, turnLog(turnId, sessionId, "completed"));
            settle(completedOutcome());
            await flush();
            await flush();
            await flush();
            // The held head becomes its own unattended turn ...
            expect(fake.createTurnInputs).toHaveLength(2);
            expect(fake.createTurnInputs[1]).toMatchObject({
                input: user("program"),
                config: { humanAvailable: false },
            });
            // ... and the attended entry behind it joins that unattended turn,
            // as an attended entry always may.
            const programTake = fake.advanceCalls.find((c) => c.turnId !== turnId && c.takeInputs)?.takeInputs;
            expect(programTake).toBeDefined();
            expect(await programTake!()).toEqual([{ message: user("human 2") }]);
            expect(sessions.listQueued(sessionId)).toEqual([]);
        });

        it("an attended entry steers into an attended turn as before", async () => {
            const { sessions, sessionId, takeInputs } = await running(true);
            await queue(sessions, sessionId, "human", true);
            expect(await takeInputs()).toEqual([{ message: user("human") }]);
        });

        it("an unattended entry steers into an unattended turn as before", async () => {
            const { sessions, sessionId, takeInputs } = await running(false);
            await queue(sessions, sessionId, "program", false);
            expect(await takeInputs()).toEqual([{ message: user("program") }]);
            expect(sessions.listQueued(sessionId)).toEqual([]);
        });

        it("an attended entry steers into an unattended turn as before", async () => {
            const { sessions, sessionId, takeInputs } = await running(false);
            await queue(sessions, sessionId, "human");
            expect(await takeInputs()).toEqual([{ message: user("human") }]);
        });
    });

    it("edits and removes pending entries before delivery", async () => {
        const { sessions } = makeSessions();
        const sessionId = await sessions.createSession();
        await sessions.sendMessage(sessionId, user("one"), {
            agent: { agentId: "copilot" },
        });
        const a = await sessions.sendOrQueueMessage(sessionId, user("a"), {
            agent: { agentId: "copilot" },
        });
        const b = await sessions.sendOrQueueMessage(sessionId, user("b"), {
            agent: { agentId: "copilot" },
        });
        if (!a.queued || !b.queued) throw new Error("expected queued");

        sessions.editQueued(sessionId, a.queueId, user("a, but sharper"));
        expect(sessions.listQueued(sessionId)[0].message).toEqual(
            user("a, but sharper"),
        );
        expect(() =>
            sessions.editQueued(sessionId, "nope", user("x")),
        ).toThrowError(/no queued message/);

        const removed = sessions.removeQueued(sessionId, b.queueId);
        expect(removed?.message).toEqual(user("b"));
        expect(sessions.removeQueued(sessionId, b.queueId)).toBeUndefined();
        expect(sessions.listQueued(sessionId)).toHaveLength(1);
    });

    // VibeMind (human presence by origin): a caller that is not the human
    // edits only an entry that is already unattended.
    describe("editQueued by a caller that is not the human", () => {
        async function queued(humanAvailable: boolean | undefined) {
            const { sessions } = makeSessions();
            const sessionId = await sessions.createSession();
            await sessions.sendMessage(sessionId, user("one"), {
                agent: { agentId: "copilot" },
            });
            const a = await sessions.sendOrQueueMessage(sessionId, user("a"), {
                agent: { agentId: "copilot" },
                ...(humanAvailable === undefined ? {} : { humanAvailable }),
            });
            if (!a.queued) throw new Error("expected queued");
            return { sessions, sessionId, queueId: a.queueId };
        }

        it.each([true, undefined])(
            "is refused for an attended entry (humanAvailable %s); the text stays",
            async (humanAvailable) => {
                const { sessions, sessionId, queueId } = await queued(humanAvailable);
                expect(() =>
                    sessions.editQueued(sessionId, queueId, user("replaced"), "delegated"),
                ).toThrowError(/only a human/i);
                expect(sessions.listQueued(sessionId)[0].message).toEqual(user("a"));
            },
        );

        it("may change an unattended entry", async () => {
            const { sessions, sessionId, queueId } = await queued(false);
            sessions.editQueued(sessionId, queueId, user("a, revised"), "delegated");
            expect(sessions.listQueued(sessionId)[0].message).toEqual(user("a, revised"));
        });

        it("the human edits an attended entry as before", async () => {
            const { sessions, sessionId, queueId } = await queued(true);
            sessions.editQueued(sessionId, queueId, user("a, sharper"), "human");
            expect(sessions.listQueued(sessionId)[0].message).toEqual(user("a, sharper"));
        });
    });

    it("stopTurn drains the queue first and returns the text; nothing auto-starts after", async () => {
        const { sessions, fake } = makeSessions();
        fake.script = () => ({ untilAbort: true });
        const sessionId = await sessions.createSession();
        const { turnId } = await sessions.sendMessage(sessionId, user("one"), {
            agent: { agentId: "copilot" },
        });
        await sessions.sendOrQueueMessage(sessionId, user("queued text"), {
            agent: { agentId: "copilot" },
        });

        fake.setLog(turnId, turnLog(turnId, sessionId, "cancelled"));
        const { dequeued } = await sessions.stopTurn(turnId);
        expect(dequeued.map((q) => q.message)).toEqual([user("queued text")]);
        expect(sessions.listQueued(sessionId)).toEqual([]);
        await flush();
        await flush();
        expect(fake.createTurnInputs).toHaveLength(1); // no promotion fired
    });

    it("keeps the entry queued when promotion fails to create the turn", async () => {
        const { sessions, fake } = makeSessions();
        let settle!: (outcome: TurnOutcome) => void;
        fake.script = () => ({
            pending: new Promise<TurnOutcome>((resolve) => {
                settle = resolve;
            }),
        });
        const sessionId = await sessions.createSession();
        const { turnId } = await sessions.sendMessage(sessionId, user("one"), {
            agent: { agentId: "copilot" },
        });
        await sessions.sendOrQueueMessage(sessionId, user("stranded?"), {
            agent: { agentId: "copilot" },
        });

        fake.setLog(turnId, turnLog(turnId, sessionId, "completed"));
        fake.createError = new Error("model not configured");
        settle(completedOutcome());
        await flush();
        await flush();
        // Still visible and editable rather than silently dropped.
        expect(sessions.listQueued(sessionId)).toHaveLength(1);
    });

    // VibeMind Welle 1c, Korrektur 2: a queued message steers a live turn only
    // when both carry the same brand (both none counts as the same). Otherwise
    // it waits and later runs as its own turn with its own config; the queue
    // order is kept, nothing overtakes a waiting head.
    describe("steering respects the brand (VibeMind Welle 1c)", () => {
        const agent = { agentId: "copilot" };

        function brandedSessions() {
            const made = makeSessions();
            const settles = new Map<string, (outcome: TurnOutcome) => void>();
            made.fake.script = ({ turnId }) => ({
                pending: new Promise<TurnOutcome>((resolve) => {
                    settles.set(turnId, resolve);
                }),
            });
            const takeFor = (turnId: string) => {
                const call = made.fake.advanceCalls.find((c) => c.turnId === turnId && c.takeInputs);
                if (!call?.takeInputs) throw new Error(`no steer source for ${turnId}`);
                return call.takeInputs;
            };
            const settle = async (turnId: string, sessionId: string) => {
                made.fake.setLog(turnId, turnLog(turnId, sessionId, "completed"));
                settles.get(turnId)!(completedOutcome());
                await flush();
                await flush();
                await flush();
            };
            const turnIds = () => [...made.fake.logs.keys()];
            const brands = () => made.fake.createTurnInputs.map((c) => c.config.organisation ?? "ohne");
            const texts = () => made.fake.createTurnInputs.map((c) => (c.input as { content: string }).content);
            return { ...made, takeFor, settle, turnIds, brands, texts };
        }

        it("Turn mit markeb, Nachricht mit vibemind: nicht eingespeist, danach eigener Turn mit vibemind", async () => {
            const s = brandedSessions();
            const sessionId = await s.sessions.createSession();
            const { turnId } = await s.sessions.sendMessage(sessionId, user("eins"), { agent, organisation: "markeb" });
            await s.sessions.sendOrQueueMessage(sessionId, user("zwei"), { agent, organisation: "vibemind" });

            expect(await s.takeFor(turnId)()).toEqual([]);
            expect(s.sessions.listQueued(sessionId).map((q) => q.message)).toEqual([user("zwei")]);

            await s.settle(turnId, sessionId);
            expect(s.texts()).toEqual(["eins", "zwei"]);
            expect(s.brands()).toEqual(["markeb", "vibemind"]);
            expect(s.sessions.listQueued(sessionId)).toEqual([]);
        });

        it("Turn mit markeb, Nachricht ohne Marke: nicht eingespeist; [markeb, ohne] lässt ohne nie unter markeb laufen", async () => {
            const s = brandedSessions();
            const sessionId = await s.sessions.createSession();
            const { turnId } = await s.sessions.sendMessage(sessionId, user("eins"), { agent, organisation: "markeb" });
            await s.sessions.sendOrQueueMessage(sessionId, user("ohne"), { agent });
            expect(await s.takeFor(turnId)()).toEqual([]);

            // Queue [markeb, ohne] behind the markeb turn: only the head steers.
            await s.sessions.sendOrQueueMessage(sessionId, user("zwei"), { agent }); // queued after "ohne"
            expect(await s.takeFor(turnId)()).toEqual([]);
            await s.settle(turnId, sessionId);
            expect(s.brands()).toEqual(["markeb", "ohne"]);
            const second = s.turnIds()[1];
            // The two unbranded messages: the second steers the first one's turn.
            expect(await s.takeFor(second)()).toEqual([{ message: user("zwei") }]);
        });

        it("Warteschlange [markeb, ohne] hinter einem anderen Turn: ohne steuert den markeb-Turn nicht", async () => {
            const s = brandedSessions();
            const sessionId = await s.sessions.createSession();
            const { turnId } = await s.sessions.sendMessage(sessionId, user("eins"), { agent, organisation: "vibemind" });
            await s.sessions.sendOrQueueMessage(sessionId, user("mit"), { agent, organisation: "markeb" });
            await s.sessions.sendOrQueueMessage(sessionId, user("ohne"), { agent });
            expect(await s.takeFor(turnId)()).toEqual([]);

            await s.settle(turnId, sessionId);
            const markebTurn = s.turnIds()[1];
            expect(s.brands()).toEqual(["vibemind", "markeb"]);
            expect(await s.takeFor(markebTurn)()).toEqual([]);
            expect(s.sessions.listQueued(sessionId).map((q) => q.message)).toEqual([user("ohne")]);

            await s.settle(markebTurn, sessionId);
            expect(s.texts()).toEqual(["eins", "mit", "ohne"]);
            expect(s.brands()).toEqual(["vibemind", "markeb", "ohne"]);
        });

        it("Turn ohne Marke, Nachricht mit markeb: nicht eingespeist, danach eigener Turn mit markeb", async () => {
            const s = brandedSessions();
            const sessionId = await s.sessions.createSession();
            const { turnId } = await s.sessions.sendMessage(sessionId, user("eins"), { agent });
            await s.sessions.sendOrQueueMessage(sessionId, user("zwei"), { agent, organisation: "markeb" });
            expect(await s.takeFor(turnId)()).toEqual([]);

            await s.settle(turnId, sessionId);
            expect(s.brands()).toEqual(["ohne", "markeb"]);
        });

        it("gleiche Marke und beide ohne Marke: eingespeist wie bisher", async () => {
            const s = brandedSessions();
            const sessionId = await s.sessions.createSession();
            const { turnId } = await s.sessions.sendMessage(sessionId, user("eins"), { agent, organisation: "markeb" });
            await s.sessions.sendOrQueueMessage(sessionId, user("zwei"), { agent, organisation: "markeb" });
            await s.sessions.sendOrQueueMessage(sessionId, user("drei"), { agent, organisation: "markeb" });
            expect(await s.takeFor(turnId)()).toEqual([{ message: user("zwei") }, { message: user("drei") }]);
            expect(s.sessions.listQueued(sessionId)).toEqual([]);

            const t = brandedSessions();
            const other = await t.sessions.createSession();
            const plain = await t.sessions.sendMessage(other, user("eins"), { agent });
            await t.sessions.sendOrQueueMessage(other, user("zwei"), { agent });
            expect(await t.takeFor(plain.turnId)()).toEqual([{ message: user("zwei") }]);
        });

        it("eine ungültige Marke an der Nachricht zählt für den Vergleich wie keine", async () => {
            const s = brandedSessions();
            const sessionId = await s.sessions.createSession();
            const plain = await s.sessions.sendMessage(sessionId, user("eins"), { agent });
            await s.sessions.sendOrQueueMessage(sessionId, user("zwei"), { agent, organisation: "Marke B" });
            expect(await s.takeFor(plain.turnId)()).toEqual([{ message: user("zwei") }]);

            const t = brandedSessions();
            const other = await t.sessions.createSession();
            const branded = await t.sessions.sendMessage(other, user("eins"), { agent, organisation: "markeb" });
            await t.sessions.sendOrQueueMessage(other, user("zwei"), { agent, organisation: "Marke B" });
            expect(await t.takeFor(branded.turnId)()).toEqual([]);
        });

        it("Warteschlange [markeb, vibemind, markeb]: Reihenfolge bleibt, drei eigene Turns, kein Überholen", async () => {
            const s = brandedSessions();
            const sessionId = await s.sessions.createSession();
            const { turnId } = await s.sessions.sendMessage(sessionId, user("start"), { agent });
            await s.sessions.sendOrQueueMessage(sessionId, user("a"), { agent, organisation: "markeb" });
            await s.sessions.sendOrQueueMessage(sessionId, user("b"), { agent, organisation: "vibemind" });
            await s.sessions.sendOrQueueMessage(sessionId, user("c"), { agent, organisation: "markeb" });
            expect(await s.takeFor(turnId)()).toEqual([]);

            await s.settle(turnId, sessionId);
            const turnA = s.turnIds()[1];
            // "c" has the same brand as turn A but must not overtake "b".
            expect(await s.takeFor(turnA)()).toEqual([]);
            expect(s.sessions.listQueued(sessionId).map((q) => q.message)).toEqual([user("b"), user("c")]);

            await s.settle(turnA, sessionId);
            const turnB = s.turnIds()[2];
            expect(await s.takeFor(turnB)()).toEqual([]);

            await s.settle(turnB, sessionId);
            expect(s.texts()).toEqual(["start", "a", "b", "c"]);
            expect(s.brands()).toEqual(["ohne", "markeb", "vibemind", "markeb"]);
            expect(s.sessions.listQueued(sessionId)).toEqual([]);
        });

        // Merge with human presence by origin: brand and attendance both bound
        // the leading run; the first entry failing either one ends it.
        it("Marke und Begleitung zusammen: der erste Eintrag, der eine Bedingung verletzt, beendet die Folge", async () => {
            const s = brandedSessions();
            const sessionId = await s.sessions.createSession();
            const { turnId } = await s.sessions.sendMessage(sessionId, user("eins"), {
                agent,
                organisation: "markeb",
                humanAvailable: true,
            });
            await s.sessions.sendOrQueueMessage(sessionId, user("a"), { agent, organisation: "markeb", humanAvailable: true });
            await s.sessions.sendOrQueueMessage(sessionId, user("b"), { agent, organisation: "markeb", humanAvailable: false });
            await s.sessions.sendOrQueueMessage(sessionId, user("c"), { agent, organisation: "markeb", humanAvailable: true });
            expect(await s.takeFor(turnId)()).toEqual([{ message: user("a") }]);
            expect(s.sessions.listQueued(sessionId).map((q) => q.message)).toEqual([user("b"), user("c")]);

            // Unattended turn: an attended entry of the same brand joins, one of
            // another brand ends the run.
            const t = brandedSessions();
            const other = await t.sessions.createSession();
            const quiet = await t.sessions.sendMessage(other, user("eins"), {
                agent,
                organisation: "markeb",
                humanAvailable: false,
            });
            await t.sessions.sendOrQueueMessage(other, user("x"), { agent, organisation: "markeb", humanAvailable: true });
            await t.sessions.sendOrQueueMessage(other, user("y"), { agent, humanAvailable: true });
            await t.sessions.sendOrQueueMessage(other, user("z"), { agent, organisation: "markeb", humanAvailable: true });
            expect(await t.takeFor(quiet.turnId)()).toEqual([{ message: user("x") }]);
            expect(t.sessions.listQueued(other).map((q) => q.message)).toEqual([user("y"), user("z")]);
        });

        // Merge of brand and human presence: a running turn that cannot be read
        // (turn_created lookup fails) steers nothing. The entries stay queued in
        // order and later run as their own turns, each with its own config.
        it("nicht lesbarer Lauf: nichts gelenkt, Einträge bleiben in Reihenfolge und laufen danach mit eigener config", async () => {
            const s = brandedSessions();
            const sessionId = await s.sessions.createSession();
            const { turnId } = await s.sessions.sendMessage(sessionId, user("eins"), {
                agent,
                organisation: "markeb",
                humanAvailable: false,
            });
            // "a" could join this turn if it were readable (same brand; an
            // attended entry may join an unattended turn).
            await s.sessions.sendOrQueueMessage(sessionId, user("a"), { agent, organisation: "markeb", humanAvailable: true });
            await s.sessions.sendOrQueueMessage(sessionId, user("b"), { agent, organisation: "vibemind", humanAvailable: false });

            const lookup = vi.spyOn(s.fake, "getTurn").mockRejectedValueOnce(new Error("turn log unreadable"));
            expect(await s.takeFor(turnId)()).toEqual([]);
            expect(lookup).toHaveBeenCalledWith(turnId);
            expect(s.sessions.listQueued(sessionId).map((q) => q.message)).toEqual([user("a"), user("b")]);
            lookup.mockRestore();

            await s.settle(turnId, sessionId);
            expect(s.texts()).toEqual(["eins", "a"]);
            expect(s.fake.createTurnInputs[1].config).toMatchObject({ organisation: "markeb", humanAvailable: true });
            expect(s.sessions.listQueued(sessionId).map((q) => q.message)).toEqual([user("b")]);

            const turnA = s.turnIds()[1];
            await s.settle(turnA, sessionId);
            expect(s.texts()).toEqual(["eins", "a", "b"]);
            expect(s.fake.createTurnInputs[2].config).toMatchObject({ organisation: "vibemind", humanAvailable: false });
            expect(s.sessions.listQueued(sessionId)).toEqual([]);
        });

        it("beim Befördern steuern nur die direkt folgenden Einträge derselben Marke den neuen Turn", async () => {
            const s = brandedSessions();
            const sessionId = await s.sessions.createSession();
            const { turnId } = await s.sessions.sendMessage(sessionId, user("start"), { agent });
            await s.sessions.sendOrQueueMessage(sessionId, user("a"), { agent, organisation: "markeb" });
            await s.sessions.sendOrQueueMessage(sessionId, user("a2"), { agent, organisation: "markeb" });
            await s.sessions.sendOrQueueMessage(sessionId, user("b"), { agent, organisation: "vibemind" });
            await s.sessions.sendOrQueueMessage(sessionId, user("a3"), { agent, organisation: "markeb" });
            await s.settle(turnId, sessionId);
            const turnA = s.turnIds()[1];
            expect(await s.takeFor(turnA)()).toEqual([{ message: user("a2") }]);
            expect(s.sessions.listQueued(sessionId).map((q) => q.message)).toEqual([user("b"), user("a3")]);
        });
    });

    // A turn whose advance rejects (infrastructure failure) never settles, so
    // onSettled does not run. A waiting message must still be delivered, and
    // never next to an advance that is still live.
    describe("waiting message after an infrastructure failure", () => {
        const agent = { agentId: "copilot" };

        function failingSessions() {
            const made = makeSessions();
            const rejects = new Map<string, (error: unknown) => void>();
            const settles = new Map<string, (outcome: TurnOutcome) => void>();
            const signals: Array<AbortSignal | undefined> = [];
            made.fake.script = ({ turnId: t, input, signal }) => {
                signals.push(signal);
                if (input?.type === "cancel") {
                    made.fake.setLog(t, [
                        ...turnLog(t, "ignored", "idle"),
                        { type: "turn_cancelled", turnId: t, ts: TS, reason: input.reason, usage: {} },
                    ]);
                    return { outcome: { status: "cancelled", usage: {} } };
                }
                return {
                    pending: new Promise<TurnOutcome>((resolve, reject) => {
                        rejects.set(t, reject);
                        settles.set(t, resolve);
                    }),
                };
            };
            return { ...made, rejects, settles, signals };
        }

        it("a waiting message of another brand runs afterwards as its own turn with its brand", async () => {
            const s = failingSessions();
            const sessionId = await s.sessions.createSession();
            const { turnId } = await s.sessions.sendMessage(sessionId, user("eins"), { agent, organisation: "markeb" });
            await s.sessions.sendOrQueueMessage(sessionId, user("zwei"), { agent, organisation: "vibemind" });

            s.rejects.get(turnId)!(new Error("disk full"));
            await flush();
            await flush();
            await flush();

            expect(s.fake.createTurnInputs.map((c) => c.config.organisation)).toEqual(["markeb", "vibemind"]);
            expect(s.fake.createTurnInputs[1]).toMatchObject({ input: user("zwei") });
            expect(s.sessions.listQueued(sessionId)).toEqual([]);
            // The failed turn was closed first, so the new one chains onto a settled turn.
            expect(s.fake.advanceCalls.find((c) => c.input?.type === "cancel")).toMatchObject({ turnId });
        });

        it("with an empty queue a failed turn stays as it is (resumable)", async () => {
            const s = failingSessions();
            const sessionId = await s.sessions.createSession();
            const { turnId } = await s.sessions.sendMessage(sessionId, user("eins"), { agent });
            s.rejects.get(turnId)!(new Error("disk full"));
            await flush();
            await flush();
            expect(s.fake.advanceCalls.filter((c) => c.input?.type === "cancel")).toHaveLength(0);
            expect(s.fake.createTurnInputs).toHaveLength(1);
        });

        it("a turn that cannot be closed either keeps the message waiting, once", async () => {
            const made = makeSessions();
            let failFirst: (error: unknown) => void = () => undefined;
            made.fake.script = ({ input }) =>
                input?.type === "cancel"
                    ? { error: new Error("disk full") }
                    : {
                          pending: new Promise<TurnOutcome>((_, reject) => {
                              failFirst = reject;
                          }),
                      };
            const sessionId = await made.sessions.createSession();
            await made.sessions.sendMessage(sessionId, user("eins"), { agent, organisation: "markeb" });
            await made.sessions.sendOrQueueMessage(sessionId, user("zwei"), { agent, organisation: "vibemind" });
            failFirst(new Error("disk full"));
            for (let i = 0; i < 6; i++) {
                await flush();
            }
            const cancels = made.fake.advanceCalls.filter((c) => c.input?.type === "cancel");
            expect(cancels).toHaveLength(1);
            expect(made.fake.createTurnInputs).toHaveLength(1);
            expect(made.sessions.listQueued(sessionId)).toHaveLength(1);
        });

        it("starts nothing while another advance of the failed turn is still live", async () => {
            const s = failingSessions();
            const sessionId = await s.sessions.createSession();
            const { turnId } = await s.sessions.sendMessage(sessionId, user("eins"), { agent, organisation: "markeb" });
            const firstReject = s.rejects.get(turnId)!;
            // A second, live advance of the same turn (e.g. a resume).
            await s.sessions.resumeTurn(sessionId);
            const secondSettle = s.settles.get(turnId)!;
            await s.sessions.sendOrQueueMessage(sessionId, user("zwei"), { agent, organisation: "vibemind" });

            firstReject(new Error("disk full"));
            await flush();
            await flush();
            await flush();
            // The live advance is neither aborted nor cancelled, and no turn starts beside it.
            expect(s.signals).toHaveLength(2);
            expect(s.signals[1]?.aborted).toBe(false);
            expect(s.fake.advanceCalls.filter((c) => c.input?.type === "cancel")).toHaveLength(0);
            expect(s.fake.createTurnInputs).toHaveLength(1);
            expect(s.sessions.listQueued(sessionId)).toHaveLength(1);

            // The live advance settles normally: the waiting message is promoted as before.
            s.fake.setLog(turnId, turnLog(turnId, sessionId, "completed"));
            secondSettle(completedOutcome());
            await flush();
            await flush();
            await flush();
            expect(s.fake.createTurnInputs.map((c) => c.config.organisation)).toEqual(["markeb", "vibemind"]);
        });
    });

    it("deleteSession drops the pending queue", async () => {
        const { sessions, fake } = makeSessions();
        fake.script = () => ({ untilAbort: true });
        const sessionId = await sessions.createSession();
        await sessions.sendMessage(sessionId, user("one"), {
            agent: { agentId: "copilot" },
        });
        await sessions.sendOrQueueMessage(sessionId, user("bye"), {
            agent: { agentId: "copilot" },
        });
        await sessions.deleteSession(sessionId);
        expect(sessions.listQueued(sessionId)).toEqual([]);
    });
});

describe('before first session message', () => {
    it('awaits the start hook before a turn is created', async () => {
        let release!: () => void;
        let entered!: () => void;
        const ready = new Promise<void>((resolve) => { entered = resolve; });
        const { sessions } = makeSessions({ beforeSessionStart: async () => {
            entered();
            await new Promise<void>((resolve) => { release = resolve; });
        } });
        const id = await sessions.createSession();
        const send = sessions.sendMessage(id, user('start'), { agent: { agentId: 'copilot' } });
        await ready;
        expect((await sessions.getSession(id)).turns).toHaveLength(0);
        release();
        await send;
        expect((await sessions.getSession(id)).turns).toHaveLength(1);
    });
    it('does not start a turn if the durable start hook fails', async () => {
        const { sessions } = makeSessions({ beforeSessionStart: async () => { throw new Error('Cannot persist start'); } });
        const id = await sessions.createSession();
        await expect(sessions.sendOrQueueMessage(id, user('start'), { agent: { agentId: 'copilot' } })).rejects.toThrow('Cannot persist start');
        expect((await sessions.getSession(id)).turns).toHaveLength(0);
    });
});


describe('project Code preference', () => {
    it.each([false, true, undefined])('honors persisted Code=%s over stale caller settings without losing cwd', async (enabled) => {
        const { sessions, fake } = makeSessions({ sessionCompositionPins: async () => projectSessionComposition({
            id: 'project-session', projectId: 'p', title: 'Project', agent: 'codex', cwd: '/project/.rowboat/worktrees/thread',
            codeModeEnabled: enabled, createdAt: TS,
        }) });
        const sessionId = await sessions.createSession({});
        await sessions.sendMessage(sessionId, user('continue'), {
            agent: { agentId: 'copilot', overrides: { composition: { codeMode: 'claude', codeCwd: '/stale/path', searchEnabled: true } } },
        });
        expect(fake.createTurnInputs[0].agent).toMatchObject({ overrides: { composition: {
            codeMode: enabled === false ? null : 'codex', codeCwd: '/project/.rowboat/worktrees/thread', searchEnabled: true,
        } } });
    });
});
