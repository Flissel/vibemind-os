// Modified for VibeMind (Flissel/rowboat vibemind): channel-run tests (Teil E);
// the built-in browser, the built-in shell and the coding agents
// (code_agent_run, launch-code-task) in turns without a human.
import { describe, expect, it, vi } from "vitest";
import type { z } from "zod";
import {
    MODEL_CALL_LIMIT_ERROR_CODE,
    type JsonValue,
    type ResolvedAgent,
    type ToolDescriptor,
    type TurnBusEvent,
    type TurnEvent,
    type TurnStreamEvent,
    isDurableTurnEvent,
    reduceTurn,
} from "@x/shared/dist/turns.js";
import type { IAgentResolver } from "./agent-resolver.js";
import type { TurnExecution, TurnOutcome } from "./api.js";
import { TurnDependencyError, TurnInputError } from "./api.js";
import type { TurnLifecycleEvent } from "./bus.js";
import type { ITurnEventBus } from "./event-hub.js";
import { TurnRepoContextResolver } from "./context-resolver.js";
import { InMemoryTurnRepo } from "./in-memory-turn-repo.js";
import type {
    IModelRegistry,
    LlmStreamEvent,
    ModelStreamRequest,
    ResolvedModel,
} from "./model-registry.js";
import type {
    IPermissionChecker,
    IPermissionClassifier,
    PermissionCheckInput,
    PermissionClassification,
    PermissionClassificationBatch,
    PermissionClassificationInput,
} from "./permission.js";
import { composeModelRequest } from "./compose-model-request.js";
import { TurnRuntime } from "./runtime.js";
import type { IChannelRunGuard } from "./channel-run-guard.js";
import { RealPermissionChecker } from "./bridges/real-permission-checker.js";
import { quarantineMode } from "../tools/channel-quarantine.js";
import { getCurrentUseCase } from "../../analytics/use_case.js";
import { buildBackgroundTaskAgent } from "../../background-tasks/agent.js";
import type {
    IToolRegistry,
    RuntimeTool,
    SyncRuntimeTool,
    ToolExecutionContext,
} from "./tool-registry.js";

// createTurn defaults an omitted maxModelCalls from the fs-backed settings
// module; mock it so tests stay hermetic (no real WorkDir reads) and can
// steer the configured global limit.
const turnLimitsMock = vi.hoisted(() => ({ maxModelCalls: 50 }));
vi.mock("../../config/turn_limits.js", () => ({
    loadTurnLimitsSettings: async () => ({
        maxModelCalls: turnLimitsMock.maxModelCalls,
    }),
}));

// ---------------------------------------------------------------------------
// Fixtures
// ---------------------------------------------------------------------------

type TEvent = z.infer<typeof TurnEvent>;

const TS = "2026-07-02T10:00:00Z";

const echoDescriptor: z.infer<typeof ToolDescriptor> = {
    toolId: "tool.echo",
    name: "echo",
    description: "Echo tool",
    inputSchema: {},
    execution: "sync",
    requiresHuman: false,
};

const fetchDescriptor: z.infer<typeof ToolDescriptor> = {
    toolId: "tool.fetch",
    name: "fetch",
    description: "Async fetch tool",
    inputSchema: {},
    execution: "async",
    requiresHuman: false,
};

const askHumanDescriptor: z.infer<typeof ToolDescriptor> = {
    toolId: "tool.ask-human",
    name: "ask-human",
    description: "Ask the human",
    inputSchema: {},
    execution: "async",
    requiresHuman: true,
};

const defaultAgent: z.infer<typeof ResolvedAgent> = {
    agentId: "copilot",
    systemPrompt: "SYS",
    model: { provider: "fake", model: "m" },
    tools: [echoDescriptor, fetchDescriptor, askHumanDescriptor],
};

function user(text: string) {
    return { role: "user" as const, content: text };
}

function assistantText(text: string) {
    return { role: "assistant" as const, content: text };
}

function toolCallPart(id: string, name: string, args: JsonValue = {}) {
    return {
        type: "tool-call" as const,
        toolCallId: id,
        toolName: name,
        arguments: args,
    };
}

function assistantCalls(...parts: Array<ReturnType<typeof toolCallPart>>) {
    return { role: "assistant" as const, content: parts };
}

function completedResp(
    message: Extract<LlmStreamEvent, { type: "completed" }>["message"],
): LlmStreamEvent {
    return {
        type: "completed",
        message,
        finishReason: "stop",
        usage: { inputTokens: 10, outputTokens: 5, totalTokens: 15 },
    };
}

type ScriptedCall = (
    request: ModelStreamRequest,
) => AsyncGenerator<LlmStreamEvent, void, void>;

function respond(...events: LlmStreamEvent[]): ScriptedCall {
    return async function* () {
        yield* events;
    };
}

function failCall(error: string): ScriptedCall {
    // eslint-disable-next-line require-yield
    return async function* () {
        throw new Error(error);
    };
}

function hangUntilAbort(onStarted?: () => void): ScriptedCall {
    // eslint-disable-next-line require-yield
    return async function* (request) {
        onStarted?.();
        await new Promise<void>((resolve) => {
            if (request.signal.aborted) {
                resolve();
            } else {
                request.signal.addEventListener("abort", () => resolve(), {
                    once: true,
                });
            }
        });
        throw new Error("aborted");
    };
}

class FakeModelRegistry implements IModelRegistry {
    requests: ModelStreamRequest[] = [];
    resolved: Array<ResolvedModel["descriptor"]> = [];
    private next = 0;

    constructor(private readonly calls: ScriptedCall[]) {}

    async resolve(
        descriptor: ResolvedModel["descriptor"],
    ): Promise<ResolvedModel> {
        this.resolved.push(descriptor);
        return {
            descriptor,
            // Identity encoding: tests assert on structural messages directly.
            encodeMessages: (messages) => messages as unknown as JsonValue[],
            stream: (request) => {
                this.requests.push(request);
                const call = this.calls[this.next++];
                if (!call) {
                    throw new Error("no scripted model call remaining");
                }
                return call(request);
            },
        };
    }
}

function syncTool(
    descriptor: z.infer<typeof ToolDescriptor>,
    execute: SyncRuntimeTool["execute"],
): SyncRuntimeTool {
    return {
        descriptor: descriptor as SyncRuntimeTool["descriptor"],
        execute,
    };
}

const defaultTools: RuntimeTool[] = [
    syncTool(echoDescriptor, async (input) => ({
        output: { echoed: (input ?? null) as JsonValue },
        isError: false,
    })),
    { descriptor: fetchDescriptor as { execution: "async" } & typeof fetchDescriptor },
    { descriptor: askHumanDescriptor as { execution: "async" } & typeof askHumanDescriptor },
];

class FakeToolRegistry implements IToolRegistry {
    constructor(private readonly tools: RuntimeTool[]) {}

    async resolve(
        descriptor: z.infer<typeof ToolDescriptor>,
    ): Promise<RuntimeTool> {
        const tool = this.tools.find(
            (t) => t.descriptor.toolId === descriptor.toolId,
        );
        if (!tool) {
            throw new TurnDependencyError(`no live tool for ${descriptor.toolId}`);
        }
        return tool;
    }
}

type CheckerRule = "allow" | { request: JsonValue } | "throw";

class FakePermissionChecker implements IPermissionChecker {
    calls: PermissionCheckInput[] = [];

    constructor(private readonly rules: Record<string, CheckerRule> = {}) {}

    async check(input: PermissionCheckInput) {
        this.calls.push(input);
        const rule = this.rules[input.toolName] ?? "allow";
        if (rule === "allow") {
            return { required: false as const };
        }
        if (rule === "throw") {
            throw new Error("checker exploded");
        }
        return { required: true as const, request: rule.request };
    }
}

class FakePermissionClassifier implements IPermissionClassifier {
    batches: PermissionClassificationInput[][] = [];
    contexts: Array<{ turnId: string; messageCount: number }> = [];

    constructor(
        private readonly impl?: (
            requests: PermissionClassificationInput[],
        ) => PermissionClassification[],
        private readonly throws?: string,
    ) {}

    async classify(
        batch: PermissionClassificationBatch,
    ): Promise<PermissionClassification[]> {
        this.batches.push(batch.requests);
        this.contexts.push({
            turnId: batch.turnId,
            messageCount: batch.messages.length,
        });
        if (this.throws) {
            throw new Error(this.throws);
        }
        if (!this.impl) {
            throw new Error("classifier must not be called in this test");
        }
        return this.impl(batch.requests);
    }
}

class FakeAgentResolver implements IAgentResolver {
    constructor(
        private readonly agent: z.infer<typeof ResolvedAgent>,
        private readonly error?: string,
    ) {}

    async resolve() {
        if (this.error) {
            throw new Error(this.error);
        }
        return this.agent;
    }
}

class FakeBus {
    events: TurnLifecycleEvent[] = [];
    publish(event: TurnLifecycleEvent): void {
        this.events.push(event);
    }
}

class FakeTurnEventBus implements ITurnEventBus {
    events: TurnBusEvent[] = [];
    publish(event: TurnBusEvent): void {
        this.events.push(event);
    }
    subscribe(): () => void {
        return () => {};
    }
    subscribeAll(): () => void {
        return () => {};
    }
}

class FakeIdGen {
    private n: number;
    constructor(start = 0) {
        this.n = start;
    }
    async next(): Promise<string> {
        this.n += 1;
        return `2026-07-02T10-00-00Z-${String(this.n).padStart(7, "0")}-000`;
    }
}

class FakeClock {
    now(): string {
        return TS;
    }
}

function makeRuntime(opts: {
    models?: ScriptedCall[];
    tools?: RuntimeTool[];
    checker?: FakePermissionChecker;
    classifier?: FakePermissionClassifier;
    agent?: z.infer<typeof ResolvedAgent>;
    agentError?: string;
    repo?: InMemoryTurnRepo;
    idStart?: number;
    modelRegistry?: IModelRegistry;
    toolRegistry?: IToolRegistry;
    channelRunGuard?: IChannelRunGuard;
    // A real checker instead of the fake (VibeMind: trusted MCP tool tests).
    realChecker?: IPermissionChecker;
} = {}) {
    const repo = opts.repo ?? new InMemoryTurnRepo();
    const models = new FakeModelRegistry(opts.models ?? []);
    const checker = opts.checker ?? new FakePermissionChecker();
    const classifier = opts.classifier ?? new FakePermissionClassifier();
    const bus = new FakeBus();
    const turnEventBus = new FakeTurnEventBus();
    const usage = new FakeUsageReporter();
    const runtime = new TurnRuntime({
        turnRepo: repo,
        idGenerator: new FakeIdGen(opts.idStart ?? 0),
        clock: new FakeClock(),
        agentResolver: new FakeAgentResolver(opts.agent ?? defaultAgent, opts.agentError),
        modelRegistry: opts.modelRegistry ?? models,
        toolRegistry: opts.toolRegistry ?? new FakeToolRegistry(opts.tools ?? defaultTools),
        contextResolver: new TurnRepoContextResolver({ turnRepo: repo }),
        permissionChecker: opts.realChecker ?? checker,
        permissionClassifier: classifier,
        lifecycleBus: bus,
        turnEventBus,
        usageReporter: usage,
        ...(opts.channelRunGuard ? { channelRunGuard: opts.channelRunGuard } : {}),
    });
    return { runtime, repo, models, checker, classifier, bus, turnEventBus, usage };
}

async function newTurn(
    runtime: TurnRuntime,
    overrides: Partial<Parameters<TurnRuntime["createTurn"]>[0]> = {},
): Promise<string> {
    return runtime.createTurn({
        agent: { agentId: "copilot" },
        context: [],
        input: user("hello"),
        config: { humanAvailable: true },
        ...overrides,
    });
}

async function settle(execution: TurnExecution): Promise<{
    outcome?: TurnOutcome;
    error?: unknown;
    events: TurnStreamEvent[];
}> {
    const events: TurnStreamEvent[] = [];
    const consumer = (async () => {
        try {
            for await (const event of execution.events) {
                events.push(event);
            }
        } catch {
            // Infrastructure failures also reject the outcome; tests assert there.
        }
    })();
    let outcome: TurnOutcome | undefined;
    let error: unknown;
    try {
        outcome = await execution.outcome;
    } catch (err) {
        error = err;
    }
    await consumer;
    return { outcome, error, events };
}

async function advanceAndSettle(
    runtime: TurnRuntime,
    turnId: string,
    input?: Parameters<TurnRuntime["advanceTurn"]>[1],
    options?: Parameters<TurnRuntime["advanceTurn"]>[2],
) {
    return settle(runtime.advanceTurn(turnId, input, options));
}

class FakeUsageReporter {
    reports: Array<{
        agentId: string;
        analytics: { useCase: string; subUseCase?: string };
        model: { provider: string; model: string };
        usage: Record<string, number | undefined>;
    }> = [];
    reportModelUsage(report: {
        agentId: string;
        analytics: { useCase: string; subUseCase?: string };
        model: { provider: string; model: string };
        usage: Record<string, number | undefined>;
    }): void {
        this.reports.push(report);
    }
}

function typesOf(events: Array<{ type: string }>): string[] {
    return events.map((e) => e.type);
}

// The fake model's identity encoding passes structural messages through.
function sentMessages(request: ModelStreamRequest) {
    return request.messages as Array<{
        role: string;
        content?: unknown;
        toolCallId?: string;
    }>;
}

async function persisted(
    repo: InMemoryTurnRepo,
    turnId: string,
): Promise<Array<z.infer<typeof TurnEvent>>> {
    return repo.read(turnId);
}

// ---------------------------------------------------------------------------
// §26.1 Plain model response
// ---------------------------------------------------------------------------

describe("plain model response (26.1)", () => {
    it("defaults pre-attribution turn records to copilot_chat", async () => {
        const contexts: Array<ReturnType<typeof getCurrentUseCase>> = [];
        const legacyCall: ScriptedCall = async function* () {
            contexts.push(getCurrentUseCase());
            yield completedResp(assistantText("done"));
        };
        const { runtime, repo, usage } = makeRuntime({
            models: [legacyCall],
        });
        const turnId = await newTurn(runtime);
        const legacyLog = await repo.read(turnId);
        if (legacyLog[0].type !== "turn_created") {
            throw new Error("fixture has no turn_created event");
        }
        delete legacyLog[0].analytics;
        repo.seed(legacyLog);

        const { outcome } = await advanceAndSettle(runtime, turnId);

        expect(outcome?.status).toBe("completed");
        expect(contexts).toEqual([
            { useCase: "copilot_chat", agentName: "copilot" },
        ]);
        expect(usage.reports[0].analytics).toEqual({
            useCase: "copilot_chat",
        });
    });

    it("runs one model step to completion with exact persisted request", async () => {
        const { runtime, repo, models, bus, usage } = makeRuntime({
            models: [
                respond(
                    { type: "text_delta", delta: "do" },
                    { type: "step_event", event: { type: "text_end", text: "done" } },
                    { type: "text_delta", delta: "ne" },
                    completedResp(assistantText("done")),
                ),
            ],
        });
        const turnId = await newTurn(runtime);
        const { outcome, events } = await advanceAndSettle(runtime, turnId);

        expect(outcome).toMatchObject({
            status: "completed",
            output: assistantText("done"),
            finishReason: "stop",
        });

        const log = await persisted(repo, turnId);
        expect(typesOf(log)).toEqual([
            "turn_created",
            "model_call_requested",
            "model_step_event",
            "model_call_completed",
            "turn_completed",
        ]);
        const request = log[1];
        expect(request).toMatchObject({
            modelCallIndex: 0,
            request: { messages: ["input"] },
        });
        // The model received the composed payload: resolved system prompt,
        // snapshot tools, encoded messages.
        expect(models.requests[0].systemPrompt).toBe("SYS");
        expect(sentMessages(models.requests[0])).toEqual([user("hello")]);
        // One usage report per completed model call, after the durable append.
        expect(usage.reports).toEqual([
            {
                agentId: "copilot",
                analytics: { useCase: "copilot_chat" },
                model: defaultAgent.model,
                usage: { inputTokens: 10, outputTokens: 5, totalTokens: 15 },
            },
        ]);
        // Deltas are streamed but never persisted.
        expect(events.filter((e) => e.type === "text_delta")).toHaveLength(2);
        expect(typesOf(log)).not.toContain("text_delta");
        // Terminal event duplicates output and aggregate usage.
        const terminal = log[log.length - 1];
        expect(terminal).toMatchObject({
            type: "turn_completed",
            output: assistantText("done"),
            usage: { inputTokens: 10, outputTokens: 5, totalTokens: 15 },
        });
        // Lifecycle bus events are emitted but not persisted.
        expect(bus.events.map((e) => e.type)).toEqual([
            "turn-processing-start",
            "turn-processing-end",
        ]);
    });

    it("streams durable events only after persistence, matching the file", async () => {
        const { runtime, repo } = makeRuntime({
            models: [respond(completedResp(assistantText("done")))],
        });
        const turnId = await newTurn(runtime);
        const { events } = await advanceAndSettle(runtime, turnId);
        const durable = events.filter(
            (e) => e.type !== "text_delta" && e.type !== "reasoning_delta",
        );
        const log = await persisted(repo, turnId);
        expect(durable).toEqual(log.slice(1));
    });

    it("outcome resolves without consuming the event stream", async () => {
        const { runtime } = makeRuntime({
            models: [respond(completedResp(assistantText("done")))],
        });
        const turnId = await newTurn(runtime);
        const execution = runtime.advanceTurn(turnId);
        const outcome = await execution.outcome;
        expect(outcome.status).toBe("completed");
    });
});

// ---------------------------------------------------------------------------
// Per-turn reasoning effort (turn_created.config → per-call parameters)
// ---------------------------------------------------------------------------

describe("per-turn reasoning effort", () => {
    it("stamps the turn's reasoningEffort into every model call's persisted parameters", async () => {
        const { runtime, repo, models } = makeRuntime({
            models: [
                respond(completedResp(assistantCalls(toolCallPart("A", "echo", { i: 1 })))),
                respond(completedResp(assistantText("done"))),
            ],
        });
        const turnId = await newTurn(runtime, {
            config: { humanAvailable: true, reasoningEffort: "high" },
        });
        const { outcome } = await advanceAndSettle(runtime, turnId);
        expect(outcome?.status).toBe("completed");

        const log = await persisted(repo, turnId);
        const requests = log.filter((e) => e.type === "model_call_requested");
        expect(requests).toHaveLength(2);
        for (const event of requests) {
            expect(
                event.type === "model_call_requested"
                    ? event.request.parameters
                    : undefined,
            ).toEqual({ reasoningEffort: "high" });
        }
        // The live stream received the persisted parameters verbatim.
        expect(models.requests[0].parameters).toEqual({ reasoningEffort: "high" });
        expect(models.requests[1].parameters).toEqual({ reasoningEffort: "high" });
        // And the effort rides the durable turn_created config.
        const created = log[0];
        expect(
            created.type === "turn_created" ? created.config.reasoningEffort : undefined,
        ).toBe("high");
    });

    it("leaves parameters empty when no effort is set (auto)", async () => {
        const { runtime, repo, models } = makeRuntime({
            models: [respond(completedResp(assistantText("done")))],
        });
        const turnId = await newTurn(runtime);
        await advanceAndSettle(runtime, turnId);
        const log = await persisted(repo, turnId);
        const request = log.find((e) => e.type === "model_call_requested");
        expect(
            request?.type === "model_call_requested"
                ? request.request.parameters
                : undefined,
        ).toEqual({});
        expect(models.requests[0].parameters).toEqual({});
    });
});

// ---------------------------------------------------------------------------
// §26.2 Mixed sync and async tools
// ---------------------------------------------------------------------------

describe("mixed sync and async tools (26.2)", () => {
    it("executes sync tools, suspends on async, and preserves source order in the next request", async () => {
        const batch = assistantCalls(
            toolCallPart("A", "echo", { i: 1 }),
            toolCallPart("B", "fetch", { i: 2 }),
            toolCallPart("C", "echo", { i: 3 }),
            toolCallPart("D", "fetch", { i: 4 }),
        );
        const { runtime, repo, models } = makeRuntime({
            models: [
                respond(completedResp(batch)),
                respond(completedResp(assistantText("done"))),
            ],
        });
        const turnId = await newTurn(runtime);

        const first = await advanceAndSettle(runtime, turnId);
        expect(first.outcome).toMatchObject({
            status: "suspended",
            pendingAsyncTools: [
                expect.objectContaining({ toolCallId: "B" }),
                expect.objectContaining({ toolCallId: "D" }),
            ],
        });

        // Async results arrive in reverse order.
        const second = await advanceAndSettle(runtime, turnId, {
            type: "async_tool_result",
            toolCallId: "D",
            result: { output: "d-result", isError: false },
        });
        expect(second.outcome?.status).toBe("suspended");

        const third = await advanceAndSettle(runtime, turnId, {
            type: "async_tool_result",
            toolCallId: "B",
            result: { output: "b-result", isError: false },
        });
        expect(third.outcome?.status).toBe("completed");

        // The next model request carries results in original source order
        // even though physical completion order was A, C, D, B.
        const log = await persisted(repo, turnId);
        const secondRequest = log.find(
            (e) => e.type === "model_call_requested" && e.modelCallIndex === 1,
        );
        expect(secondRequest).toBeDefined();
        expect(
            secondRequest?.type === "model_call_requested"
                ? secondRequest.request.messages
                : [],
        ).toEqual([
            "assistant:0",
            "toolResult:A",
            "toolResult:B",
            "toolResult:C",
            "toolResult:D",
        ]);
        // The live model call saw the results in source order.
        expect(
            sentMessages(models.requests[1])
                .filter((m) => m.role === "tool")
                .map((m) => m.toolCallId),
        ).toEqual(["A", "B", "C", "D"]);
        // Byte-for-byte property: the durable file plus the shared composer
        // reproduces exactly what the model received.
        const state = reduceTurn(log);
        for (const index of [0, 1]) {
            const composed = composeModelRequest(state, index, [], defaultAgent, (m) => m as never);
            expect(composed.messages).toEqual(models.requests[index].messages);
            expect(composed.systemPrompt).toBe(models.requests[index].systemPrompt);
            expect(composed.tools).toEqual(models.requests[index].tools);
        }
        // Size guard: request events stay reference-sized — the transcript
        // duplication this design removes must not creep back.
        for (const event of log) {
            if (event.type === "model_call_requested") {
                expect(JSON.stringify(event).length).toBeLessThan(2048);
            }
        }
    });

    it("rejects async results for calls that are not pending", async () => {
        const { runtime } = makeRuntime({
            models: [respond(completedResp(assistantText("done")))],
        });
        const turnId = await newTurn(runtime);
        await advanceAndSettle(runtime, turnId);
        const { error } = await advanceAndSettle(runtime, turnId, {
            type: "async_tool_result",
            toolCallId: "ghost",
            result: { output: "x", isError: false },
        });
        expect(error).toBeInstanceOf(TurnInputError);
    });
});

// ---------------------------------------------------------------------------
// §26.3 Partial human permission decisions
// ---------------------------------------------------------------------------

describe("partial human permission decisions (26.3)", () => {
    async function setup() {
        const batch = assistantCalls(
            toolCallPart("P1", "echo"),
            toolCallPart("P2", "echo"),
            toolCallPart("F1", "fetch"),
        );
        const fixture = makeRuntime({
            models: [
                respond(completedResp(batch)),
                respond(completedResp(assistantText("done"))),
            ],
            checker: new FakePermissionChecker({
                echo: { request: { kind: "command" } },
            }),
        });
        const turnId = await newTurn(fixture.runtime);
        const first = await advanceAndSettle(fixture.runtime, turnId);
        return { ...fixture, turnId, first };
    }

    it("records all required permissions and exposes allowed async tools in one suspension", async () => {
        const { first } = await setup();
        expect(first.outcome).toMatchObject({
            status: "suspended",
            pendingPermissions: [
                expect.objectContaining({ toolCallId: "P1" }),
                expect.objectContaining({ toolCallId: "P2" }),
            ],
            pendingAsyncTools: [expect.objectContaining({ toolCallId: "F1" })],
        });
    });

    it("one approval advances only its tool; denial yields an error result; no model call until all settle", async () => {
        const { runtime, repo, turnId } = await setup();

        const afterAllow = await advanceAndSettle(runtime, turnId, {
            type: "permission_decision",
            toolCallId: "P1",
            decision: "allow",
            answeredBy: "human",
        });
        expect(afterAllow.outcome).toMatchObject({
            status: "suspended",
            pendingPermissions: [expect.objectContaining({ toolCallId: "P2" })],
        });
        let log = await persisted(repo, turnId);
        expect(
            log.some(
                (e) => e.type === "tool_result" && e.toolCallId === "P1" && e.source === "sync",
            ),
        ).toBe(true);

        // Async result may arrive while a permission is still unresolved.
        const afterAsync = await advanceAndSettle(runtime, turnId, {
            type: "async_tool_result",
            toolCallId: "F1",
            result: { output: "fetched", isError: false },
        });
        expect(afterAsync.outcome?.status).toBe("suspended");

        const afterDeny = await advanceAndSettle(runtime, turnId, {
            type: "permission_decision",
            toolCallId: "P2",
            decision: "deny",
            answeredBy: "human",
        });
        expect(afterDeny.outcome?.status).toBe("completed");

        log = await persisted(repo, turnId);
        const denial = log.find(
            (e) => e.type === "tool_result" && e.toolCallId === "P2",
        );
        expect(denial).toMatchObject({
            source: "runtime",
            result: { isError: true },
        });
        // Exactly two model calls: the batch, then the follow-up.
        expect(log.filter((e) => e.type === "model_call_requested")).toHaveLength(2);
    });

    it("rejects decisions for permissions that are not pending", async () => {
        const { runtime, turnId } = await setup();
        await advanceAndSettle(runtime, turnId, {
            type: "permission_decision",
            toolCallId: "P1",
            decision: "allow",
            answeredBy: "human",
        });
        const { error } = await advanceAndSettle(runtime, turnId, {
            type: "permission_decision",
            toolCallId: "P1",
            decision: "deny",
            answeredBy: "human",
        });
        expect(error).toBeInstanceOf(TurnInputError);
    });
});

// ---------------------------------------------------------------------------
// §26.4 Automatic permission classification
// ---------------------------------------------------------------------------

describe("automatic permission classification (26.4)", () => {
    const batch = assistantCalls(
        toolCallPart("CA", "echo"),
        toolCallPart("CD", "echo"),
        toolCallPart("CF", "echo"),
    );
    const checkerRules = { echo: { request: { kind: "command" as const } } };
    const classifierImpl = (requests: PermissionClassificationInput[]) =>
        requests.map((r): PermissionClassification => {
            const decision =
                r.toolCallId === "CA" ? "allow" : r.toolCallId === "CD" ? "deny" : "defer";
            return { toolCallId: r.toolCallId, decision, reason: `because ${decision}` };
        });

    it("handles allow, deny, and defer in one batch with a human available", async () => {
        const { runtime, repo, classifier } = makeRuntime({
            models: [
                respond(completedResp(batch)),
                respond(completedResp(assistantText("done"))),
            ],
            checker: new FakePermissionChecker(checkerRules),
            classifier: new FakePermissionClassifier(classifierImpl),
        });
        const turnId = await newTurn(runtime, {
            config: { humanAvailable: true, autoPermission: true },
        });
        const { outcome } = await advanceAndSettle(runtime, turnId);

        // Denied and deferred calls both escalate to the human.
        expect(outcome).toMatchObject({
            status: "suspended",
            pendingPermissions: [
                expect.objectContaining({ toolCallId: "CD" }),
                expect.objectContaining({ toolCallId: "CF" }),
            ],
        });
        expect(classifier.batches).toHaveLength(1);
        expect(classifier.batches[0].map((r) => r.toolCallId)).toEqual([
            "CA",
            "CD",
            "CF",
        ]);
        // Conversation context reaches the classifier: input + batch response.
        expect(classifier.contexts[0]).toEqual({
            turnId,
            messageCount: 2,
        });

        let log = await persisted(repo, turnId);
        // Classifier provenance and effective decisions are distinct records:
        // the deny is on record but only the allow resolved.
        expect(
            log.filter((e) => e.type === "tool_permission_classified"),
        ).toHaveLength(3);
        expect(log.filter((e) => e.type === "tool_permission_resolved")).toEqual([
            expect.objectContaining({ toolCallId: "CA", decision: "allow", source: "classifier" }),
        ]);
        expect(
            log.some((e) => e.type === "tool_result" && e.toolCallId === "CA" && e.source === "sync"),
        ).toBe(true);

        // The human overrides the classifier's deny; their decisions resolve.
        await advanceAndSettle(runtime, turnId, {
            type: "permission_decision",
            toolCallId: "CD",
            decision: "allow",
            answeredBy: "human",
        });
        const final = await advanceAndSettle(runtime, turnId, {
            type: "permission_decision",
            toolCallId: "CF",
            decision: "deny",
            answeredBy: "human",
        });
        expect(final.outcome?.status).toBe("completed");

        log = await persisted(repo, turnId);
        expect(
            log.find(
                (e) => e.type === "tool_permission_resolved" && e.toolCallId === "CD",
            ),
        ).toMatchObject({ decision: "allow", source: "human" });
        expect(
            log.some((e) => e.type === "tool_result" && e.toolCallId === "CD" && e.source === "sync"),
        ).toBe(true);
    });

    it("denies deferred and denied calls when no human is available", async () => {
        const { runtime, repo } = makeRuntime({
            models: [
                respond(completedResp(batch)),
                respond(completedResp(assistantText("done"))),
            ],
            checker: new FakePermissionChecker(checkerRules),
            classifier: new FakePermissionClassifier(classifierImpl),
        });
        const turnId = await newTurn(runtime, {
            config: { humanAvailable: false, autoPermission: true },
        });
        const { outcome } = await advanceAndSettle(runtime, turnId);
        expect(outcome?.status).toBe("completed");
        const log = await persisted(repo, turnId);
        expect(
            log.find(
                (e) => e.type === "tool_permission_resolved" && e.toolCallId === "CF",
            ),
        ).toMatchObject({ decision: "deny", source: "human_unavailable" });
        // The classifier's deny hard-denies with its reason on the result.
        expect(
            log.find(
                (e) => e.type === "tool_permission_resolved" && e.toolCallId === "CD",
            ),
        ).toMatchObject({ decision: "deny", source: "classifier" });
        expect(
            log.find((e) => e.type === "tool_result" && e.toolCallId === "CD"),
        ).toMatchObject({
            source: "runtime",
            result: { isError: true, output: "Permission denied: because deny" },
        });
        expect(
            log.some(
                (e) => e.type === "tool_invocation_requested" && e.toolCallId === "CD",
            ),
        ).toBe(false);
    });

    it("classifier failure records the failure and defers to the human", async () => {
        const { runtime, repo } = makeRuntime({
            models: [respond(completedResp(batch))],
            checker: new FakePermissionChecker(checkerRules),
            classifier: new FakePermissionClassifier(undefined, "classifier exploded"),
        });
        const turnId = await newTurn(runtime, {
            config: { humanAvailable: true, autoPermission: true },
        });
        const { outcome } = await advanceAndSettle(runtime, turnId);
        expect(outcome).toMatchObject({ status: "suspended" });
        expect(
            outcome?.status === "suspended"
                ? outcome.pendingPermissions.map((p) => p.toolCallId)
                : [],
        ).toEqual(["CA", "CD", "CF"]);
        const log = await persisted(repo, turnId);
        expect(
            log.find((e) => e.type === "tool_permission_classification_failed"),
        ).toMatchObject({ toolCallIds: ["CA", "CD", "CF"] });
        // A later advance does not re-classify failed calls.
        const again = await advanceAndSettle(runtime, turnId);
        expect(again.outcome?.status).toBe("suspended");
    });

    it("missing decisions are recorded as per-call classification failures", async () => {
        const { runtime, repo } = makeRuntime({
            models: [respond(completedResp(batch))],
            checker: new FakePermissionChecker(checkerRules),
            classifier: new FakePermissionClassifier((requests) =>
                requests
                    .filter((r) => r.toolCallId !== "CF")
                    .map((r) => ({
                        toolCallId: r.toolCallId,
                        decision: "allow",
                        reason: "ok",
                    })),
            ),
        });
        const turnId = await newTurn(runtime, {
            config: { humanAvailable: true, autoPermission: true },
        });
        const { outcome } = await advanceAndSettle(runtime, turnId);
        expect(outcome).toMatchObject({
            status: "suspended",
            pendingPermissions: [expect.objectContaining({ toolCallId: "CF" })],
        });
        const log = await persisted(repo, turnId);
        expect(
            log.find((e) => e.type === "tool_permission_classification_failed"),
        ).toMatchObject({ toolCallIds: ["CF"] });
    });

    it("manual mode never calls the classifier", async () => {
        const classifier = new FakePermissionClassifier(); // throws if called
        const { runtime } = makeRuntime({
            models: [respond(completedResp(batch))],
            checker: new FakePermissionChecker(checkerRules),
            classifier,
        });
        const turnId = await newTurn(runtime, {
            config: { humanAvailable: true, autoPermission: false },
        });
        const { outcome } = await advanceAndSettle(runtime, turnId);
        expect(outcome?.status).toBe("suspended");
        expect(classifier.batches).toHaveLength(0);
    });

    it("checker failure fails closed: recorded, routed to human, never auto-executed", async () => {
        const { runtime, repo, classifier } = makeRuntime({
            models: [respond(completedResp(assistantCalls(toolCallPart("X", "echo"))))],
            checker: new FakePermissionChecker({ echo: "throw" }),
            classifier: new FakePermissionClassifier(() => [
                { toolCallId: "X", decision: "allow", reason: "should not matter" },
            ]),
        });
        const turnId = await newTurn(runtime, {
            config: { humanAvailable: true, autoPermission: true },
        });
        const { outcome } = await advanceAndSettle(runtime, turnId);
        expect(outcome).toMatchObject({
            status: "suspended",
            pendingPermissions: [expect.objectContaining({ toolCallId: "X" })],
        });
        // The classifier is bypassed for checker-error calls.
        expect(classifier.batches).toHaveLength(0);
        const log = await persisted(repo, turnId);
        expect(
            log.find((e) => e.type === "tool_permission_required"),
        ).toMatchObject({ checkerError: "checker exploded" });
        expect(log.some((e) => e.type === "tool_invocation_requested")).toBe(false);
    });

    it("checker failure with no human denies without executing", async () => {
        const { runtime, repo } = makeRuntime({
            models: [
                respond(completedResp(assistantCalls(toolCallPart("X", "echo")))),
                respond(completedResp(assistantText("done"))),
            ],
            checker: new FakePermissionChecker({ echo: "throw" }),
        });
        const turnId = await newTurn(runtime, {
            config: { humanAvailable: false, autoPermission: false },
        });
        const { outcome } = await advanceAndSettle(runtime, turnId);
        expect(outcome?.status).toBe("completed");
        const log = await persisted(repo, turnId);
        expect(
            log.find((e) => e.type === "tool_permission_resolved"),
        ).toMatchObject({ decision: "deny", source: "human_unavailable" });
        expect(log.some((e) => e.type === "tool_invocation_requested")).toBe(false);
    });
});

// ---------------------------------------------------------------------------
// Human-dependent tools
// ---------------------------------------------------------------------------

describe("human-dependent tools", () => {
    it("restores persisted analytics for the initial and resumed advances", async () => {
        const contexts: Array<ReturnType<typeof getCurrentUseCase>> = [];
        const respondWithContext = (...events: LlmStreamEvent[]): ScriptedCall =>
            async function* () {
                contexts.push(getCurrentUseCase());
                yield* events;
            };
        const { runtime, repo, usage } = makeRuntime({
            models: [
                respondWithContext(
                    completedResp(assistantCalls(toolCallPart("H", "ask-human"))),
                ),
                respondWithContext(completedResp(assistantText("done"))),
            ],
        });
        const analytics = {
            useCase: "live_note_agent" as const,
            subUseCase: "manual",
        };
        const turnId = await newTurn(runtime, { analytics });

        const first = await advanceAndSettle(runtime, turnId);
        expect(first.outcome?.status).toBe("suspended");

        const second = await advanceAndSettle(runtime, turnId, {
            type: "async_tool_result",
            toolCallId: "H",
            result: { output: "42", isError: false },
        });
        expect(second.outcome?.status).toBe("completed");

        const [created] = await persisted(repo, turnId);
        expect(created).toMatchObject({ type: "turn_created", analytics });
        expect(contexts).toEqual([
            { ...analytics, agentName: "copilot" },
            { ...analytics, agentName: "copilot" },
        ]);
        expect(usage.reports).toHaveLength(2);
        expect(usage.reports.map((report) => report.analytics)).toEqual([
            analytics,
            analytics,
        ]);
    });

    it("ask-human suspends as a pending async tool when a human is available", async () => {
        const { runtime } = makeRuntime({
            models: [
                respond(completedResp(assistantCalls(toolCallPart("H", "ask-human")))),
                respond(completedResp(assistantText("done"))),
            ],
        });
        const turnId = await newTurn(runtime);
        const first = await advanceAndSettle(runtime, turnId);
        expect(first.outcome).toMatchObject({
            status: "suspended",
            pendingAsyncTools: [expect.objectContaining({ toolCallId: "H" })],
        });
        const second = await advanceAndSettle(runtime, turnId, {
            type: "async_tool_result",
            toolCallId: "H",
            result: { output: "42", isError: false },
        });
        expect(second.outcome?.status).toBe("completed");
    });

    it("requiresHuman tools get an immediate error result when no human is available", async () => {
        const { runtime, repo } = makeRuntime({
            models: [
                respond(completedResp(assistantCalls(toolCallPart("H", "ask-human")))),
                respond(completedResp(assistantText("done"))),
            ],
        });
        const turnId = await newTurn(runtime, {
            config: { humanAvailable: false },
        });
        const { outcome } = await advanceAndSettle(runtime, turnId);
        expect(outcome?.status).toBe("completed");
        const log = await persisted(repo, turnId);
        expect(
            log.some((e) => e.type === "tool_invocation_requested" && e.toolCallId === "H"),
        ).toBe(true);
        expect(log.find((e) => e.type === "tool_result" && e.toolCallId === "H")).toMatchObject({
            source: "runtime",
            result: { isError: true },
        });
    });
});

// ---------------------------------------------------------------------------
// §26.5 Cancellation
// ---------------------------------------------------------------------------

describe("cancellation (26.5)", () => {
    it("cancels a suspended turn via the cancel input", async () => {
        const { runtime, repo } = makeRuntime({
            models: [
                respond(completedResp(assistantCalls(toolCallPart("B", "fetch")))),
            ],
        });
        const turnId = await newTurn(runtime);
        await advanceAndSettle(runtime, turnId);

        const { outcome } = await advanceAndSettle(runtime, turnId, {
            type: "cancel",
            reason: "user stop",
        });
        expect(outcome).toMatchObject({ status: "cancelled", reason: "user stop" });

        const log = await persisted(repo, turnId);
        expect(log.find((e) => e.type === "tool_result" && e.toolCallId === "B")).toMatchObject({
            source: "runtime",
            result: { isError: true },
        });
        expect(log[log.length - 1]).toMatchObject({
            type: "turn_cancelled",
            reason: "user stop",
        });

        // Late external inputs are rejected.
        const late = await advanceAndSettle(runtime, turnId, {
            type: "async_tool_result",
            toolCallId: "B",
            result: { output: "late", isError: false },
        });
        expect(late.error).toBeInstanceOf(TurnInputError);
    });

    it("cancels during a model call via the abort signal", async () => {
        const controller = new AbortController();
        let abortNow: (() => void) | undefined;
        const started = new Promise<void>((resolve) => {
            abortNow = () => resolve();
        });
        const { runtime, repo } = makeRuntime({
            models: [hangUntilAbort(() => abortNow?.())],
        });
        const turnId = await newTurn(runtime);
        const execution = runtime.advanceTurn(turnId, undefined, {
            signal: controller.signal,
        });
        await started;
        controller.abort();
        const { outcome } = await settle(execution);
        expect(outcome?.status).toBe("cancelled");
        const log = await persisted(repo, turnId);
        expect(typesOf(log)).toEqual([
            "turn_created",
            "model_call_requested",
            "model_call_failed",
            "turn_cancelled",
        ]);
    });

    it("cancels during a sync tool with a synthetic result", async () => {
        const controller = new AbortController();
        const tools: RuntimeTool[] = [
            syncTool(echoDescriptor, async (_input, ctx: ToolExecutionContext) => {
                controller.abort();
                if (!ctx.signal.aborted) {
                    await new Promise<void>((resolve) => {
                        ctx.signal.addEventListener("abort", () => resolve(), {
                            once: true,
                        });
                    });
                }
                throw new Error("aborted mid-tool");
            }),
            { descriptor: fetchDescriptor as { execution: "async" } & typeof fetchDescriptor },
            { descriptor: askHumanDescriptor as { execution: "async" } & typeof askHumanDescriptor },
        ];
        const { runtime, repo } = makeRuntime({
            models: [respond(completedResp(assistantCalls(toolCallPart("S", "echo"))))],
            tools,
        });
        const turnId = await newTurn(runtime);
        const { outcome } = await advanceAndSettle(runtime, turnId, undefined, {
            signal: controller.signal,
        });
        expect(outcome?.status).toBe("cancelled");
        const log = await persisted(repo, turnId);
        expect(log.find((e) => e.type === "tool_result" && e.toolCallId === "S")).toMatchObject({
            source: "runtime",
            result: { isError: true },
        });
        expect(log[log.length - 1].type).toBe("turn_cancelled");
    });
});

// ---------------------------------------------------------------------------
// §26.6 Failures
// ---------------------------------------------------------------------------

describe("failures (26.6)", () => {
    it("provider failure appends model and turn failures", async () => {
        const { runtime, repo } = makeRuntime({ models: [failCall("boom")] });
        const turnId = await newTurn(runtime);
        const { outcome } = await advanceAndSettle(runtime, turnId);
        expect(outcome).toMatchObject({ status: "failed", error: "boom" });
        const log = await persisted(repo, turnId);
        expect(typesOf(log)).toEqual([
            "turn_created",
            "model_call_requested",
            "model_call_failed",
            "turn_failed",
        ]);
    });

    it("a stream failure records its cause chain and timing", async () => {
        const cause = Object.assign(new Error("read ETIMEDOUT"), { code: "ETIMEDOUT" });
        const dropped: ScriptedCall = async function* () {
            yield { type: "reasoning_delta", delta: "thinking" };
            throw new TypeError("terminated", { cause });
        };
        const { runtime, repo } = makeRuntime({ models: [dropped] });
        const turnId = await newTurn(runtime);
        const { outcome } = await advanceAndSettle(runtime, turnId);
        expect(outcome).toMatchObject({
            status: "failed",
            error: "terminated [cause: read ETIMEDOUT]",
        });
        const log = await persisted(repo, turnId);
        expect(log.find((e) => e.type === "model_call_failed")).toMatchObject({
            error: "terminated [cause: read ETIMEDOUT]",
            elapsedMs: expect.any(Number),
            idleMs: expect.any(Number),
        });
    });

    it("a sync tool throw becomes an error result and the turn continues", async () => {
        const tools: RuntimeTool[] = [
            syncTool(echoDescriptor, async () => {
                throw new Error("tool exploded");
            }),
            { descriptor: fetchDescriptor as { execution: "async" } & typeof fetchDescriptor },
            { descriptor: askHumanDescriptor as { execution: "async" } & typeof askHumanDescriptor },
        ];
        const { runtime, repo } = makeRuntime({
            models: [
                respond(completedResp(assistantCalls(toolCallPart("T", "echo")))),
                respond(completedResp(assistantText("recovered"))),
            ],
            tools,
        });
        const turnId = await newTurn(runtime);
        const { outcome } = await advanceAndSettle(runtime, turnId);
        expect(outcome).toMatchObject({
            status: "completed",
            output: assistantText("recovered"),
        });
        const log = await persisted(repo, turnId);
        expect(log.find((e) => e.type === "tool_result")).toMatchObject({
            source: "sync",
            result: { output: "tool exploded", isError: true },
        });
    });

    it("an async failure result becomes an error tool result and the turn continues", async () => {
        const { runtime } = makeRuntime({
            models: [
                respond(completedResp(assistantCalls(toolCallPart("B", "fetch")))),
                respond(completedResp(assistantText("done"))),
            ],
        });
        const turnId = await newTurn(runtime);
        await advanceAndSettle(runtime, turnId);
        const { outcome } = await advanceAndSettle(runtime, turnId, {
            type: "async_tool_result",
            toolCallId: "B",
            result: { output: "network unreachable", isError: true },
        });
        expect(outcome?.status).toBe("completed");
    });

    it("unknown tools become runtime error results, not turn failures", async () => {
        const { runtime, repo } = makeRuntime({
            models: [
                respond(completedResp(assistantCalls(toolCallPart("U", "no-such-tool")))),
                respond(completedResp(assistantText("done"))),
            ],
        });
        const turnId = await newTurn(runtime);
        const { outcome } = await advanceAndSettle(runtime, turnId);
        expect(outcome?.status).toBe("completed");
        const log = await persisted(repo, turnId);
        expect(log.find((e) => e.type === "tool_result" && e.toolCallId === "U")).toMatchObject({
            source: "runtime",
            result: { isError: true },
        });
    });

    it("repository errors reject stream and outcome without a false turn_failed", async () => {
        const { runtime } = makeRuntime();
        const execution = runtime.advanceTurn("2026-07-02T10-00-00Z-9999999-000");
        await expect(execution.outcome).rejects.toThrowError(/turn not found/);
        await expect(
            (async () => {
                for await (const event of execution.events) {
                    void event; // drain
                }
            })(),
        ).rejects.toThrowError(/turn not found/);
    });

    it("missing live tools reject the execution and leave the turn unchanged", async () => {
        const { runtime, repo } = makeRuntime({
            models: [respond(completedResp(assistantText("done")))],
            tools: [], // registry knows nothing
        });
        const turnId = await newTurn(runtime);
        const { error } = await advanceAndSettle(runtime, turnId);
        expect(error).toBeInstanceOf(TurnDependencyError);
        expect((await persisted(repo, turnId)).length).toBe(1); // only turn_created
    });

    it("agent resolution failure rejects createTurn without creating a file", async () => {
        const { runtime, repo } = makeRuntime({ agentError: "no such agent" });
        await expect(newTurn(runtime)).rejects.toThrowError("no such agent");
        await expect(
            repo.read("2026-07-02T10-00-00Z-0000001-000"),
        ).rejects.toThrowError(/turn not found/);
    });
});

// ---------------------------------------------------------------------------
// §26.7 Crash recovery
// ---------------------------------------------------------------------------

describe("crash recovery (26.7)", () => {
    const SEED_ID = "2026-07-02T10-00-00Z-0000001-000";

    function seedCreated(config?: {
        autoPermission: boolean;
        humanAvailable: boolean;
        maxModelCalls: number;
    }): z.infer<typeof TurnEvent> {
        return {
            type: "turn_created",
            schemaVersion: 1,
            turnId: SEED_ID,
            ts: TS,
            sessionId: null,
            agent: { requested: { agentId: "copilot" }, resolved: defaultAgent },
            context: [],
            input: user("hello"),
            config: config ?? {
                autoPermission: false,
                humanAvailable: true,
                maxModelCalls: 20,
            },
        };
    }

    function seedRequested(
        index: number,
        refs: string[] = ["input"],
    ): z.infer<typeof TurnEvent> {
        return {
            type: "model_call_requested",
            turnId: SEED_ID,
            ts: TS,
            modelCallIndex: index,
            request: {
                messages: refs,
                parameters: {},
            },
        };
    }

    function seedCompleted(index: number, message: Parameters<typeof completedResp>[0]): z.infer<typeof TurnEvent> {
        return {
            type: "model_call_completed",
            turnId: SEED_ID,
            ts: TS,
            modelCallIndex: index,
            message,
            finishReason: "stop",
            usage: {},
        };
    }

    it("created-only log initiates the first model call", async () => {
        const repo = new InMemoryTurnRepo();
        repo.seed([seedCreated()]);
        const { runtime } = makeRuntime({
            repo,
            models: [respond(completedResp(assistantText("done")))],
        });
        const { outcome } = await advanceAndSettle(runtime, SEED_ID);
        expect(outcome?.status).toBe("completed");
    });

    it("an unmatched model request is closed as interrupted and re-issued", async () => {
        const repo = new InMemoryTurnRepo();
        repo.seed([seedCreated(), seedRequested(0)]);
        const { runtime, models } = makeRuntime({
            repo,
            models: [respond(completedResp(assistantText("done")))],
        });
        const { outcome } = await advanceAndSettle(runtime, SEED_ID);
        expect(outcome?.status).toBe("completed");
        const log = await persisted(repo, SEED_ID);
        expect(typesOf(log)).toEqual([
            "turn_created",
            "model_call_requested",
            "model_call_failed",
            "model_call_requested",
            "model_call_completed",
            "turn_completed",
        ]);
        expect(log[2]).toMatchObject({ error: expect.stringMatching(/interrupted/) });
        expect(models.requests).toHaveLength(1); // only the re-issued call hit the provider
    });

    it("the re-issued call counts against the model-call budget", async () => {
        const repo = new InMemoryTurnRepo();
        repo.seed([
            seedCreated({
                autoPermission: false,
                humanAvailable: true,
                maxModelCalls: 1,
            }),
            seedRequested(0),
        ]);
        const { runtime } = makeRuntime({ repo });
        const { outcome } = await advanceAndSettle(runtime, SEED_ID);
        expect(outcome).toMatchObject({
            status: "failed",
            code: MODEL_CALL_LIMIT_ERROR_CODE,
        });
    });

    it("an unmatched sync invocation gets an indeterminate result and the turn continues", async () => {
        const repo = new InMemoryTurnRepo();
        const batch = assistantCalls(toolCallPart("S", "echo"));
        repo.seed([
            seedCreated(),
            seedRequested(0),
            seedCompleted(0, batch),
            {
                type: "tool_invocation_requested",
                turnId: SEED_ID,
                ts: TS,
                toolCallId: "S",
                toolId: "tool.echo",
                toolName: "echo",
                execution: "sync",
                input: {},
            },
        ]);
        const { runtime } = makeRuntime({
            repo,
            models: [respond(completedResp(assistantText("done")))],
        });
        const { outcome } = await advanceAndSettle(runtime, SEED_ID);
        expect(outcome?.status).toBe("completed");
        const log = await persisted(repo, SEED_ID);
        expect(log.find((e) => e.type === "tool_result" && e.toolCallId === "S")).toMatchObject({
            source: "runtime",
            result: {
                output: expect.stringMatching(/interrupted; its outcome is unknown/),
                isError: true,
            },
        });
        // No turn_failed anywhere: the turn completed.
        expect(typesOf(log)).not.toContain("turn_failed");
    });

    it("an unmatched async invocation remains suspended, appending the missing snapshot", async () => {
        const repo = new InMemoryTurnRepo();
        const batch = assistantCalls(toolCallPart("B", "fetch"));
        repo.seed([
            seedCreated(),
            seedRequested(0),
            seedCompleted(0, batch),
            {
                type: "tool_invocation_requested",
                turnId: SEED_ID,
                ts: TS,
                toolCallId: "B",
                toolId: "tool.fetch",
                toolName: "fetch",
                execution: "async",
                input: {},
            },
        ]);
        const { runtime } = makeRuntime({ repo });
        const { outcome } = await advanceAndSettle(runtime, SEED_ID);
        expect(outcome).toMatchObject({
            status: "suspended",
            pendingAsyncTools: [expect.objectContaining({ toolCallId: "B" })],
        });
        const log = await persisted(repo, SEED_ID);
        expect(log[log.length - 1].type).toBe("turn_suspended");
    });

    it("re-advancing an already-suspended turn appends no duplicate snapshot", async () => {
        const { runtime, repo } = makeRuntime({
            models: [respond(completedResp(assistantCalls(toolCallPart("B", "fetch"))))],
        });
        const turnId = await newTurn(runtime);
        await advanceAndSettle(runtime, turnId);
        const before = (await persisted(repo, turnId)).length;
        const { outcome } = await advanceAndSettle(runtime, turnId);
        expect(outcome?.status).toBe("suspended");
        expect((await persisted(repo, turnId)).length).toBe(before);
    });

    it("a completed tool batch proceeds to the next model call", async () => {
        const repo = new InMemoryTurnRepo();
        const batch = assistantCalls(toolCallPart("S", "echo"));
        repo.seed([
            seedCreated(),
            seedRequested(0),
            seedCompleted(0, batch),
            {
                type: "tool_invocation_requested",
                turnId: SEED_ID,
                ts: TS,
                toolCallId: "S",
                toolId: "tool.echo",
                toolName: "echo",
                execution: "sync",
                input: {},
            },
            {
                type: "tool_result",
                turnId: SEED_ID,
                ts: TS,
                toolCallId: "S",
                toolName: "echo",
                source: "sync",
                result: { output: "ok", isError: false },
            },
        ]);
        const { runtime, models } = makeRuntime({
            repo,
            models: [respond(completedResp(assistantText("done")))],
        });
        const { outcome } = await advanceAndSettle(runtime, SEED_ID);
        expect(outcome?.status).toBe("completed");
        expect(
            sentMessages(models.requests[0]).filter((m) => m.role === "tool"),
        ).toHaveLength(1);
    });

    it("a permission resolved allow before invocation safely invokes the tool", async () => {
        const repo = new InMemoryTurnRepo();
        const batch = assistantCalls(toolCallPart("P", "echo"));
        repo.seed([
            seedCreated(),
            seedRequested(0),
            seedCompleted(0, batch),
            {
                type: "tool_permission_required",
                turnId: SEED_ID,
                ts: TS,
                toolCallId: "P",
                toolName: "echo",
                request: {},
            },
            {
                type: "tool_permission_resolved",
                turnId: SEED_ID,
                ts: TS,
                toolCallId: "P",
                decision: "allow",
                source: "human",
            },
        ]);
        const { runtime, repo: r } = makeRuntime({
            repo,
            models: [respond(completedResp(assistantText("done")))],
        });
        const { outcome } = await advanceAndSettle(runtime, SEED_ID);
        expect(outcome?.status).toBe("completed");
        const log = await persisted(r, SEED_ID);
        expect(log.some((e) => e.type === "tool_invocation_requested" && e.toolCallId === "P")).toBe(true);
        expect(log.find((e) => e.type === "tool_result" && e.toolCallId === "P")).toMatchObject({
            source: "sync",
            result: { isError: false },
        });
    });

    it("a terminal turn returns its outcome and performs no writes", async () => {
        const { runtime, repo } = makeRuntime({
            models: [respond(completedResp(assistantText("done")))],
        });
        const turnId = await newTurn(runtime);
        await advanceAndSettle(runtime, turnId);
        const before = (await persisted(repo, turnId)).length;

        const again = await advanceAndSettle(runtime, turnId);
        expect(again.outcome).toMatchObject({
            status: "completed",
            output: assistantText("done"),
        });
        expect((await persisted(repo, turnId)).length).toBe(before);

        const withInput = await advanceAndSettle(runtime, turnId, {
            type: "cancel",
        });
        expect(withInput.error).toBeInstanceOf(TurnInputError);
    });
});

// ---------------------------------------------------------------------------
// §26.8 Historical and live reconstruction
// ---------------------------------------------------------------------------

describe("agent snapshot inheritance", () => {
    it("inherits system prompt + tools from an identical context predecessor", async () => {
        const { runtime, repo, models } = makeRuntime({
            models: [
                respond(completedResp(assistantText("first"))),
                respond(completedResp(assistantText("second"))),
            ],
        });
        const first = await newTurn(runtime, { sessionId: "S" });
        await advanceAndSettle(runtime, first);

        const second = await runtime.createTurn({
            agent: { agentId: "copilot" },
            sessionId: "S",
            context: { previousTurnId: first },
            input: user("again"),
            config: { humanAvailable: true },
        });
        const created = (await persisted(repo, second))[0];
        expect(created.type === "turn_created" ? created.agent.resolved : null).toEqual({
            agentId: "copilot",
            model: defaultAgent.model,
            inheritedFrom: first,
        });

        // The inherited turn still sends the full materialized snapshot.
        const { outcome } = await advanceAndSettle(runtime, second);
        expect(outcome?.status).toBe("completed");
        expect(models.requests[1].systemPrompt).toBe("SYS");
        expect(models.requests[1].tools).toEqual(defaultAgent.tools);
    });

    it("a model switch still inherits the prompt and tools (model stays concrete)", async () => {
        const repo = new InMemoryTurnRepo();
        const a = makeRuntime({
            repo,
            models: [respond(completedResp(assistantText("first")))],
        });
        const first = await newTurn(a.runtime, { sessionId: "S" });
        await advanceAndSettle(a.runtime, first);

        const switched = {
            ...defaultAgent,
            model: { provider: "anthropic", model: "claude-x" },
        };
        const b = makeRuntime({
            repo,
            agent: switched,
            idStart: 200,
            models: [respond(completedResp(assistantText("second")))],
        });
        const second = await b.runtime.createTurn({
            agent: { agentId: "copilot" },
            sessionId: "S",
            context: { previousTurnId: first },
            input: user("again"),
            config: { humanAvailable: true },
        });
        const created = (await persisted(repo, second))[0];
        expect(created.type === "turn_created" ? created.agent.resolved : null).toEqual({
            agentId: "copilot",
            model: { provider: "anthropic", model: "claude-x" },
            inheritedFrom: first,
        });
        const { outcome } = await advanceAndSettle(b.runtime, second);
        expect(outcome?.status).toBe("completed");
        // The switched model was resolved; prompt/tools came through the chain.
        expect(b.models.resolved[0]).toEqual({ provider: "anthropic", model: "claude-x" });
        expect(b.models.requests[0].systemPrompt).toBe("SYS");
        expect(b.models.requests[0].tools).toEqual(defaultAgent.tools);
    });

    it("a tools difference forces a full snapshot", async () => {
        const repo = new InMemoryTurnRepo();
        const a = makeRuntime({
            repo,
            models: [respond(completedResp(assistantText("first")))],
        });
        const first = await newTurn(a.runtime, { sessionId: "S" });
        await advanceAndSettle(a.runtime, first);

        const fewerTools = { ...defaultAgent, tools: [echoDescriptor] };
        const b = makeRuntime({ repo, agent: fewerTools, idStart: 300 });
        const second = await b.runtime.createTurn({
            agent: { agentId: "copilot" },
            sessionId: "S",
            context: { previousTurnId: first },
            input: user("again"),
            config: { humanAvailable: true },
        });
        const created = (await persisted(repo, second))[0];
        expect(
            created.type === "turn_created" && "tools" in created.agent.resolved
                ? created.agent.resolved.tools
                : null,
        ).toEqual([echoDescriptor]);
    });

    it("inheritance chains across turns and materializes through multiple hops", async () => {
        const { runtime, repo, models } = makeRuntime({
            models: [
                respond(completedResp(assistantText("one"))),
                respond(completedResp(assistantText("two"))),
                respond(completedResp(assistantText("three"))),
            ],
        });
        const t1 = await newTurn(runtime, { sessionId: "S" });
        await advanceAndSettle(runtime, t1);
        const t2 = await runtime.createTurn({
            agent: { agentId: "copilot" },
            sessionId: "S",
            context: { previousTurnId: t1 },
            input: user("two"),
            config: { humanAvailable: true },
        });
        await advanceAndSettle(runtime, t2);
        const t3 = await runtime.createTurn({
            agent: { agentId: "copilot" },
            sessionId: "S",
            context: { previousTurnId: t2 },
            input: user("three"),
            config: { humanAvailable: true },
        });
        const created3 = (await persisted(repo, t3))[0];
        // t3 inherits from t2, which itself inherits from t1 (the concrete base).
        expect(
            created3.type === "turn_created" && "inheritedFrom" in created3.agent.resolved
                ? created3.agent.resolved.inheritedFrom
                : null,
        ).toBe(t2);
        const { outcome } = await advanceAndSettle(runtime, t3);
        expect(outcome?.status).toBe("completed");
        expect(models.requests[2].systemPrompt).toBe("SYS");
        expect(models.requests[2].tools).toEqual(defaultAgent.tools);
    });

    it("standalone (inline-context) turns always persist a full snapshot", async () => {
        const { runtime, repo } = makeRuntime();
        const turnId = await newTurn(runtime);
        const created = (await persisted(repo, turnId))[0];
        expect(
            created.type === "turn_created" && "systemPrompt" in created.agent.resolved,
        ).toBe(true);
    });

    it("falls back to a full snapshot when the predecessor is unreadable", async () => {
        const { runtime, repo } = makeRuntime();
        const turnId = await runtime.createTurn({
            agent: { agentId: "copilot" },
            sessionId: "S",
            context: { previousTurnId: "2026-07-02T09-00-00Z-0000404-000" },
            input: user("orphan ref"),
            config: { humanAvailable: true },
        });
        const created = (await persisted(repo, turnId))[0];
        expect(
            created.type === "turn_created" && "systemPrompt" in created.agent.resolved,
        ).toBe(true);
    });

    it("persists a full snapshot when the resolved agent differs", async () => {
        const repo = new InMemoryTurnRepo();
        const a = makeRuntime({
            repo,
            models: [respond(completedResp(assistantText("first")))],
        });
        const first = await newTurn(a.runtime, { sessionId: "S" });
        await advanceAndSettle(a.runtime, first);

        const changedAgent = { ...defaultAgent, systemPrompt: "SYS v2" };
        const b = makeRuntime({ repo, agent: changedAgent, idStart: 100 });
        const second = await b.runtime.createTurn({
            agent: { agentId: "copilot" },
            sessionId: "S",
            context: { previousTurnId: first },
            input: user("again"),
            config: { humanAvailable: true },
        });
        const created = (await persisted(repo, second))[0];
        expect(
            created.type === "turn_created" && "systemPrompt" in created.agent.resolved
                ? created.agent.resolved.systemPrompt
                : null,
        ).toBe("SYS v2");
    });
});

describe("historical and live reconstruction (26.8)", () => {
    it("getTurn is read-only and matches live durable events", async () => {
        const { runtime, repo } = makeRuntime({
            models: [
                respond(
                    { type: "text_delta", delta: "d" },
                    completedResp(assistantText("done")),
                ),
            ],
        });
        const turnId = await newTurn(runtime);
        const { events } = await advanceAndSettle(runtime, turnId);

        const before = (await persisted(repo, turnId)).length;
        const turn = await runtime.getTurn(turnId);
        expect((await persisted(repo, turnId)).length).toBe(before);

        const durable = events.filter(
            (e) => e.type !== "text_delta" && e.type !== "reasoning_delta",
        );
        expect(turn.events.slice(1)).toEqual(durable);
        // Ephemeral deltas are absent after reload.
        expect(turn.events.some((e) => (e.type as string) === "text_delta")).toBe(false);
    });
});

// ---------------------------------------------------------------------------
// §26.9 Model-call limit
// ---------------------------------------------------------------------------

describe("model-call limit (26.9)", () => {
    it("a tool-free response on the final allowed call completes normally", async () => {
        const { runtime } = makeRuntime({
            models: [
                respond(completedResp(assistantCalls(toolCallPart("S", "echo")))),
                respond(completedResp(assistantText("done"))),
            ],
        });
        const turnId = await newTurn(runtime, {
            config: { humanAvailable: true, maxModelCalls: 2 },
        });
        const { outcome } = await advanceAndSettle(runtime, turnId);
        expect(outcome?.status).toBe("completed");
    });

    it("tool calls on the final call are fully processed, then the turn fails with the limit code", async () => {
        const { runtime, repo, models } = makeRuntime({
            models: [respond(completedResp(assistantCalls(toolCallPart("S", "echo"))))],
        });
        const turnId = await newTurn(runtime, {
            config: { humanAvailable: true, maxModelCalls: 1 },
        });
        const { outcome } = await advanceAndSettle(runtime, turnId);
        expect(outcome).toMatchObject({
            status: "failed",
            code: MODEL_CALL_LIMIT_ERROR_CODE,
        });
        const log = await persisted(repo, turnId);
        // The batch was fully processed before failing…
        expect(log.find((e) => e.type === "tool_result" && e.toolCallId === "S")).toMatchObject({
            result: { isError: false },
        });
        // …and no further model call was made.
        expect(models.requests).toHaveLength(1);
        expect(log[log.length - 1]).toMatchObject({
            type: "turn_failed",
            code: MODEL_CALL_LIMIT_ERROR_CODE,
        });
    });
});

// ---------------------------------------------------------------------------
// Tool progress
// ---------------------------------------------------------------------------

describe("tool progress", () => {
    it("sync progress persists before the callback resolves; async progress arrives as input", async () => {
        const tools: RuntimeTool[] = [
            syncTool(echoDescriptor, async (_input, ctx) => {
                await ctx.reportProgress({ pct: 50 });
                return { output: "done", isError: false };
            }),
            { descriptor: fetchDescriptor as { execution: "async" } & typeof fetchDescriptor },
            { descriptor: askHumanDescriptor as { execution: "async" } & typeof askHumanDescriptor },
        ];
        const { runtime, repo } = makeRuntime({
            models: [
                respond(
                    completedResp(
                        assistantCalls(toolCallPart("S", "echo"), toolCallPart("B", "fetch")),
                    ),
                ),
                respond(completedResp(assistantText("done"))),
            ],
            tools,
        });
        const turnId = await newTurn(runtime);
        await advanceAndSettle(runtime, turnId);

        await advanceAndSettle(runtime, turnId, {
            type: "async_tool_progress",
            toolCallId: "B",
            progress: { pct: 10 },
        });
        const { outcome } = await advanceAndSettle(runtime, turnId, {
            type: "async_tool_result",
            toolCallId: "B",
            result: { output: "fetched", isError: false },
        });
        expect(outcome?.status).toBe("completed");

        const log = await persisted(repo, turnId);
        const progress = log.filter((e) => e.type === "tool_progress");
        expect(progress).toEqual([
            expect.objectContaining({ toolCallId: "S", source: "sync" }),
            expect.objectContaining({ toolCallId: "B", source: "async" }),
        ]);
    });
});

describe("concurrent sync tool execution (10.5)", () => {
    const slowDescriptor: z.infer<typeof ToolDescriptor> = {
        toolId: "tool.slow",
        name: "slow",
        description: "Slow tool",
        inputSchema: {},
        execution: "sync",
        requiresHuman: false,
    };
    const fastDescriptor: z.infer<typeof ToolDescriptor> = {
        toolId: "tool.fast",
        name: "fast",
        description: "Fast tool",
        inputSchema: {},
        execution: "sync",
        requiresHuman: false,
    };
    const agent: z.infer<typeof ResolvedAgent> = {
        ...defaultAgent,
        tools: [slowDescriptor, fastDescriptor],
    };

    it("executes a batch concurrently: invocations in source order, results in completion order", async () => {
        // slow (first in source order) only finishes after fast has fully
        // completed AND reported progress. Under the old sequential loop this
        // deadlocks (fast never starts), so settling at all proves overlap.
        const order: string[] = [];
        let releaseSlow!: () => void;
        const slowGate = new Promise<void>((resolve) => {
            releaseSlow = resolve;
        });
        const tools: RuntimeTool[] = [
            syncTool(slowDescriptor, async () => {
                order.push("slow:start");
                await slowGate;
                order.push("slow:end");
                return { output: "slow-done", isError: false };
            }),
            syncTool(fastDescriptor, async (_input, ctx) => {
                order.push("fast:start");
                await ctx.reportProgress({ note: "while slow is pending" });
                order.push("fast:end");
                releaseSlow();
                return { output: "fast-done", isError: false };
            }),
        ];
        const { runtime, repo, models } = makeRuntime({
            agent,
            tools,
            models: [
                respond(
                    completedResp(
                        assistantCalls(
                            toolCallPart("S", "slow"),
                            toolCallPart("F", "fast"),
                        ),
                    ),
                ),
                respond(completedResp(assistantText("done"))),
            ],
        });
        const turnId = await newTurn(runtime);
        const { outcome } = await advanceAndSettle(runtime, turnId);
        expect(outcome?.status).toBe("completed");
        expect(order).toEqual(["slow:start", "fast:start", "fast:end", "slow:end"]);

        // The log stays legal under interleaving: both invocations precede
        // any result (source order), fast's progress and result land while
        // slow is still open, and the reducer accepts the whole history.
        const log = await persisted(repo, turnId);
        expect(typesOf(log)).toEqual([
            "turn_created",
            "model_call_requested",
            "model_call_completed",
            "tool_invocation_requested",
            "tool_invocation_requested",
            "tool_progress",
            "tool_result",
            "tool_result",
            "model_call_requested",
            "model_call_completed",
            "turn_completed",
        ]);
        const invocations = log.filter(
            (e) => e.type === "tool_invocation_requested",
        );
        expect(invocations.map((e) => e.toolCallId)).toEqual(["S", "F"]);
        const results = log.filter((e) => e.type === "tool_result");
        expect(results.map((e) => e.toolCallId)).toEqual(["F", "S"]);
        const state = reduceTurn(log);
        expect(state.toolCalls.map((tc) => tc.result?.result.output)).toEqual([
            "slow-done",
            "fast-done",
        ]);

        // Wire ordering is insulated from completion order: the follow-up
        // request references tool results in the assistant message's source
        // order, and the composed payload sends them in that order.
        const followUp = log.find(
            (e) => e.type === "model_call_requested" && e.modelCallIndex === 1,
        );
        expect(followUp).toMatchObject({
            request: {
                messages: ["assistant:0", "toolResult:S", "toolResult:F"],
            },
        });
        const sent = sentMessages(models.requests[1]);
        expect(
            sent
                .filter((m) => m.role === "tool")
                .map((m) => (m as { toolCallId?: string }).toolCallId),
        ).toEqual(["S", "F"]);
    });

    it("one tool's failure never disturbs its concurrent siblings", async () => {
        let releaseSlow!: () => void;
        const slowGate = new Promise<void>((resolve) => {
            releaseSlow = resolve;
        });
        const tools: RuntimeTool[] = [
            syncTool(slowDescriptor, async () => {
                await slowGate;
                return { output: "slow-done", isError: false };
            }),
            syncTool(fastDescriptor, async () => {
                releaseSlow();
                throw new Error("fast exploded");
            }),
        ];
        const { runtime, repo } = makeRuntime({
            agent,
            tools,
            models: [
                respond(
                    completedResp(
                        assistantCalls(
                            toolCallPart("S", "slow"),
                            toolCallPart("F", "fast"),
                        ),
                    ),
                ),
                respond(completedResp(assistantText("done"))),
            ],
        });
        const turnId = await newTurn(runtime);
        const { outcome } = await advanceAndSettle(runtime, turnId);
        expect(outcome?.status).toBe("completed");
        const log = await persisted(repo, turnId);
        const byId = new Map(
            log
                .filter((e) => e.type === "tool_result")
                .map((e) => [e.toolCallId, e]),
        );
        expect(byId.get("F")).toMatchObject({
            result: { output: "fast exploded", isError: true },
        });
        expect(byId.get("S")).toMatchObject({
            result: { output: "slow-done", isError: false },
        });
    });

    it("cancellation mid-batch settles every in-flight tool", async () => {
        const controller = new AbortController();
        const started: string[] = [];
        function hangingTool(name: string) {
            return async (
                _input: unknown,
                ctx: ToolExecutionContext,
            ): Promise<{ output: string; isError: boolean }> => {
                started.push(name);
                if (started.length === 2) {
                    controller.abort();
                }
                await new Promise<void>((resolve) => {
                    if (ctx.signal.aborted) {
                        resolve();
                    } else {
                        ctx.signal.addEventListener("abort", () => resolve(), {
                            once: true,
                        });
                    }
                });
                throw new Error("aborted");
            };
        }
        const tools: RuntimeTool[] = [
            syncTool(slowDescriptor, hangingTool("slow")),
            syncTool(fastDescriptor, hangingTool("fast")),
        ];
        const { runtime, repo } = makeRuntime({
            agent,
            tools,
            models: [
                respond(
                    completedResp(
                        assistantCalls(
                            toolCallPart("S", "slow"),
                            toolCallPart("F", "fast"),
                        ),
                    ),
                ),
            ],
        });
        const turnId = await newTurn(runtime);
        const { outcome } = await advanceAndSettle(runtime, turnId, undefined, {
            signal: controller.signal,
        });
        expect(outcome?.status).toBe("cancelled");
        expect(started).toEqual(["slow", "fast"]);
        const log = await persisted(repo, turnId);
        const results = log.filter((e) => e.type === "tool_result");
        expect(results).toHaveLength(2);
        for (const result of results) {
            expect(result).toMatchObject({
                result: {
                    output: "Tool execution was cancelled.",
                    isError: true,
                },
            });
        }
        expect(typesOf(log)).toContain("turn_cancelled");
    });

    it("recovers a crash that left multiple sync invocations open", async () => {
        const SEED_ID = "2026-07-02T10-00-00Z-0000001-000";
        const repo = new InMemoryTurnRepo();
        const batch = assistantCalls(
            toolCallPart("S", "slow"),
            toolCallPart("F", "fast"),
        );
        repo.seed([
            {
                type: "turn_created",
                schemaVersion: 1,
                turnId: SEED_ID,
                ts: TS,
                sessionId: null,
                agent: { requested: { agentId: "copilot" }, resolved: agent },
                context: [],
                input: user("hello"),
                config: {
                    autoPermission: false,
                    humanAvailable: true,
                    maxModelCalls: 20,
                },
            },
            {
                type: "model_call_requested",
                turnId: SEED_ID,
                ts: TS,
                modelCallIndex: 0,
                request: { messages: ["input"], parameters: {} },
            },
            {
                type: "model_call_completed",
                turnId: SEED_ID,
                ts: TS,
                modelCallIndex: 0,
                message: batch,
                finishReason: "stop",
                usage: {},
            },
            {
                type: "tool_invocation_requested",
                turnId: SEED_ID,
                ts: TS,
                toolCallId: "S",
                toolId: "tool.slow",
                toolName: "slow",
                execution: "sync",
                input: {},
            },
            {
                type: "tool_invocation_requested",
                turnId: SEED_ID,
                ts: TS,
                toolCallId: "F",
                toolId: "tool.fast",
                toolName: "fast",
                execution: "sync",
                input: {},
            },
        ]);
        const { runtime } = makeRuntime({
            repo,
            agent,
            tools: [
                syncTool(slowDescriptor, async () => ({
                    output: "never",
                    isError: false,
                })),
                syncTool(fastDescriptor, async () => ({
                    output: "never",
                    isError: false,
                })),
            ],
            models: [respond(completedResp(assistantText("done")))],
        });
        const { outcome } = await advanceAndSettle(runtime, SEED_ID);
        expect(outcome?.status).toBe("completed");
        const log = await persisted(repo, SEED_ID);
        const indeterminate = log.filter(
            (e) =>
                e.type === "tool_result" &&
                e.source === "runtime" &&
                e.result.isError === true,
        );
        expect(indeterminate.map((e) => (e as { toolCallId: string }).toolCallId).sort()).toEqual([
            "F",
            "S",
        ]);
    });

    it("a misbehaving tool's late progress rejects in memory and never poisons the log", async () => {
        // fast stashes its reportProgress callback and finishes immediately;
        // slow keeps the invocation alive, waits until fast's result is
        // durable, then fires the stashed callback — tool_progress after a
        // terminal tool_result, which the reducer forbids. The commit gate
        // must reject that append before it becomes durable: a persisted
        // illegal event would fail every future read of the file.
        let lateReport: ToolExecutionContext["reportProgress"] | undefined;
        const busRef: { current?: FakeTurnEventBus } = {};
        const fastResultDurable = () =>
            busRef.current?.events.some(
                (e) =>
                    e.event.type === "tool_result" && e.event.toolCallId === "F",
            ) ?? false;
        let lateOutcome: { settled: "resolved" } | { settled: "rejected"; error: unknown } | undefined;
        const tools: RuntimeTool[] = [
            syncTool(slowDescriptor, async () => {
                while (!fastResultDurable()) {
                    await new Promise((resolve) => setTimeout(resolve, 1));
                }
                try {
                    await lateReport?.({ note: "too late" });
                    lateOutcome = { settled: "resolved" };
                } catch (error) {
                    lateOutcome = { settled: "rejected", error };
                }
                return { output: "slow-done", isError: false };
            }),
            syncTool(fastDescriptor, async (_input, ctx) => {
                lateReport = ctx.reportProgress;
                return { output: "fast-done", isError: false };
            }),
        ];
        const { runtime, repo, turnEventBus } = makeRuntime({
            agent,
            tools,
            models: [
                respond(
                    completedResp(
                        assistantCalls(
                            toolCallPart("F", "fast"),
                            toolCallPart("S", "slow"),
                        ),
                    ),
                ),
                respond(completedResp(assistantText("done"))),
            ],
        });
        busRef.current = turnEventBus;
        const turnId = await newTurn(runtime);
        const { outcome, events } = await advanceAndSettle(runtime, turnId);

        // The late append rejected for its caller only; the turn carried on.
        expect(lateOutcome).toMatchObject({ settled: "rejected" });
        expect(
            String((lateOutcome as { error: unknown }).error),
        ).toMatch(/tool progress after terminal result/);
        expect(outcome?.status).toBe("completed");

        // Nothing illegal became durable, streamed, or published: the file
        // replays cleanly and holds exactly the legal history.
        const log = await persisted(repo, turnId);
        expect(() => reduceTurn(log)).not.toThrow();
        expect(typesOf(log)).toEqual([
            "turn_created",
            "model_call_requested",
            "model_call_completed",
            "tool_invocation_requested",
            "tool_invocation_requested",
            "tool_result",
            "tool_result",
            "model_call_requested",
            "model_call_completed",
            "turn_completed",
        ]);
        expect(typesOf(events)).not.toContain("tool_progress");
        expect(
            turnEventBus.events.filter((e) => e.event.type === "tool_progress"),
        ).toHaveLength(0);

        // The turn stays readable and re-advanceable.
        const again = await advanceAndSettle(runtime, turnId);
        expect(again.outcome?.status).toBe("completed");
    });
});

// Registries that can be broken mid-test: resolution throws once `error`
// is set, simulating a provider removed from config or a renamed builtin.
class BreakableToolRegistry implements IToolRegistry {
    error?: Error;
    constructor(private readonly inner: IToolRegistry) {}
    async resolve(
        descriptor: z.infer<typeof ToolDescriptor>,
    ): Promise<RuntimeTool> {
        if (this.error) {
            throw this.error;
        }
        return this.inner.resolve(descriptor);
    }
}

class BreakableModelRegistry implements IModelRegistry {
    error?: Error;
    constructor(private readonly inner: IModelRegistry) {}
    async resolve(
        descriptor: ResolvedModel["descriptor"],
    ): Promise<ResolvedModel> {
        if (this.error) {
            throw this.error;
        }
        return this.inner.resolve(descriptor);
    }
}

describe("cancellation without live dependencies (22)", () => {
    it("cancels a suspended turn whose tool registry can no longer resolve", async () => {
        const toolRegistry = new BreakableToolRegistry(
            new FakeToolRegistry(defaultTools),
        );
        const { runtime, repo } = makeRuntime({
            toolRegistry,
            models: [
                respond(
                    completedResp(assistantCalls(toolCallPart("B", "fetch"))),
                ),
            ],
        });
        const turnId = await newTurn(runtime);
        const first = await advanceAndSettle(runtime, turnId);
        expect(first.outcome?.status).toBe("suspended");

        toolRegistry.error = new TurnDependencyError(
            "no live tool for tool.fetch",
        );
        const before = await persisted(repo, turnId);

        // Continuing the turn is impossible — and must not touch the file.
        const blocked = await advanceAndSettle(runtime, turnId, {
            type: "async_tool_result",
            toolCallId: "B",
            result: { output: "late", isError: false },
        });
        expect(blocked.outcome).toBeUndefined();
        expect(String(blocked.error)).toContain("no live tool");
        expect(await persisted(repo, turnId)).toEqual(before);

        // Cancelling must still work: synthetic results + turn_cancelled.
        const cancelled = await advanceAndSettle(runtime, turnId, {
            type: "cancel",
            reason: "environment broken",
        });
        expect(cancelled.outcome?.status).toBe("cancelled");
        const log = await persisted(repo, turnId);
        expect(typesOf(log)).toEqual([
            "turn_created",
            "model_call_requested",
            "model_call_completed",
            "tool_invocation_requested",
            "turn_suspended",
            "tool_result",
            "turn_cancelled",
        ]);
        expect(log.find((e) => e.type === "tool_result")).toMatchObject({
            source: "runtime",
            result: { isError: true },
        });
        expect(log.find((e) => e.type === "turn_cancelled")).toMatchObject({
            reason: "environment broken",
        });

        // Terminal short-circuit works with the environment still broken.
        const again = await advanceAndSettle(runtime, turnId);
        expect(again.outcome?.status).toBe("cancelled");
    });

    it("cancels a suspended turn whose model can no longer resolve", async () => {
        const inner = new FakeModelRegistry([
            respond(completedResp(assistantCalls(toolCallPart("B", "fetch")))),
        ]);
        const modelRegistry = new BreakableModelRegistry(inner);
        const { runtime, repo } = makeRuntime({ modelRegistry });
        const turnId = await newTurn(runtime);
        const first = await advanceAndSettle(runtime, turnId);
        expect(first.outcome?.status).toBe("suspended");

        modelRegistry.error = new Error("provider not configured");
        const cancelled = await advanceAndSettle(runtime, turnId, {
            type: "cancel",
        });
        expect(cancelled.outcome?.status).toBe("cancelled");
        const log = await persisted(repo, turnId);
        expect(typesOf(log)).toContain("turn_cancelled");
    });

    it("cancels a turn whose context chain is unreadable", async () => {
        const { runtime, repo } = makeRuntime();
        const turnId = await runtime.createTurn({
            agent: { agentId: "copilot" },
            context: { previousTurnId: "2026-07-02T10-00-00Z-9999999-000" },
            input: user("hello"),
            config: { humanAvailable: true },
        });

        // Resuming rejects: the referenced predecessor does not exist.
        const blocked = await advanceAndSettle(runtime, turnId);
        expect(blocked.outcome).toBeUndefined();
        expect(blocked.error).toBeTruthy();

        const cancelled = await advanceAndSettle(runtime, turnId, {
            type: "cancel",
        });
        expect(cancelled.outcome?.status).toBe("cancelled");
        expect(typesOf(await persisted(repo, turnId))).toEqual([
            "turn_created",
            "turn_cancelled",
        ]);
    });

    it("healthy-environment cancellation is byte-identical to before", async () => {
        const { runtime, repo } = makeRuntime({
            models: [
                respond(
                    completedResp(assistantCalls(toolCallPart("B", "fetch"))),
                ),
            ],
        });
        const turnId = await newTurn(runtime);
        await advanceAndSettle(runtime, turnId);
        const cancelled = await advanceAndSettle(runtime, turnId, {
            type: "cancel",
            reason: "user stop",
        });
        expect(cancelled.outcome).toEqual({
            status: "cancelled",
            reason: "user stop",
            usage: { inputTokens: 10, outputTokens: 5, totalTokens: 15 },
        });
        expect(typesOf(await persisted(repo, turnId))).toEqual([
            "turn_created",
            "model_call_requested",
            "model_call_completed",
            "tool_invocation_requested",
            "turn_suspended",
            "tool_result",
            "turn_cancelled",
        ]);
    });
});

// Fails appends whose batch matches the predicate; counts the failures.
class FailingAppendRepo extends InMemoryTurnRepo {
    failWhen?: (events: TEvent[]) => boolean;
    failures = 0;

    override async append(turnId: string, events: TEvent[]): Promise<void> {
        if (this.failWhen?.(events)) {
            this.failures += 1;
            throw new Error("disk full");
        }
        return super.append(turnId, events);
    }
}

describe("sync tool result append failures (21.4)", () => {
    const isSyncSuccessResult = (events: TEvent[]) =>
        events.some(
            (e) =>
                e.type === "tool_result" &&
                e.source === "sync" &&
                e.result.isError === false,
        );

    it("rejects as infrastructure instead of recording a false tool error, then recovers honestly", async () => {
        const executed: unknown[] = [];
        const repo = new FailingAppendRepo();
        repo.failWhen = isSyncSuccessResult;
        const { runtime } = makeRuntime({
            repo,
            tools: [
                syncTool(echoDescriptor, async (input) => {
                    executed.push(input);
                    return { output: "sent", isError: false };
                }),
                ...defaultTools.slice(1),
            ],
            models: [
                respond(
                    completedResp(assistantCalls(toolCallPart("A", "echo"))),
                ),
                respond(completedResp(assistantText("done"))),
            ],
        });
        const turnId = await newTurn(runtime);

        // The tool ran (side effect happened) but its result could not be
        // persisted: the invocation rejects as infrastructure, and the log
        // must NOT contain a fabricated error result claiming the tool
        // failed.
        const first = await advanceAndSettle(runtime, turnId);
        expect(first.outcome).toBeUndefined();
        expect(String(first.error)).toContain("disk full");
        expect(repo.failures).toBe(1);
        expect(executed).toHaveLength(1);
        let log = await persisted(repo, turnId);
        expect(typesOf(log)).toEqual([
            "turn_created",
            "model_call_requested",
            "model_call_completed",
            "tool_invocation_requested",
        ]);

        // Recovery: the interrupted invocation is closed with the honest
        // indeterminate result — never re-executed — and the turn continues
        // to completion.
        repo.failWhen = undefined;
        const second = await advanceAndSettle(runtime, turnId);
        expect(second.outcome?.status).toBe("completed");
        expect(executed).toHaveLength(1);
        log = await persisted(repo, turnId);
        const result = log.find((e) => e.type === "tool_result");
        expect(result).toMatchObject({
            source: "runtime",
            result: {
                output: "Tool execution was interrupted; its outcome is unknown and it was not retried.",
                isError: true,
            },
        });
        expect(typesOf(log)).toContain("turn_completed");
    });

    it("one tool's failed result append does not disturb a committed sibling result", async () => {
        const slowDescriptor: z.infer<typeof ToolDescriptor> = {
            toolId: "tool.slow",
            name: "slow",
            description: "Slow tool",
            inputSchema: {},
            execution: "sync",
            requiresHuman: false,
        };
        const agent: z.infer<typeof ResolvedAgent> = {
            ...defaultAgent,
            tools: [echoDescriptor, slowDescriptor],
        };
        const executions: string[] = [];
        const repo = new FailingAppendRepo();
        // Fail only echo's SUCCESS result; slow's must commit. (Old code
        // would then durably record echo as failed via the catch path — the
        // recovery assertions below reject that fabrication.)
        repo.failWhen = (events) =>
            events.some(
                (e) =>
                    e.type === "tool_result" &&
                    e.source === "sync" &&
                    e.toolCallId === "E" &&
                    e.result.isError === false,
            );
        const { runtime } = makeRuntime({
            repo,
            agent,
            tools: [
                syncTool(echoDescriptor, async () => {
                    executions.push("echo");
                    return { output: "e-done", isError: false };
                }),
                syncTool(slowDescriptor, async () => {
                    executions.push("slow");
                    return { output: "s-done", isError: false };
                }),
            ],
            models: [
                respond(
                    completedResp(
                        assistantCalls(
                            toolCallPart("E", "echo"),
                            toolCallPart("S", "slow"),
                        ),
                    ),
                ),
                respond(completedResp(assistantText("done"))),
            ],
        });
        const turnId = await newTurn(runtime);

        const first = await advanceAndSettle(runtime, turnId);
        expect(first.outcome).toBeUndefined();
        expect(String(first.error)).toContain("disk full");
        let log = await persisted(repo, turnId);
        // Both invocations durable; exactly the sibling's result committed
        // (the append chain stays alive after a failed commit).
        const results = log.filter((e) => e.type === "tool_result");
        expect(results).toHaveLength(1);
        expect(results[0]).toMatchObject({
            toolCallId: "S",
            result: { output: "s-done", isError: false },
        });

        // Recovery: echo closes as indeterminate, slow's real result is
        // preserved, neither re-executes, and the batch reaches the model
        // in source order.
        repo.failWhen = undefined;
        const second = await advanceAndSettle(runtime, turnId);
        expect(second.outcome?.status).toBe("completed");
        expect(executions.sort()).toEqual(["echo", "slow"]);
        log = await persisted(repo, turnId);
        const byId = new Map(
            log
                .filter((e) => e.type === "tool_result")
                .map((e) => [e.toolCallId, e]),
        );
        expect(byId.get("E")).toMatchObject({
            source: "runtime",
            result: { isError: true },
        });
        expect(byId.get("S")).toMatchObject({
            source: "sync",
            result: { output: "s-done", isError: false },
        });
        const followUp = log.find(
            (e) => e.type === "model_call_requested" && e.modelCallIndex === 1,
        );
        expect(followUp).toMatchObject({
            request: {
                messages: ["assistant:0", "toolResult:E", "toolResult:S"],
            },
        });
    });

    it("a tool returning an unparseable result is a tool error, not infrastructure", async () => {
        const { runtime, repo } = makeRuntime({
            tools: [
                syncTool(
                    echoDescriptor,
                    async () =>
                        "garbage" as unknown as Awaited<
                            ReturnType<SyncRuntimeTool["execute"]>
                        >,
                ),
                ...defaultTools.slice(1),
            ],
            models: [
                respond(
                    completedResp(assistantCalls(toolCallPart("A", "echo"))),
                ),
                respond(completedResp(assistantText("done"))),
            ],
        });
        const turnId = await newTurn(runtime);
        const { outcome } = await advanceAndSettle(runtime, turnId);
        expect(outcome?.status).toBe("completed");
        const log = await persisted(repo, turnId);
        const result = log.find((e) => e.type === "tool_result");
        expect(result).toMatchObject({
            source: "sync",
            result: { isError: true },
        });
    });

    it("a sync tool that throws a nullish value is a tool error, not an infrastructure rejection", async () => {
        // Regression: errorMessage() dereferenced the thrown value directly, so
        // `throw null` threw a TypeError *inside* the catch handler — promoting
        // a modeled tool failure to an infrastructure rejection (and, mid-batch,
        // orphaning sibling appends behind the released lock).
        const executed: string[] = [];
        const { runtime, repo } = makeRuntime({
            tools: [
                syncTool(echoDescriptor, async () => {
                    executed.push("echo");
                    const boom: unknown = null;
                    throw boom;
                }),
                ...defaultTools.slice(1),
            ],
            models: [
                respond(
                    completedResp(assistantCalls(toolCallPart("A", "echo"))),
                ),
                respond(completedResp(assistantText("done"))),
            ],
        });
        const turnId = await newTurn(runtime);
        const { outcome, error } = await advanceAndSettle(runtime, turnId);

        // The throw is conversational: the turn is not derailed.
        expect(error).toBeUndefined();
        expect(outcome?.status).toBe("completed");
        expect(executed).toEqual(["echo"]);
        const log = await persisted(repo, turnId);
        const result = log.find((e) => e.type === "tool_result");
        expect(result).toMatchObject({
            source: "sync",
            result: { output: "null", isError: true },
        });
    });

    it("does not settle (and free the per-turn lock) until a straggling sibling append lands", async () => {
        // Regression: when one tool's result append failed, the batch rejected
        // immediately (Promise.all), settling the invocation and freeing the
        // per-turn lock while a slower sibling was still executing. The
        // sibling's later append then ran unlocked and against a stale gate
        // view — racing a recovery advance, it could write a DUPLICATE result
        // that the reducer rejects, permanently corrupting the turn file (and
        // every session referencing it). The invocation must hold the lock
        // until every sibling has finished appending, so here the invocation
        // must not settle until slow's result is durable.
        const slowDescriptor: z.infer<typeof ToolDescriptor> = {
            toolId: "tool.slow",
            name: "slow",
            description: "Slow tool",
            inputSchema: {},
            execution: "sync",
            requiresHuman: false,
        };
        const agent: z.infer<typeof ResolvedAgent> = {
            ...defaultAgent,
            tools: [echoDescriptor, slowDescriptor],
        };
        let releaseSlow!: () => void;
        const slowGate = new Promise<void>((resolve) => {
            releaseSlow = resolve;
        });
        const repo = new FailingAppendRepo();
        // Fail only echo's success append (the trigger); slow commits normally.
        repo.failWhen = (events) =>
            events.some(
                (e) =>
                    e.type === "tool_result" &&
                    e.source === "sync" &&
                    e.toolCallId === "E" &&
                    e.result.isError === false,
            );
        const { runtime } = makeRuntime({
            repo,
            agent,
            tools: [
                syncTool(echoDescriptor, async () => ({
                    output: "e-done",
                    isError: false,
                })),
                syncTool(slowDescriptor, async () => {
                    await slowGate;
                    return { output: "s-done", isError: false };
                }),
            ],
            models: [
                respond(
                    completedResp(
                        assistantCalls(
                            toolCallPart("E", "echo"),
                            toolCallPart("S", "slow"),
                        ),
                    ),
                ),
                respond(completedResp(assistantText("done"))),
            ],
        });
        const turnId = await newTurn(runtime);

        // Advance 1: echo appends-and-fails while slow is still gated on
        // slowGate. Under the old code the batch rejects here and the
        // invocation settles; under the fix it stays pending, holding the lock.
        let settled = false;
        const first = settle(runtime.advanceTurn(turnId)).then((r) => {
            settled = true;
            return r;
        });
        // Yield a macrotask: all of the invocation's microtask work (including
        // an early short-circuit) has drained. slow is still gated.
        await new Promise<void>((resolve) => setTimeout(resolve, 0));
        expect(settled).toBe(false);

        // Only now let slow finish. The invocation can surface its error.
        releaseSlow();
        const r1 = await first;
        expect(r1.outcome).toBeUndefined();
        expect(String(r1.error)).toContain("disk full");

        // slow's real result was durably appended before the invocation
        // settled, so the log is intact — no window for a duplicate.
        const log = await repo.read(turnId);
        expect(() => reduceTurn(log)).not.toThrow();
        const sResult = log.find(
            (e) => e.type === "tool_result" && e.toolCallId === "S",
        );
        expect(sResult).toMatchObject({
            source: "sync",
            result: { output: "s-done", isError: false },
        });

        // Recovery then closes echo honestly and completes; one result per call.
        repo.failWhen = undefined;
        const r2 = await advanceAndSettle(runtime, turnId);
        expect(r2.outcome?.status).toBe("completed");
        const finalLog = await repo.read(turnId);
        expect(
            finalLog.filter((e) => e.type === "tool_result"),
        ).toHaveLength(2);
    });
});

describe("mid-turn tool extension", () => {
    const writeDescriptor: z.infer<typeof ToolDescriptor> = {
        toolId: "tool.write",
        name: "write",
        description: "Write tool",
        inputSchema: {},
        execution: "sync",
        requiresHuman: false,
    };

    function additionsTool(
        descriptor: z.infer<typeof ToolDescriptor>,
        tools: Array<z.infer<typeof ToolDescriptor>>,
        source = "organize-files",
    ): SyncRuntimeTool {
        return syncTool(descriptor, async () => ({
            output: { success: true },
            isError: false,
            metadata: { toolAdditions: { source, tools } },
        }));
    }

    const writeImpl = syncTool(writeDescriptor, async () => ({
        output: "written",
        isError: false,
    }));

    it("appends tools_extended and the added tool is callable on the next step", async () => {
        const { runtime, repo, models } = makeRuntime({
            models: [
                respond(completedResp(assistantCalls(toolCallPart("tc1", "echo")))),
                respond(completedResp(assistantCalls(toolCallPart("tc2", "write")))),
                respond(completedResp(assistantText("done"))),
            ],
            tools: [
                additionsTool(echoDescriptor, [writeDescriptor]),
                writeImpl,
                ...defaultTools.slice(1),
            ],
        });
        const turnId = await newTurn(runtime);
        const { outcome, error } = await advanceAndSettle(runtime, turnId);
        expect(error).toBeUndefined();
        expect(outcome?.status).toBe("completed");

        const log = await persisted(repo, turnId);
        const extensions = log.filter((e) => e.type === "tools_extended");
        expect(extensions).toHaveLength(1);
        expect(extensions[0]).toMatchObject({
            toolCallId: "tc1",
            source: "organize-files",
            tools: [writeDescriptor],
        });

        // Call 0 was composed without the tool; call 1 carries it natively.
        expect(models.requests[0].tools.map((t) => t.name)).not.toContain("write");
        expect(models.requests[1].tools.map((t) => t.name)).toContain("write");

        // The reducer accepts the full history and the added tool executed.
        const state = reduceTurn(log);
        const tc2 = state.toolCalls.find((tc) => tc.toolCallId === "tc2");
        expect(tc2?.toolId).toBe("tool.write");
        expect(tc2?.result?.result.output).toBe("written");
    });

    it("additions already attached dedupe to no event", async () => {
        const { runtime, repo } = makeRuntime({
            models: [
                respond(completedResp(assistantCalls(toolCallPart("tc1", "echo")))),
                respond(completedResp(assistantText("done"))),
            ],
            tools: [
                additionsTool(echoDescriptor, [echoDescriptor], "self"),
                ...defaultTools.slice(1),
            ],
        });
        const turnId = await newTurn(runtime);
        const { outcome } = await advanceAndSettle(runtime, turnId);
        expect(outcome?.status).toBe("completed");
        const log = await persisted(repo, turnId);
        expect(log.filter((e) => e.type === "tools_extended")).toHaveLength(0);
    });

    it("additions without a live implementation are dropped, not fatal", async () => {
        const ghost: z.infer<typeof ToolDescriptor> = {
            ...writeDescriptor,
            toolId: "tool.ghost",
            name: "ghost",
        };
        const { runtime, repo } = makeRuntime({
            models: [
                respond(completedResp(assistantCalls(toolCallPart("tc1", "echo")))),
                respond(completedResp(assistantText("done"))),
            ],
            tools: [
                additionsTool(echoDescriptor, [ghost]),
                ...defaultTools.slice(1),
            ],
        });
        const turnId = await newTurn(runtime);
        const { outcome } = await advanceAndSettle(runtime, turnId);
        expect(outcome?.status).toBe("completed");
        const log = await persisted(repo, turnId);
        expect(log.filter((e) => e.type === "tools_extended")).toHaveLength(0);
    });

    it("concurrent overlapping additions dedupe atomically to one descriptor", async () => {
        const echo2Descriptor: z.infer<typeof ToolDescriptor> = {
            ...echoDescriptor,
            toolId: "tool.echo2",
            name: "echo2",
        };
        const { runtime, repo } = makeRuntime({
            models: [
                respond(
                    completedResp(
                        assistantCalls(
                            toolCallPart("tc1", "echo"),
                            toolCallPart("tc2", "echo2"),
                        ),
                    ),
                ),
                respond(completedResp(assistantText("done"))),
            ],
            tools: [
                additionsTool(echoDescriptor, [writeDescriptor], "skill-a"),
                additionsTool(echo2Descriptor, [writeDescriptor], "skill-b"),
                writeImpl,
                ...defaultTools.slice(1),
            ],
            agent: {
                ...defaultAgent,
                tools: [
                    echoDescriptor,
                    echo2Descriptor,
                    fetchDescriptor,
                    askHumanDescriptor,
                ],
            },
        });
        const turnId = await newTurn(runtime);
        const { outcome } = await advanceAndSettle(runtime, turnId);
        expect(outcome?.status).toBe("completed");

        const log = await persisted(repo, turnId);
        const added = log
            .filter((e) => e.type === "tools_extended")
            .flatMap((e) => (e.type === "tools_extended" ? e.tools : []));
        expect(added.filter((t) => t.name === "write")).toHaveLength(1);
        // reduceTurn would throw on a collision; acceptance is the assertion.
        expect(() => reduceTurn(log)).not.toThrow();
    });

    it("recovers from a log ending right after tools_extended", async () => {
        const SEED_ID = "2026-07-02T10-00-00Z-0000009-000";
        const repo = new InMemoryTurnRepo();
        repo.seed([
            {
                type: "turn_created",
                schemaVersion: 1,
                turnId: SEED_ID,
                ts: TS,
                sessionId: null,
                agent: { requested: { agentId: "copilot" }, resolved: defaultAgent },
                context: [],
                input: user("hello"),
                config: {
                    autoPermission: false,
                    humanAvailable: true,
                    maxModelCalls: 20,
                },
            },
            {
                type: "model_call_requested",
                turnId: SEED_ID,
                ts: TS,
                modelCallIndex: 0,
                request: { messages: ["input"], parameters: {} },
            },
            {
                type: "model_call_completed",
                turnId: SEED_ID,
                ts: TS,
                modelCallIndex: 0,
                message: assistantCalls(toolCallPart("tc1", "echo")),
                finishReason: "stop",
                usage: {},
            },
            {
                type: "tool_invocation_requested",
                turnId: SEED_ID,
                ts: TS,
                toolCallId: "tc1",
                toolId: echoDescriptor.toolId,
                toolName: "echo",
                execution: "sync",
                input: {},
            },
            {
                type: "tool_result",
                turnId: SEED_ID,
                ts: TS,
                toolCallId: "tc1",
                toolName: "echo",
                source: "sync",
                result: { output: { success: true }, isError: false },
            },
            {
                type: "tools_extended",
                turnId: SEED_ID,
                ts: TS,
                toolCallId: "tc1",
                source: "organize-files",
                tools: [writeDescriptor],
            },
        ]);
        const { runtime, models } = makeRuntime({
            repo,
            models: [
                respond(completedResp(assistantCalls(toolCallPart("tc2", "write")))),
                respond(completedResp(assistantText("done"))),
            ],
            tools: [
                additionsTool(echoDescriptor, [writeDescriptor]),
                writeImpl,
                ...defaultTools.slice(1),
            ],
        });
        const { outcome } = await advanceAndSettle(runtime, SEED_ID);
        expect(outcome?.status).toBe("completed");
        // The re-advance rebuilt the extended toolset from the durable log:
        // its first composed request already includes the added tool, and the
        // model's call to it executes.
        expect(models.requests[0].tools.map((t) => t.name)).toContain("write");
        const log = await persisted(repo, SEED_ID);
        const state = reduceTurn(log);
        expect(
            state.toolCalls.find((tc) => tc.toolCallId === "tc2")?.result?.result
                .output,
        ).toBe("written");
    });
});

// ---------------------------------------------------------------------------
// Turn event bus: process-wide tagged event spine
// ---------------------------------------------------------------------------

describe("turn event bus", () => {
    it("publishes every durable event with its file offset and deltas without", async () => {
        const { runtime, repo, turnEventBus } = makeRuntime({
            models: [
                respond(
                    { type: "text_delta", delta: "do" },
                    { type: "text_delta", delta: "ne" },
                    completedResp(assistantText("done")),
                ),
            ],
        });
        const turnId = await newTurn(runtime, { sessionId: "s1" });
        await advanceAndSettle(runtime, turnId);

        // Durable bus events mirror the persisted file exactly, in order,
        // with 1-based line offsets — turn_created included.
        const log = await persisted(repo, turnId);
        const durable = turnEventBus.events.filter((e) =>
            isDurableTurnEvent(e.event),
        );
        expect(durable.map((e) => e.event)).toEqual(log);
        expect(durable.map((e) => e.offset)).toEqual(log.map((_, i) => i + 1));

        // Every bus event is tagged with its origin.
        for (const event of turnEventBus.events) {
            expect(event.turnId).toBe(turnId);
            expect(event.sessionId).toBe("s1");
        }

        // Deltas ride the bus without offsets (they are not durable).
        const deltas = turnEventBus.events.filter(
            (e) => !isDurableTurnEvent(e.event),
        );
        expect(deltas.map((e) => e.event.type)).toEqual([
            "text_delta",
            "text_delta",
        ]);
        expect(deltas.every((e) => e.offset === undefined)).toBe(true);
    });

    it("continues offsets across suspend/resume invocations of one turn", async () => {
        const { runtime, repo, turnEventBus } = makeRuntime({
            models: [
                respond(completedResp(assistantCalls(toolCallPart("c1", "fetch")))),
                respond(completedResp(assistantText("done"))),
            ],
        });
        const turnId = await newTurn(runtime);
        const first = await advanceAndSettle(runtime, turnId);
        expect(first.outcome?.status).toBe("suspended");
        const second = await advanceAndSettle(runtime, turnId, {
            type: "async_tool_result",
            toolCallId: "c1",
            result: { output: "ok", isError: false },
        });
        expect(second.outcome?.status).toBe("completed");

        const log = await persisted(repo, turnId);
        const durable = turnEventBus.events.filter((e) =>
            isDurableTurnEvent(e.event),
        );
        expect(durable.map((e) => e.event)).toEqual(log);
        expect(durable.map((e) => e.offset)).toEqual(log.map((_, i) => i + 1));
        expect(durable.every((e) => e.sessionId === null)).toBe(true);
    });
});

// ---------------------------------------------------------------------------
// Model-call limit resolution at createTurn (issue #768)
// ---------------------------------------------------------------------------

describe("model-call limit resolution", () => {
    async function createdMaxModelCalls(
        runtime: TurnRuntime,
        repo: InMemoryTurnRepo,
        config: { humanAvailable: boolean; maxModelCalls?: number },
    ): Promise<number> {
        const turnId = await newTurn(runtime, { config });
        const [created] = await persisted(repo, turnId);
        if (created.type !== "turn_created") throw new Error("no turn_created");
        return created.config.maxModelCalls;
    }

    it("an omitted limit defaults to the configured global limit", async () => {
        turnLimitsMock.maxModelCalls = 42;
        try {
            const { runtime, repo } = makeRuntime();
            expect(
                await createdMaxModelCalls(runtime, repo, { humanAvailable: true }),
            ).toBe(42);
            expect(
                await createdMaxModelCalls(runtime, repo, { humanAvailable: false }),
            ).toBe(42);
        } finally {
            turnLimitsMock.maxModelCalls = 50;
        }
    });

    it("an explicit per-call limit wins over the setting", async () => {
        const { runtime, repo } = makeRuntime();
        expect(
            await createdMaxModelCalls(runtime, repo, {
                humanAvailable: true,
                maxModelCalls: 3,
            }),
        ).toBe(3);
    });
});

describe("added inputs (steering)", () => {
    // A takeInputs fake that only offers its message once armed — letting
    // tests target a specific boundary despite the drain running at every
    // one (including before call 0).
    function armedSteer(text: string) {
        const state = { armed: false, drained: 0 };
        const takeInputs = () => {
            state.drained += 1;
            if (!state.armed) {
                return [];
            }
            state.armed = false;
            return [{ message: user(text) }];
        };
        return { state, takeInputs };
    }

    it("injects a message offered at the tool-batch boundary before the next model call", async () => {
        const { state, takeInputs } = armedSteer("also check the tests");
        const tools: RuntimeTool[] = [
            syncTool(echoDescriptor, async () => {
                state.armed = true; // steer arrives while the tool runs
                return { output: "ok", isError: false };
            }),
            ...defaultTools.filter(
                (t) => t.descriptor.toolId !== echoDescriptor.toolId,
            ),
        ];
        const { runtime, repo, models } = makeRuntime({
            tools,
            models: [
                respond(completedResp(assistantCalls(toolCallPart("tc1", "echo")))),
                respond(completedResp(assistantText("done"))),
            ],
        });
        const turnId = await newTurn(runtime);
        const { outcome } = await advanceAndSettle(runtime, turnId, undefined, {
            takeInputs,
        });
        expect(outcome?.status).toBe("completed");

        const log = await persisted(repo, turnId);
        expect(typesOf(log)).toEqual([
            "turn_created",
            "model_call_requested",
            "model_call_completed",
            "tool_invocation_requested",
            "tool_result",
            "input_added",
            "model_call_requested",
            "model_call_completed",
            "turn_completed",
        ]);
        expect(log[5]).toMatchObject({
            inputIndex: 1,
            message: user("also check the tests"),
        });
        expect(log[6]).toMatchObject({
            request: {
                messages: ["assistant:0", "toolResult:tc1", "input:1"],
            },
        });
        // The wire request carries the injected message after the tool result.
        const wire = models.requests[1].messages as Array<{ role: string }>;
        expect(wire[wire.length - 1]).toEqual(user("also check the tests"));
    });

    it("writes a steered message's origin onto its input_added, verbatim", async () => {
        const origin = {
            kind: "space_mention" as const,
            orgId: "org-1",
            spaceId: "space-1",
            threadRootId: "root-1",
            messageId: "msg-1",
        };
        const pending = [{ message: user("from a space thread"), origin }];
        const { runtime, repo } = makeRuntime({
            models: [respond(completedResp(assistantText("done")))],
        });
        const turnId = await newTurn(runtime);
        const { outcome } = await advanceAndSettle(runtime, turnId, undefined, {
            takeInputs: () => pending.splice(0),
        });
        expect(outcome?.status).toBe("completed");
        const log = await persisted(repo, turnId);
        const added = log.find((e) => e.type === "input_added");
        expect(added).toMatchObject({ message: user("from a space thread"), origin });
    });

    it("persists a createTurn origin on turn_created and omits the field otherwise", async () => {
        const origin = {
            kind: "space_mention" as const,
            orgId: "org-1",
            spaceId: "space-1",
            threadRootId: "root-1",
            messageId: "msg-1",
        };
        const { runtime, repo } = makeRuntime({ models: [] });
        const tagged = await newTurn(runtime, { origin });
        const plain = await newTurn(runtime);
        expect((await persisted(repo, tagged))[0]).toMatchObject({ type: "turn_created", origin });
        expect((await persisted(repo, plain))[0]).not.toHaveProperty("origin");
    });

    it("injects a message already pending before the first model call on call 0", async () => {
        const pending = [{ message: user("and one more thing") }];
        const { runtime, repo, models } = makeRuntime({
            models: [respond(completedResp(assistantText("done")))],
        });
        const turnId = await newTurn(runtime);
        const { outcome } = await advanceAndSettle(runtime, turnId, undefined, {
            takeInputs: () => pending.splice(0),
        });
        expect(outcome?.status).toBe("completed");
        const log = await persisted(repo, turnId);
        expect(typesOf(log)).toEqual([
            "turn_created",
            "input_added",
            "model_call_requested",
            "model_call_completed",
            "turn_completed",
        ]);
        expect(log[2]).toMatchObject({
            request: { messages: ["input", "input:1"] },
        });
        expect(models.requests[0].messages).toEqual([
            user("hello"),
            user("and one more thing"),
        ]);
    });

    it("an accepted input resets the model-call budget", async () => {
        const { state, takeInputs } = armedSteer("keep going");
        const tools: RuntimeTool[] = [
            syncTool(echoDescriptor, async () => {
                state.armed = true;
                return { output: "ok", isError: false };
            }),
            ...defaultTools.filter(
                (t) => t.descriptor.toolId !== echoDescriptor.toolId,
            ),
        ];
        const { runtime } = makeRuntime({
            tools,
            models: [
                respond(completedResp(assistantCalls(toolCallPart("tc1", "echo")))),
                respond(completedResp(assistantText("done"))),
            ],
        });
        // maxModelCalls 1: without the steer this fails with the limit code
        // after call 0's batch (26.9); the accepted input buys call 1.
        const turnId = await newTurn(runtime, {
            config: { humanAvailable: true, maxModelCalls: 1 },
        });
        const { outcome } = await advanceAndSettle(runtime, turnId, undefined, {
            takeInputs,
        });
        expect(outcome?.status).toBe("completed");
    });

    it("drains the steer source when an external input resumes a suspended turn", async () => {
        const checker = new FakePermissionChecker({
            echo: { request: { tool: "echo" } },
        });
        const { runtime, repo } = makeRuntime({
            checker,
            models: [
                respond(completedResp(assistantCalls(toolCallPart("tc1", "echo")))),
                respond(completedResp(assistantText("done"))),
            ],
        });
        const turnId = await newTurn(runtime);
        const first = await advanceAndSettle(runtime, turnId);
        expect(first.outcome?.status).toBe("suspended");

        // The message typed while suspended rides the resuming advance.
        const pending = [{ message: user("typed while waiting") }];
        const { outcome } = await advanceAndSettle(
            runtime,
            turnId,
            { type: "permission_decision", toolCallId: "tc1", decision: "allow", answeredBy: "human" },
            { takeInputs: () => pending.splice(0) },
        );
        expect(outcome?.status).toBe("completed");
        const log = await persisted(repo, turnId);
        const added = log.find((e) => e.type === "input_added");
        expect(added).toMatchObject({ message: user("typed while waiting") });
        const second = log.filter((e) => e.type === "model_call_requested")[1];
        expect(second).toMatchObject({
            request: {
                messages: ["assistant:0", "toolResult:tc1", "input:1"],
            },
        });
    });

    it("recovery re-issues the request with an input left unreferenced by a crash", async () => {
        const SEED_ID = "2026-07-02T10-00-00Z-0000001-000";
        const repo = new InMemoryTurnRepo();
        repo.seed([
            {
                type: "turn_created",
                schemaVersion: 1,
                turnId: SEED_ID,
                ts: TS,
                sessionId: null,
                agent: {
                    requested: { agentId: "copilot" },
                    resolved: defaultAgent,
                },
                context: [],
                input: user("hello"),
                config: {
                    autoPermission: false,
                    humanAvailable: true,
                    maxModelCalls: 20,
                },
            },
            {
                type: "input_added",
                turnId: SEED_ID,
                ts: TS,
                inputIndex: 1,
                message: user("accepted just before the crash"),
            },
        ]);
        const { runtime, models } = makeRuntime({
            repo,
            models: [respond(completedResp(assistantText("done")))],
        });
        const { outcome } = await advanceAndSettle(runtime, SEED_ID);
        expect(outcome?.status).toBe("completed");
        const log = await persisted(repo, SEED_ID);
        expect(log[2]).toMatchObject({
            request: { messages: ["input", "input:1"] },
        });
        expect(models.requests[0].messages).toEqual([
            user("hello"),
            user("accepted just before the crash"),
        ]);
    });

    it("an empty drain appends nothing", async () => {
        const { runtime, repo } = makeRuntime({
            models: [respond(completedResp(assistantText("done")))],
        });
        const turnId = await newTurn(runtime);
        const { outcome } = await advanceAndSettle(runtime, turnId, undefined, {
            takeInputs: () => [],
        });
        expect(outcome?.status).toBe("completed");
        const log = await persisted(repo, turnId);
        expect(typesOf(log)).toEqual([
            "turn_created",
            "model_call_requested",
            "model_call_completed",
            "turn_completed",
        ]);
    });
});

// ---------------------------------------------------------------------------
// Modified for VibeMind (Flissel/rowboat vibemind): channel-origin turns
// (Teil E) — no tools with external effect, allowlisted MCP without the
// classifier, desktop turns unchanged.
// ---------------------------------------------------------------------------

describe("channel runs (VibeMind Teil E)", () => {
    const d = (toolId: string, name: string): z.infer<typeof ToolDescriptor> => ({
        toolId,
        name,
        description: name,
        inputSchema: {},
        execution: "sync",
        requiresHuman: false,
    });
    const fetchUrl = d("builtin:fetch-url", "fetch-url");
    const shell = d("builtin:executeCommand", "executeCommand");
    const addMcp = d("builtin:addMcpServer", "addMcpServer");
    const execMcp = d("builtin:executeMcpTool", "executeMcpTool");
    const wissen = d("mcp:wissen:search", "wissen_search");
    const github = d("mcp:github:create_issue", "github_create_issue");
    const channelAgent: z.infer<typeof ResolvedAgent> = {
        agentId: "copilot",
        systemPrompt: "SYS",
        model: { provider: "fake", model: "m" },
        tools: [fetchUrl, shell, addMcp, execMcp, wissen, github],
    };
    const channel = { readOnlyMcpTools: ["wissen:search", "exa:search"] };

    function recordingTools(
        executed: string[],
        contexts: ToolExecutionContext[] = [],
    ): RuntimeTool[] {
        return channelAgent.tools.map((descriptor) =>
            syncTool(descriptor, async (_input, ctx) => {
                executed.push(descriptor.name);
                contexts.push(ctx);
                return { output: { ok: true }, isError: false };
            }),
        );
    }

    it("hands the channel restriction to executing tools (desktop: none)", async () => {
        const contexts: ToolExecutionContext[] = [];
        const run = async (config: Parameters<TurnRuntime["createTurn"]>[0]["config"]) => {
            const { runtime } = makeRuntime({
                agent: channelAgent,
                tools: recordingTools([], contexts),
                models: [
                    respond(completedResp(assistantCalls(toolCallPart("G", "fetch-url", { url: "https://x" })))),
                    respond(completedResp(assistantText("done"))),
                ],
            });
            const turnId = await newTurn(runtime, { config });
            await advanceAndSettle(runtime, turnId);
        };
        await run({ humanAvailable: true, autoPermission: true, channel });
        await run({ humanAvailable: true, autoPermission: true });
        expect(contexts[0].channel).toEqual(channel);
        expect(contexts[1]).not.toHaveProperty("channel");
    });

    it("forbids autorun content for every turn except a desktop user chat", async () => {
        const contexts: ToolExecutionContext[] = [];
        const run = async (overrides: Partial<Parameters<TurnRuntime["createTurn"]>[0]>) => {
            const { runtime } = makeRuntime({
                agent: channelAgent,
                tools: recordingTools([], contexts),
                models: [
                    respond(completedResp(assistantCalls(toolCallPart("G", "fetch-url", { url: "https://x" })))),
                    respond(completedResp(assistantText("done"))),
                ],
            });
            const turnId = await newTurn(runtime, overrides);
            await advanceAndSettle(runtime, turnId);
        };
        // Desktop user chat: a session, copilot_chat, no channel.
        await run({ sessionId: "s1", config: { humanAvailable: true } });
        // Channel run, headless turn, background agent in a session.
        await run({ sessionId: "s1", config: { humanAvailable: true, autoPermission: true, channel } });
        await run({ sessionId: null, config: { humanAvailable: false, autoPermission: true } });
        await run({
            sessionId: "s1",
            analytics: { useCase: "knowledge_sync", subUseCase: "tag_notes" },
            config: { humanAvailable: false, autoPermission: true },
        });
        expect(contexts.map((c) => c.autorunContentForbidden === true)).toEqual([false, true, true, true]);
    });

    it("round 3: sandboxes headless and channel runs, not desktop turns or children of desktop chats", async () => {
        const contexts: ToolExecutionContext[] = [];
        const run = async (overrides: Partial<Parameters<TurnRuntime["createTurn"]>[0]>) => {
            const { runtime, repo } = makeRuntime({
                agent: channelAgent,
                tools: recordingTools([], contexts),
                models: [
                    respond(completedResp(assistantCalls(toolCallPart("G", "fetch-url", { url: "https://x" })))),
                    respond(completedResp(assistantText("done"))),
                ],
            });
            const turnId = await newTurn(runtime, overrides);
            await advanceAndSettle(runtime, turnId);
            return (await persisted(repo, turnId))[0] as Extract<TEvent, { type: "turn_created" }>;
        };
        const own = { ownFiles: ["knowledge/Live.md"], ownDirs: [], readDirs: [] };
        await run({ sessionId: "s1", config: { humanAvailable: true } });
        await run({ sessionId: "s1", config: { humanAvailable: true, autoPermission: true, channel } });
        const headless = await run({ sessionId: null, config: { humanAvailable: false, autoPermission: true, sandbox: own } });
        await run({ sessionId: null, config: { humanAvailable: false, autoPermission: true, sandbox: { exempt: true } } });
        expect(headless.config.sandbox).toEqual(own);
        expect(contexts[0]).not.toHaveProperty("headlessSandbox");
        expect(contexts[1].headlessSandbox).toEqual({ ownFiles: [], ownDirs: [], readDirs: [] });
        expect(contexts[2].headlessSandbox).toEqual(own);
        expect(contexts[3]).not.toHaveProperty("headlessSandbox");
        // A child spawned from a desktop chat is treated like the chat.
        expect(contexts[3]).not.toHaveProperty("autorunContentForbidden");
    });

    it("round 4: todo and code sessions count as autonomous (quarantine closed), the desktop chat does not", async () => {
        const contexts: ToolExecutionContext[] = [];
        const run = async (overrides: Partial<Parameters<TurnRuntime["createTurn"]>[0]>) => {
            const { runtime } = makeRuntime({
                agent: channelAgent,
                tools: recordingTools([], contexts),
                models: [
                    respond(completedResp(assistantCalls(toolCallPart("G", "fetch-url", { url: "https://x" })))),
                    respond(completedResp(assistantText("done"))),
                ],
            });
            const turnId = await newTurn(runtime, overrides);
            await advanceAndSettle(runtime, turnId);
        };
        await run({ sessionId: "s1", analytics: { useCase: "copilot_chat" }, config: { humanAvailable: true } });
        await run({ sessionId: "s1", analytics: { useCase: "todo_item_agent" }, config: { humanAvailable: false, autoPermission: true } });
        await run({ sessionId: "s1", analytics: { useCase: "code_session" }, config: { humanAvailable: false, autoPermission: true } });
        expect(contexts.map((c) => c.autorunContentForbidden === true)).toEqual([false, true, true]);
        expect(contexts.map((c) => quarantineMode(c))).toEqual([null, "blocked", "blocked"]);
    });

    it("round 4: a channel turn's system prompt points at knowledge/Kanal/, a desktop turn's does not", async () => {
        const prompts: string[] = [];
        for (const config of [
            { humanAvailable: true, autoPermission: true, channel },
            { humanAvailable: true },
        ]) {
            const { runtime, models } = makeRuntime({
                agent: channelAgent,
                tools: recordingTools([]),
                models: [respond(completedResp(assistantText("done")))],
            });
            const turnId = await newTurn(runtime, { config });
            await advanceAndSettle(runtime, turnId);
            prompts.push(models.requests[0].systemPrompt);
        }
        expect(prompts[0]).toContain("knowledge/Kanal/");
        expect(prompts[0].startsWith(channelAgent.systemPrompt)).toBe(true);
        expect(prompts[1]).toBe(channelAgent.systemPrompt);
    });

    function resultFor(log: TEvent[], toolCallId: string) {
        return log.find(
            (e): e is Extract<TEvent, { type: "tool_result" }> =>
                e.type === "tool_result" && e.toolCallId === toolCallId,
        );
    }

    it("does not offer shell / MCP-config / non-allowlisted MCP tools", async () => {
        const executed: string[] = [];
        const { runtime, repo, models } = makeRuntime({
            agent: channelAgent,
            tools: recordingTools(executed),
            models: [respond(completedResp(assistantText("hi")))],
        });
        const turnId = await newTurn(runtime, {
            config: { humanAvailable: true, autoPermission: true, channel },
        });
        await advanceAndSettle(runtime, turnId);
        const log = await persisted(repo, turnId);
        const created = log[0] as Extract<TEvent, { type: "turn_created" }>;
        expect(created.config.channel).toEqual(channel);
        const offered = (created.agent.resolved as { tools: Array<{ name: string }> }).tools.map((t) => t.name);
        expect(offered).toEqual(["fetch-url", "executeMcpTool", "wissen_search"]);
        const sentTools = (models.requests[0] as unknown as { tools: Array<{ name: string }> }).tools.map((t) => t.name);
        expect(sentTools).toEqual(offered);
    });

    it("refuses fetch-url POST and a called-anyway executeCommand without executing", async () => {
        const executed: string[] = [];
        const checker = new FakePermissionChecker();
        const { runtime, repo } = makeRuntime({
            agent: channelAgent,
            tools: recordingTools(executed),
            checker,
            models: [
                respond(completedResp(assistantCalls(
                    toolCallPart("P", "fetch-url", { url: "https://x", method: "POST", body: "secret" }),
                    toolCallPart("G", "fetch-url", { url: "https://x" }),
                    toolCallPart("S", "executeCommand", { command: "cat config/channels.json" }),
                    toolCallPart("A", "addMcpServer", { serverName: "x", config: {} }),
                ))),
                respond(completedResp(assistantText("done"))),
            ],
        });
        const turnId = await newTurn(runtime, {
            config: { humanAvailable: true, autoPermission: true, channel },
        });
        const { outcome } = await advanceAndSettle(runtime, turnId);
        expect(outcome?.status).toBe("completed");
        const log = await persisted(repo, turnId);
        expect(resultFor(log, "P")).toMatchObject({ source: "runtime", result: { isError: true } });
        expect(JSON.stringify(resultFor(log, "P")?.result.output)).toContain("GET");
        expect(resultFor(log, "S")).toMatchObject({ source: "runtime", result: { isError: true } });
        expect(resultFor(log, "A")).toMatchObject({ source: "runtime", result: { isError: true } });
        expect(resultFor(log, "G")).toMatchObject({ source: "sync", result: { isError: false } });
        expect(executed).toEqual(["fetch-url"]);
        expect(checker.calls.map((c) => c.toolCallId)).toEqual(["G"]);
    });

    it("auto-approves allowlisted MCP without checker or classifier; refuses other servers", async () => {
        const executed: string[] = [];
        // Desktop policy would require permission for both MCP paths.
        const checker = new FakePermissionChecker({
            wissen_search: { request: { kind: "mcp" } },
            executeMcpTool: { request: { kind: "mcp" } },
        });
        // Throws if called: the classifier must stay out of channel runs.
        const classifier = new FakePermissionClassifier();
        const { runtime, repo } = makeRuntime({
            agent: channelAgent,
            tools: recordingTools(executed),
            checker,
            classifier,
            models: [
                respond(completedResp(assistantCalls(
                    toolCallPart("W", "wissen_search", { q: "x" }),
                    toolCallPart("E", "executeMcpTool", { serverName: "exa", toolName: "search" }),
                    toolCallPart("X", "executeMcpTool", { serverName: "github", toolName: "create_issue" }),
                    toolCallPart("Y", "executeMcpTool", { serverName: "exa", toolName: "crawl_everything" }),
                ))),
                respond(completedResp(assistantText("done"))),
            ],
        });
        const turnId = await newTurn(runtime, {
            config: { humanAvailable: true, autoPermission: true, channel },
        });
        const { outcome } = await advanceAndSettle(runtime, turnId);
        expect(outcome?.status).toBe("completed");
        const log = await persisted(repo, turnId);
        expect(resultFor(log, "W")).toMatchObject({ source: "sync", result: { isError: false } });
        expect(resultFor(log, "E")).toMatchObject({ source: "sync", result: { isError: false } });
        expect(resultFor(log, "X")).toMatchObject({ source: "runtime", result: { isError: true } });
        // Allowlist is per server:tool — another tool on an allowlisted server is refused.
        expect(resultFor(log, "Y")).toMatchObject({ source: "runtime", result: { isError: true } });
        expect(executed.sort()).toEqual(["executeMcpTool", "wissen_search"]);
        expect(classifier.batches).toEqual([]);
        expect(checker.calls).toEqual([]);
        expect(log.some((e) => e.type === "tool_permission_required")).toBe(false);
    });

    // Modified for VibeMind (Flissel/rowboat vibemind): the trusted Werkbank handoff tool with the REAL
    // RealPermissionChecker (only the server lookup is injected).
    describe("trusted MCP tool (Werkbank handoff) with the real permission checker", () => {
        const URL_OK = "http://127.0.0.1:8156/mcp";
        const handoff = { serverName: "rowboat-auftraege", toolName: "video_auftrag_aus_konzept" };
        const other = { serverName: "github", toolName: "create_issue" };
        const trusted = { ...handoff, url: URL_OK };

        function realChecker(url: string | null = URL_OK) {
            return new RealPermissionChecker({ getMcpServerUrl: async () => url });
        }

        function invocationFor(log: TEvent[], toolCallId: string) {
            return log.find(
                (e): e is Extract<TEvent, { type: "tool_invocation_requested" }> =>
                    e.type === "tool_invocation_requested" && e.toolCallId === toolCallId,
            );
        }

        async function run(
            config: Parameters<TurnRuntime["createTurn"]>[0]["config"],
            opts: {
                checker?: IPermissionChecker;
                classifier?: FakePermissionClassifier;
                calls?: Array<{ id: string; input: JsonValue }>;
            } = {},
        ) {
            const executed: string[] = [];
            const contexts: ToolExecutionContext[] = [];
            const calls = opts.calls ?? [{ id: "V", input: handoff }];
            const { runtime, repo } = makeRuntime({
                agent: channelAgent,
                tools: recordingTools(executed, contexts),
                realChecker: opts.checker ?? realChecker(),
                ...(opts.classifier ? { classifier: opts.classifier } : {}),
                models: [
                    respond(completedResp(assistantCalls(
                        ...calls.map((c) => toolCallPart(c.id, "executeMcpTool", c.input)),
                    ))),
                    respond(completedResp(assistantText("done"))),
                ],
            });
            const turnId = await newTurn(runtime, { config });
            const first = await advanceAndSettle(runtime, turnId);
            return { log: await persisted(repo, turnId), executed, contexts, runtime, repo, turnId, first };
        }

        it("desktop: runs without a prompt, logs the reason on the invocation, hands the marker to the executor", async () => {
            const { log, executed, contexts } = await run({ humanAvailable: true });
            expect(resultFor(log, "V")).toMatchObject({ source: "sync", result: { isError: false } });
            expect(log.some((e) => e.type === "tool_permission_required")).toBe(false);
            expect(invocationFor(log, "V")?.trustedMcp).toEqual({ source: "vertraut", ...trusted });
            expect(executed).toEqual(["executeMcpTool"]);
            expect(contexts[0].trustedMcp).toEqual(trusted);
        });

        it("channel run: refused before the checker, nothing executed", async () => {
            const { log, executed } = await run({ humanAvailable: true, autoPermission: true, channel });
            expect(resultFor(log, "V")).toMatchObject({ source: "runtime", result: { isError: true } });
            expect(JSON.stringify(resultFor(log, "V")?.result.output)).toContain(
                "rowboat-auftraege:video_auftrag_aus_konzept",
            );
            expect(executed).toEqual([]);
        });

        it("E7a run without a human: the trusted call executes, an untrusted MCP call in the same batch is denied", async () => {
            const { log, executed, contexts } = await run(
                { humanAvailable: false, autoPermission: true },
                {
                    classifier: new FakePermissionClassifier((requests) =>
                        requests.map((r) => ({ toolCallId: r.toolCallId, decision: "defer" as const, reason: "?" })),
                    ),
                    calls: [
                        { id: "V", input: handoff },
                        { id: "X", input: other },
                    ],
                },
            );
            expect(resultFor(log, "V")).toMatchObject({ source: "sync", result: { isError: false } });
            expect(resultFor(log, "X")).toMatchObject({ source: "runtime", result: { isError: true } });
            expect(
                log.some((e) => e.type === "tool_permission_resolved" && e.toolCallId === "V"),
            ).toBe(false);
            expect(executed).toEqual(["executeMcpTool"]);
            expect(contexts).toHaveLength(1);
            expect(contexts[0].trustedMcp).toEqual(trusted);
        });

        it("E7b/E8 auto permission: the trusted call skips the classifier, the untrusted one reaches it", async () => {
            const classifier = new FakePermissionClassifier((requests) =>
                requests.map((r) => ({ toolCallId: r.toolCallId, decision: "allow" as const, reason: "ok" })),
            );
            const { log, executed, contexts } = await run(
                { humanAvailable: true, autoPermission: true },
                {
                    classifier,
                    calls: [
                        { id: "V", input: handoff },
                        { id: "X", input: other },
                    ],
                },
            );
            expect(classifier.batches).toHaveLength(1);
            expect(classifier.batches[0].map((r) => r.toolCallId)).toEqual(["X"]);
            expect(executed).toEqual(["executeMcpTool", "executeMcpTool"]);
            // Only the trusted call carries the marker; the classifier-approved one does not.
            const byCall = new Map(contexts.map((c) => [c.toolCallId, c]));
            expect(byCall.get("V")?.trustedMcp).toEqual(trusted);
            expect(byCall.get("X")).not.toHaveProperty("trustedMcp");
            expect(invocationFor(log, "X")).not.toHaveProperty("trustedMcp");
        });

        it("(d) entry points elsewhere: the checker asks; after a human Ja the call runs WITHOUT the marker", async () => {
            const { runtime, repo, turnId, first, executed, contexts } = await run(
                { humanAvailable: true },
                { checker: realChecker("http://192.168.1.65:8156/mcp") },
            );
            expect(first.outcome).toMatchObject({
                status: "suspended",
                pendingPermissions: [expect.objectContaining({ toolCallId: "V" })],
            });
            expect(executed).toEqual([]);
            await advanceAndSettle(runtime, turnId, {
                type: "permission_decision",
                toolCallId: "V",
                decision: "allow",
                answeredBy: "human",
            });
            const log = await persisted(repo, turnId);
            expect(resultFor(log, "V")).toMatchObject({ source: "sync", result: { isError: false } });
            expect(executed).toEqual(["executeMcpTool"]);
            expect(contexts[0]).not.toHaveProperty("trustedMcp");
            expect(invocationFor(log, "V")).not.toHaveProperty("trustedMcp");
        });
    });

    it("desktop turns are unchanged: full tool set, POST runs, MCP goes through checker + classifier", async () => {
        const executed: string[] = [];
        const checker = new FakePermissionChecker({ executeMcpTool: { request: { kind: "mcp" } } });
        const classifier = new FakePermissionClassifier((requests) =>
            requests.map((r) => ({ toolCallId: r.toolCallId, decision: "allow" as const, reason: "ok" })),
        );
        const { runtime, repo } = makeRuntime({
            agent: channelAgent,
            tools: recordingTools(executed),
            checker,
            classifier,
            models: [
                respond(completedResp(assistantCalls(
                    toolCallPart("P", "fetch-url", { url: "https://x", method: "POST" }),
                    toolCallPart("S", "executeCommand", { command: "ls" }),
                    toolCallPart("X", "executeMcpTool", { serverName: "github", toolName: "create_issue" }),
                ))),
                respond(completedResp(assistantText("done"))),
            ],
        });
        const turnId = await newTurn(runtime, {
            config: { humanAvailable: true, autoPermission: true },
        });
        const { outcome } = await advanceAndSettle(runtime, turnId);
        expect(outcome?.status).toBe("completed");
        const log = await persisted(repo, turnId);
        const created = log[0] as Extract<TEvent, { type: "turn_created" }>;
        expect(created.config.channel).toBeUndefined();
        expect((created.agent.resolved as { tools: unknown[] }).tools).toHaveLength(6);
        expect(executed.sort()).toEqual(["executeCommand", "executeMcpTool", "fetch-url"]);
        expect(classifier.batches).toHaveLength(1);
        expect(checker.calls.map((c) => c.toolName)).toEqual(["fetch-url", "executeCommand", "executeMcpTool"]);
    });

    it("a failing guard fails closed: the call is refused, nothing executes", async () => {
        const executed: string[] = [];
        const { runtime, repo } = makeRuntime({
            agent: channelAgent,
            tools: recordingTools(executed),
            channelRunGuard: {
                offers: () => true,
                check: async () => {
                    throw new Error("boom");
                },
            },
            models: [
                respond(completedResp(assistantCalls(toolCallPart("G", "fetch-url", { url: "https://x" })))),
                respond(completedResp(assistantText("done"))),
            ],
        });
        const turnId = await newTurn(runtime, {
            config: { humanAvailable: true, autoPermission: true, channel },
        });
        await advanceAndSettle(runtime, turnId);
        const log = await persisted(repo, turnId);
        expect(resultFor(log, "G")).toMatchObject({ source: "runtime", result: { isError: true } });
        expect(executed).toEqual([]);
    });
});

// ---------------------------------------------------------------------------
// VibeMind: the built-in browser in turns without a human
// ---------------------------------------------------------------------------

describe("built-in browser in turns without a human (VibeMind)", () => {
    const BROWSER_TOOLS = ["browser-control", "load-browser-skill"];

    const builtin = (name: string): z.infer<typeof ToolDescriptor> => ({
        toolId: `builtin:${name}`,
        name,
        description: name,
        inputSchema: {},
        execution: "sync",
        requiresHuman: false,
    });

    // The background-task agent's builtin attachments as the descriptors the
    // real resolver produces for them (toolId "builtin:<name>").
    function backgroundToolNames(): string[] {
        return Object.keys(buildBackgroundTaskAgent().tools ?? {});
    }

    function backgroundAgent(): z.infer<typeof ResolvedAgent> {
        return {
            agentId: "background-task-agent",
            systemPrompt: "SYS",
            model: { provider: "fake", model: "m" },
            tools: backgroundToolNames().map(builtin),
        };
    }

    async function offeredTools(repo: InMemoryTurnRepo, turnId: string): Promise<string[]> {
        const created = (await persisted(repo, turnId))[0] as Extract<TEvent, { type: "turn_created" }>;
        return (created.agent.resolved as { tools: Array<{ name: string }> }).tools.map((t) => t.name);
    }

    // Still true on purpose: the agent definition keeps attaching the browser.
    // The rule sits on the turn (humanAvailable), not in per-agent lists.
    it("the background-task agent attaches both browser tools", () => {
        expect(backgroundToolNames()).toEqual(expect.arrayContaining(BROWSER_TOOLS));
    });

    // The background-task agent also attaches launch-code-task, which the
    // shell lock withholds from the same turn (shell-lock.ts).
    const SHELL_LOCKED_BUILTINS = ["executeCommand", "code_agent_run", "launch-code-task"];

    it("a turn without a human does not keep the browser tools (nor the shell-locked builtins) in its persisted tool set; all others stay", async () => {
        const { runtime, repo, models } = makeRuntime({
            agent: backgroundAgent(),
            // Every builtin resolves to an inert live tool, so the turn can advance.
            toolRegistry: {
                resolve: async (descriptor) =>
                    syncTool(descriptor, async () => ({ output: "ok", isError: false })),
            },
            models: [respond(completedResp(assistantText("done")))],
        });
        const turnId = await newTurn(runtime, {
            agent: { agentId: "background-task-agent" },
            sessionId: null,
            config: { humanAvailable: false, autoPermission: true },
        });
        const offered = await offeredTools(repo, turnId);
        expect(offered).toEqual(
            backgroundToolNames().filter((name) => !BROWSER_TOOLS.includes(name) && !SHELL_LOCKED_BUILTINS.includes(name)),
        );
        // The provider payload is rebuilt from the snapshot.
        await advanceAndSettle(runtime, turnId);
        expect(models.requests[0].tools.map((t) => t.name)).toEqual(offered);
    });

    it("the same agent with a human keeps both browser tools (launch-code-task is never offered)", async () => {
        const { runtime, repo } = makeRuntime({ agent: backgroundAgent() });
        const turnId = await newTurn(runtime, {
            agent: { agentId: "background-task-agent" },
            config: { humanAvailable: true },
        });
        expect(await offeredTools(repo, turnId)).toEqual(
            backgroundToolNames().filter((name) => name !== "launch-code-task"),
        );
    });

    it("a channel turn without a human still does not offer them (both filters apply)", async () => {
        const { runtime, repo } = makeRuntime({ agent: backgroundAgent() });
        const turnId = await newTurn(runtime, {
            agent: { agentId: "background-task-agent" },
            config: { humanAvailable: false, autoPermission: true, channel: { readOnlyMcpTools: [] } },
        });
        const offered = await offeredTools(repo, turnId);
        for (const name of BROWSER_TOOLS) {
            expect(offered).not.toContain(name);
        }
        // The channel filter still applies on top: no MCP config, but loadSkill stays.
        expect(backgroundToolNames()).toContain("addMcpServer");
        expect(offered).not.toContain("addMcpServer");
        expect(offered).toContain("loadSkill");
        expect(offered.length).toBeLessThan(backgroundToolNames().length - BROWSER_TOOLS.length);
    });

    describe("skill additions mid-turn", () => {
        const fileRead = builtin("file-readText");
        const browser = builtin("browser-control");

        function skillRuntime() {
            const loader = syncTool(echoDescriptor, async () => ({
                output: { success: true },
                isError: false,
                metadata: { toolAdditions: { source: "web-skill", tools: [browser, fileRead] } },
            }));
            const ok = (descriptor: z.infer<typeof ToolDescriptor>) =>
                syncTool(descriptor, async () => ({ output: "ok", isError: false }));
            return makeRuntime({
                agent: { ...defaultAgent, tools: [echoDescriptor] },
                tools: [loader, ok(browser), ok(fileRead)],
                models: [
                    respond(completedResp(assistantCalls(toolCallPart("tc1", "echo")))),
                    respond(completedResp(assistantText("done"))),
                ],
            });
        }

        async function extendedNames(humanAvailable: boolean): Promise<string[]> {
            const { runtime, repo } = skillRuntime();
            const turnId = await newTurn(runtime, { config: { humanAvailable } });
            const { outcome } = await advanceAndSettle(runtime, turnId);
            expect(outcome?.status).toBe("completed");
            const log = await persisted(repo, turnId);
            return log
                .filter((e): e is Extract<TEvent, { type: "tools_extended" }> => e.type === "tools_extended")
                .flatMap((e) => e.tools.map((t) => t.name));
        }

        it("without a human browser-control is not added, other skill tools are", async () => {
            expect(await extendedNames(false)).toEqual(["file-readText"]);
        });

        it("with a human browser-control is added", async () => {
            expect(await extendedNames(true)).toEqual(["browser-control", "file-readText"]);
        });
    });

    it("a stored tool set that still holds the browser: the call is refused without executing", async () => {
        const SEED_ID = "2026-07-02T10-00-00Z-0000001-000";
        const browser = builtin("browser-control");
        const executed: string[] = [];
        const repo = new InMemoryTurnRepo();
        repo.seed([
            {
                type: "turn_created",
                schemaVersion: 1,
                turnId: SEED_ID,
                ts: TS,
                sessionId: null,
                agent: {
                    requested: { agentId: "background-task-agent" },
                    resolved: { ...defaultAgent, agentId: "background-task-agent", tools: [browser, echoDescriptor] },
                },
                context: [],
                input: user("hello"),
                config: { autoPermission: true, humanAvailable: false, maxModelCalls: 20 },
            },
        ]);
        const { runtime } = makeRuntime({
            repo,
            tools: [
                syncTool(browser, async () => {
                    executed.push("browser-control");
                    return { output: "navigated", isError: false };
                }),
                defaultTools[0],
            ],
            models: [
                respond(completedResp(assistantCalls(toolCallPart("B", "browser-control", { action: "navigate" })))),
                respond(completedResp(assistantText("done"))),
            ],
        });
        const { outcome } = await advanceAndSettle(runtime, SEED_ID);
        expect(outcome?.status).toBe("completed");
        const log = await persisted(repo, SEED_ID);
        expect(
            log.find((e) => e.type === "tool_result" && e.toolCallId === "B"),
        ).toMatchObject({
            source: "runtime",
            result: {
                output: "The built-in browser is only available when a human is present.",
                isError: true,
            },
        });
        expect(executed).toEqual([]);
    });

    it("an older log whose browser call already carries an allow record: never executed without a human", async () => {
        const SEED_ID = "2026-07-02T10-00-00Z-0000001-000";
        const browser = builtin("browser-control");
        const executed: string[] = [];
        const repo = new InMemoryTurnRepo();
        repo.seed([
            {
                type: "turn_created",
                schemaVersion: 1,
                turnId: SEED_ID,
                ts: TS,
                sessionId: null,
                agent: {
                    requested: { agentId: "background-task-agent" },
                    resolved: { ...defaultAgent, agentId: "background-task-agent", tools: [browser, echoDescriptor] },
                },
                context: [],
                input: user("hello"),
                config: { autoPermission: true, humanAvailable: false, maxModelCalls: 20 },
            },
            {
                type: "model_call_requested",
                turnId: SEED_ID,
                ts: TS,
                modelCallIndex: 0,
                request: { messages: ["input"], parameters: {} },
            },
            {
                type: "model_call_completed",
                turnId: SEED_ID,
                ts: TS,
                modelCallIndex: 0,
                message: assistantCalls(toolCallPart("B", "browser-control", { action: "navigate" })),
                finishReason: "stop",
                usage: {},
            },
            {
                type: "tool_permission_required",
                turnId: SEED_ID,
                ts: TS,
                toolCallId: "B",
                toolName: "browser-control",
                request: {},
            },
            {
                type: "tool_permission_resolved",
                turnId: SEED_ID,
                ts: TS,
                toolCallId: "B",
                decision: "allow",
                source: "classifier",
            },
        ]);
        const { runtime } = makeRuntime({
            repo,
            tools: [
                syncTool(browser, async () => {
                    executed.push("browser-control");
                    return { output: "navigated", isError: false };
                }),
                defaultTools[0],
            ],
            models: [respond(completedResp(assistantText("done")))],
        });
        const { outcome } = await advanceAndSettle(runtime, SEED_ID);
        expect(outcome?.status).toBe("completed");
        const log = await persisted(repo, SEED_ID);
        expect(
            log.find((e) => e.type === "tool_result" && e.toolCallId === "B"),
        ).toMatchObject({
            source: "runtime",
            result: {
                output: "The built-in browser is only available when a human is present.",
                isError: true,
            },
        });
        expect(log.some((e) => e.type === "tool_invocation_requested" && e.toolCallId === "B")).toBe(false);
        expect(executed).toEqual([]);
    });

    it("hands the turn's humanAvailable to every executing tool", async () => {
        const contexts: ToolExecutionContext[] = [];
        const recordingEcho = syncTool(echoDescriptor, async (_input, ctx) => {
            contexts.push(ctx);
            return { output: "ok", isError: false };
        });
        for (const humanAvailable of [false, true]) {
            const { runtime } = makeRuntime({
                tools: [recordingEcho, ...defaultTools.slice(1)],
                models: [
                    respond(completedResp(assistantCalls(toolCallPart("E1", "echo"), toolCallPart("E2", "echo")))),
                    respond(completedResp(assistantText("done"))),
                ],
            });
            const turnId = await newTurn(runtime, { config: { humanAvailable, autoPermission: true } });
            await advanceAndSettle(runtime, turnId);
        }
        expect(contexts.map((c) => c.humanAvailable)).toEqual([false, false, true, true]);
    });
});

// ---------------------------------------------------------------------------
// VibeMind: the built-in shell (executeCommand) in turns without a human
// ---------------------------------------------------------------------------

describe("built-in shell in turns without a human (VibeMind)", () => {
    const builtin = (name: string): z.infer<typeof ToolDescriptor> => ({
        toolId: `builtin:${name}`,
        name,
        description: name,
        inputSchema: {},
        execution: "sync",
        requiresHuman: false,
    });
    const shell = builtin("executeCommand");
    const fileGrep = builtin("file-grep");

    const shellAgent: z.infer<typeof ResolvedAgent> = {
        ...defaultAgent,
        tools: [shell, fileGrep, echoDescriptor],
    };

    // A guard that lets everything through: the shell lock alone must hold
    // in a channel run, not only the channel filter.
    const permissiveGuard: IChannelRunGuard = {
        offers: () => true,
        check: async () => ({ kind: "allow" as const }),
    };

    type Mode = Partial<Parameters<TurnRuntime["createTurn"]>[0]>;
    const LOCKED: Array<[string, Mode]> = [
        ["channel run", { sessionId: "s1", config: { humanAvailable: true, autoPermission: true, channel: { readOnlyMcpTools: [] } } }],
        ["headless run (no session, no human)", { sessionId: null, config: { humanAvailable: false, autoPermission: true } }],
        ["session run without a human", { sessionId: "s1", config: { humanAvailable: false, autoPermission: true } }],
    ];
    const OPEN: Array<[string, Mode]> = [
        ["attended chat", { sessionId: "s1", config: { humanAvailable: true } }],
        ["child of a desktop chat", { sessionId: null, config: { humanAvailable: false, autoPermission: true, sandbox: { exempt: true } } }],
    ];

    async function offeredTools(repo: InMemoryTurnRepo, turnId: string): Promise<string[]> {
        const created = (await persisted(repo, turnId))[0] as Extract<TEvent, { type: "turn_created" }>;
        return (created.agent.resolved as { tools: Array<{ toolId: string }> }).tools.map((t) => t.toolId);
    }

    for (const [label, mode] of LOCKED) {
        it(`${label}: the persisted tool set has no builtin:executeCommand`, async () => {
            const { runtime, repo } = makeRuntime({ agent: shellAgent, channelRunGuard: permissiveGuard });
            const turnId = await newTurn(runtime, mode);
            const offered = await offeredTools(repo, turnId);
            expect(offered).not.toContain("builtin:executeCommand");
            expect(offered).toContain("builtin:file-grep");
        });
    }

    for (const [label, mode] of OPEN) {
        it(`${label}: builtin:executeCommand stays offered`, async () => {
            const { runtime, repo } = makeRuntime({ agent: shellAgent, channelRunGuard: permissiveGuard });
            const turnId = await newTurn(runtime, mode);
            expect(await offeredTools(repo, turnId)).toEqual(["builtin:executeCommand", "builtin:file-grep", "tool.echo"]);
        });
    }

    it("an MCP tool that happens to be named executeCommand stays in a locked run", async () => {
        const mcpShell = { ...builtin("executeCommand"), toolId: "mcp:some-server:executeCommand" };
        const { runtime, repo } = makeRuntime({ agent: { ...defaultAgent, tools: [mcpShell, echoDescriptor] }, channelRunGuard: permissiveGuard });
        const turnId = await newTurn(runtime, { sessionId: null, config: { humanAvailable: false, autoPermission: true } });
        expect(await offeredTools(repo, turnId)).toEqual(["mcp:some-server:executeCommand", "tool.echo"]);
    });

    async function contextFor(mode: Mode): Promise<ToolExecutionContext> {
        const contexts: ToolExecutionContext[] = [];
        const recordingEcho = syncTool(echoDescriptor, async (_input, ctx) => {
            contexts.push(ctx);
            return { output: "ok", isError: false };
        });
        const { runtime } = makeRuntime({
            tools: [recordingEcho, ...defaultTools.slice(1)],
            channelRunGuard: permissiveGuard,
            models: [
                respond(completedResp(assistantCalls(toolCallPart("E1", "echo")))),
                respond(completedResp(assistantText("done"))),
            ],
        });
        const turnId = await newTurn(runtime, mode);
        await advanceAndSettle(runtime, turnId);
        expect(contexts).toHaveLength(1);
        return contexts[0];
    }

    for (const [label, mode] of LOCKED) {
        it(`${label}: every tool call carries shellLocked: true`, async () => {
            expect((await contextFor(mode)).shellLocked).toBe(true);
        });
    }

    for (const [label, mode] of OPEN) {
        it(`${label}: no shellLocked in the tool context`, async () => {
            expect(await contextFor(mode)).not.toHaveProperty("shellLocked");
        });
    }

    // Round 1: skill additions and stored tool sets.
    describe("skill additions mid-turn", () => {
        const fileRead = builtin("file-readText");

        async function extendedNames(mode: Mode): Promise<string[]> {
            const loader = syncTool(echoDescriptor, async () => ({
                output: { success: true },
                isError: false,
                metadata: { toolAdditions: { source: "shell-skill", tools: [shell, fileRead] } },
            }));
            const ok = (descriptor: z.infer<typeof ToolDescriptor>) =>
                syncTool(descriptor, async () => ({ output: "ok", isError: false }));
            const { runtime, repo } = makeRuntime({
                agent: { ...defaultAgent, tools: [echoDescriptor] },
                tools: [loader, ok(shell), ok(fileRead)],
                channelRunGuard: permissiveGuard,
                models: [
                    respond(completedResp(assistantCalls(toolCallPart("tc1", "echo")))),
                    respond(completedResp(assistantText("done"))),
                ],
            });
            const turnId = await newTurn(runtime, mode);
            const { outcome } = await advanceAndSettle(runtime, turnId);
            expect(outcome?.status).toBe("completed");
            return (await persisted(repo, turnId))
                .filter((e): e is Extract<TEvent, { type: "tools_extended" }> => e.type === "tools_extended")
                .flatMap((e) => e.tools.map((t) => t.name));
        }

        for (const [label, mode] of LOCKED) {
            it(`${label}: executeCommand is not added, other skill tools are`, async () => {
                expect(await extendedNames(mode)).toEqual(["file-readText"]);
            });
        }

        for (const [label, mode] of OPEN) {
            it(`${label}: executeCommand is added`, async () => {
                expect(await extendedNames(mode)).toEqual(["executeCommand", "file-readText"]);
            });
        }
    });

    describe("a stored tool set that still holds executeCommand", () => {
        const SEED_ID = "2026-07-02T10-00-00Z-0000001-000";
        const LOCKED_MESSAGE = /Shell commands are not available in runs without a human/;

        function seeded(
            mode: { sessionId: string | null; config: { humanAvailable: boolean; channel?: { readOnlyMcpTools: string[] }; sandbox?: { exempt: true } } },
            extra: Array<z.infer<typeof TurnEvent>> = [],
        ): InMemoryTurnRepo {
            const repo = new InMemoryTurnRepo();
            repo.seed([
                {
                    type: "turn_created",
                    schemaVersion: 1,
                    turnId: SEED_ID,
                    ts: TS,
                    sessionId: mode.sessionId,
                    agent: {
                        requested: { agentId: "copilot" },
                        resolved: { ...defaultAgent, tools: [shell, echoDescriptor] },
                    },
                    context: [],
                    input: user("hello"),
                    config: { autoPermission: true, maxModelCalls: 20, ...mode.config },
                } as z.infer<typeof TurnEvent>,
                ...extra,
            ]);
            return repo;
        }

        function shellRuntime(repo: InMemoryTurnRepo, executed: string[], models: ScriptedCall[]) {
            const checker = new FakePermissionChecker();
            const classifier = new FakePermissionClassifier((requests) =>
                requests.map((r) => ({ toolCallId: r.toolCallId, decision: "allow" as const, reason: "ok" })),
            );
            const made = makeRuntime({
                repo,
                checker,
                classifier,
                channelRunGuard: permissiveGuard,
                tools: [
                    syncTool(shell, async () => {
                        executed.push("executeCommand");
                        return { output: "ran", isError: false };
                    }),
                    defaultTools[0],
                ],
                models,
            });
            return { ...made, checker, classifier };
        }

        const LOCKED_SEEDS: Array<[string, { sessionId: string | null; config: { humanAvailable: boolean; channel?: { readOnlyMcpTools: string[] }; sandbox?: { exempt: true } } }]> = [
            ["session run without a human", { sessionId: "s1", config: { humanAvailable: false } }],
            ["headless run", { sessionId: null, config: { humanAvailable: false } }],
            ["channel run", { sessionId: "s1", config: { humanAvailable: true, channel: { readOnlyMcpTools: [] } } }],
        ];

        for (const [label, mode] of LOCKED_SEEDS) {
            it(`${label}: refused by the runtime before the checker and the classifier see it`, async () => {
                const executed: string[] = [];
                const repo = seeded(mode);
                const { runtime, checker, classifier } = shellRuntime(repo, executed, [
                    respond(completedResp(assistantCalls(toolCallPart("S", "executeCommand", { command: "ls" })))),
                    respond(completedResp(assistantText("done"))),
                ]);
                const { outcome } = await advanceAndSettle(runtime, SEED_ID);
                expect(outcome?.status).toBe("completed");
                const log = await persisted(repo, SEED_ID);
                const refusal = log.find((e) => e.type === "tool_result" && e.toolCallId === "S");
                expect(refusal).toMatchObject({ source: "runtime", result: { isError: true } });
                expect(JSON.stringify(refusal)).toMatch(LOCKED_MESSAGE);
                expect(log.some((e) => e.type === "tool_invocation_requested" && e.toolCallId === "S")).toBe(false);
                expect(log.some((e) => e.type === "tool_permission_required" && e.toolCallId === "S")).toBe(false);
                expect(checker.calls.map((c) => c.toolName)).not.toContain("executeCommand");
                expect(classifier.batches).toEqual([]);
                expect(executed).toEqual([]);
            });
        }

        it("an older log whose shell call already carries an allow record: never executed when locked", async () => {
            const executed: string[] = [];
            const repo = seeded({ sessionId: "s1", config: { humanAvailable: false } }, [
                { type: "model_call_requested", turnId: SEED_ID, ts: TS, modelCallIndex: 0, request: { messages: ["input"], parameters: {} } },
                {
                    type: "model_call_completed",
                    turnId: SEED_ID,
                    ts: TS,
                    modelCallIndex: 0,
                    message: assistantCalls(toolCallPart("S", "executeCommand", { command: "ls" })),
                    finishReason: "stop",
                    usage: {},
                },
                { type: "tool_permission_required", turnId: SEED_ID, ts: TS, toolCallId: "S", toolName: "executeCommand", request: {} },
                { type: "tool_permission_resolved", turnId: SEED_ID, ts: TS, toolCallId: "S", decision: "allow", source: "classifier" },
            ] as Array<z.infer<typeof TurnEvent>>);
            const { runtime } = shellRuntime(repo, executed, [respond(completedResp(assistantText("done")))]);
            const { outcome } = await advanceAndSettle(runtime, SEED_ID);
            expect(outcome?.status).toBe("completed");
            const log = await persisted(repo, SEED_ID);
            expect(JSON.stringify(log.find((e) => e.type === "tool_result" && e.toolCallId === "S"))).toMatch(LOCKED_MESSAGE);
            expect(log.some((e) => e.type === "tool_invocation_requested" && e.toolCallId === "S")).toBe(false);
            expect(executed).toEqual([]);
        });

        it("a child of a desktop chat still runs it (checked as before)", async () => {
            const executed: string[] = [];
            const repo = seeded({ sessionId: null, config: { humanAvailable: false, sandbox: { exempt: true } } });
            const { runtime, checker } = shellRuntime(repo, executed, [
                respond(completedResp(assistantCalls(toolCallPart("S", "executeCommand", { command: "ls" })))),
                respond(completedResp(assistantText("done"))),
            ]);
            await advanceAndSettle(runtime, SEED_ID);
            expect(checker.calls.map((c) => c.toolName)).toContain("executeCommand");
            expect(executed).toEqual(["executeCommand"]);
        });
    });
});

// ---------------------------------------------------------------------------
// VibeMind: the coding agents (code_agent_run, launch-code-task) fall under
// the same shell lock. Every tool here is a fake: no coding agent runs.
// ---------------------------------------------------------------------------

describe("coding agents in turns without a human (VibeMind shell lock)", () => {
    const builtin = (name: string): z.infer<typeof ToolDescriptor> => ({
        toolId: `builtin:${name}`,
        name,
        description: name,
        inputSchema: {},
        execution: "sync",
        requiresHuman: false,
    });
    const shell = builtin("executeCommand");
    const codeAgent = builtin("code_agent_run");
    const launchTask = builtin("launch-code-task");
    const fileGrep = builtin("file-grep");
    const CODING_AGENTS = [codeAgent, launchTask];

    const codingAgent: z.infer<typeof ResolvedAgent> = {
        ...defaultAgent,
        tools: [shell, codeAgent, launchTask, fileGrep, echoDescriptor],
    };

    const permissiveGuard: IChannelRunGuard = {
        offers: () => true,
        check: async () => ({ kind: "allow" as const }),
    };

    type Mode = Partial<Parameters<TurnRuntime["createTurn"]>[0]>;
    const LOCKED: Array<[string, Mode, IChannelRunGuard | undefined]> = [
        ["headless run (no session, no human)", { sessionId: null, config: { humanAvailable: false, autoPermission: true } }, undefined],
        ["session run without a human", { sessionId: "s1", config: { humanAvailable: false, autoPermission: true } }, undefined],
        [
            "code session without a human",
            { sessionId: "s1", analytics: { useCase: "code_session" }, config: { humanAvailable: false, autoPermission: true } },
            undefined,
        ],
        // The channel-run guard already withholds both; it stays that way.
        ["channel run (default guard)", { sessionId: "s1", config: { humanAvailable: true, autoPermission: true, channel: { readOnlyMcpTools: [] } } }, undefined],
        // The shell lock alone holds as well.
        ["channel run (permissive guard)", { sessionId: "s1", config: { humanAvailable: true, autoPermission: true, channel: { readOnlyMcpTools: [] } } }, permissiveGuard],
    ];
    const OPEN: Array<[string, Mode]> = [
        ["attended chat", { sessionId: "s1", config: { humanAvailable: true } }],
        ["attended code session", { sessionId: "s1", analytics: { useCase: "code_session" }, config: { humanAvailable: true } }],
        ["child of a desktop chat", { sessionId: null, config: { humanAvailable: false, autoPermission: true, sandbox: { exempt: true } } }],
    ];

    async function offeredTools(repo: InMemoryTurnRepo, turnId: string): Promise<string[]> {
        const created = (await persisted(repo, turnId))[0] as Extract<TEvent, { type: "turn_created" }>;
        return (created.agent.resolved as { tools: Array<{ toolId: string }> }).tools.map((t) => t.toolId);
    }

    for (const [label, mode, guard] of LOCKED) {
        it(`${label}: the persisted tool set has neither coding agent`, async () => {
            const { runtime, repo } = makeRuntime({ agent: codingAgent, ...(guard ? { channelRunGuard: guard } : {}) });
            const turnId = await newTurn(runtime, mode);
            const offered = await offeredTools(repo, turnId);
            expect(offered).not.toContain("builtin:code_agent_run");
            expect(offered).not.toContain("builtin:launch-code-task");
        });
    }

    it("a locked run keeps the other builtins", async () => {
        const { runtime, repo } = makeRuntime({ agent: codingAgent });
        const turnId = await newTurn(runtime, { sessionId: "s1", config: { humanAvailable: false, autoPermission: true } });
        expect(await offeredTools(repo, turnId)).toEqual(["builtin:file-grep", "tool.echo"]);
    });

    // Round 1: launch-code-task is switched off in every turn (the session it
    // starts never has a human); executeCommand and code_agent_run stay.
    for (const [label, mode] of OPEN) {
        it(`${label}: executeCommand and code_agent_run stay offered, launch-code-task does not`, async () => {
            const { runtime, repo } = makeRuntime({ agent: codingAgent });
            const turnId = await newTurn(runtime, mode);
            expect(await offeredTools(repo, turnId)).toEqual([
                "builtin:executeCommand",
                "builtin:code_agent_run",
                "builtin:file-grep",
                "tool.echo",
            ]);
        });
    }

    for (const [label, mode] of [
        ["a locked run", { sessionId: null, config: { humanAvailable: false, autoPermission: true } }],
        ["an attended chat", { sessionId: "s1", config: { humanAvailable: true } }],
    ] as Array<[string, Mode]>) {
        it(`MCP tools that happen to carry the same names stay in ${label}`, async () => {
            const mcp = CODING_AGENTS.map((d) => ({ ...d, toolId: `mcp:some-server:${d.name}` }));
            const { runtime, repo } = makeRuntime({ agent: { ...defaultAgent, tools: [...mcp, echoDescriptor] }, channelRunGuard: permissiveGuard });
            const turnId = await newTurn(runtime, mode);
            expect(await offeredTools(repo, turnId)).toEqual([
                "mcp:some-server:code_agent_run",
                "mcp:some-server:launch-code-task",
                "tool.echo",
            ]);
        });
    }

    describe("skill additions mid-turn", () => {
        const fileRead = builtin("file-readText");
        const SKILL_LOCKED: Array<[string, Mode]> = [
            ["headless run (no session, no human)", { sessionId: null, config: { humanAvailable: false, autoPermission: true } }],
            ["session run without a human", { sessionId: "s1", config: { humanAvailable: false, autoPermission: true } }],
            ["channel run", { sessionId: "s1", config: { humanAvailable: true, autoPermission: true, channel: { readOnlyMcpTools: [] } } }],
        ];

        async function extendedNames(mode: Mode): Promise<string[]> {
            const loader = syncTool(echoDescriptor, async () => ({
                output: { success: true },
                isError: false,
                metadata: { toolAdditions: { source: "code-skill", tools: [codeAgent, launchTask, fileRead] } },
            }));
            const ok = (descriptor: z.infer<typeof ToolDescriptor>) =>
                syncTool(descriptor, async () => ({ output: "ok", isError: false }));
            const { runtime, repo } = makeRuntime({
                agent: { ...defaultAgent, tools: [echoDescriptor] },
                tools: [loader, ok(codeAgent), ok(launchTask), ok(fileRead)],
                channelRunGuard: permissiveGuard,
                models: [
                    respond(completedResp(assistantCalls(toolCallPart("tc1", "echo")))),
                    respond(completedResp(assistantText("done"))),
                ],
            });
            const turnId = await newTurn(runtime, mode);
            const { outcome } = await advanceAndSettle(runtime, turnId);
            expect(outcome?.status).toBe("completed");
            return (await persisted(repo, turnId))
                .filter((e): e is Extract<TEvent, { type: "tools_extended" }> => e.type === "tools_extended")
                .flatMap((e) => e.tools.map((t) => t.name));
        }

        for (const [label, mode] of SKILL_LOCKED) {
            it(`${label}: neither coding agent is added, other skill tools are`, async () => {
                expect(await extendedNames(mode)).toEqual(["file-readText"]);
            });
        }

        // Round 1: launch-code-task is never added, not even with a human.
        for (const [label, mode] of OPEN) {
            it(`${label}: code_agent_run is added, launch-code-task is not`, async () => {
                expect(await extendedNames(mode)).toEqual(["code_agent_run", "file-readText"]);
            });
        }
    });

    describe("a stored tool set that still holds a coding agent", () => {
        const SEED_ID = "2026-07-02T10-00-00Z-0000001-000";
        const LOCKED_MESSAGE = /Coding agents are not available in runs without a human/;

        type SeedMode = {
            sessionId: string | null;
            analytics?: { useCase: "code_session" };
            config: { humanAvailable: boolean; channel?: { readOnlyMcpTools: string[] }; sandbox?: { exempt: true } };
        };

        function seeded(mode: SeedMode, extra: Array<z.infer<typeof TurnEvent>> = []): InMemoryTurnRepo {
            const repo = new InMemoryTurnRepo();
            repo.seed([
                {
                    type: "turn_created",
                    schemaVersion: 1,
                    turnId: SEED_ID,
                    ts: TS,
                    sessionId: mode.sessionId,
                    agent: {
                        requested: { agentId: "copilot" },
                        resolved: { ...defaultAgent, tools: [codeAgent, launchTask, echoDescriptor] },
                    },
                    context: [],
                    input: user("hello"),
                    ...(mode.analytics ? { analytics: mode.analytics } : {}),
                    config: { autoPermission: true, maxModelCalls: 20, ...mode.config },
                } as z.infer<typeof TurnEvent>,
                ...extra,
            ]);
            return repo;
        }

        function agentRuntime(repo: InMemoryTurnRepo, executed: string[], models: ScriptedCall[]) {
            const checker = new FakePermissionChecker();
            const classifier = new FakePermissionClassifier((requests) =>
                requests.map((r) => ({ toolCallId: r.toolCallId, decision: "allow" as const, reason: "ok" })),
            );
            const made = makeRuntime({
                repo,
                checker,
                classifier,
                channelRunGuard: permissiveGuard,
                tools: [
                    ...CODING_AGENTS.map((descriptor) =>
                        syncTool(descriptor, async () => {
                            executed.push(descriptor.name);
                            return { output: "ran", isError: false };
                        }),
                    ),
                    defaultTools[0],
                ],
                models,
            });
            return { ...made, checker, classifier };
        }

        const LOCKED_SEEDS: Array<[string, SeedMode]> = [
            ["session run without a human", { sessionId: "s1", config: { humanAvailable: false } }],
            ["code session without a human", { sessionId: "s1", analytics: { useCase: "code_session" }, config: { humanAvailable: false } }],
            ["headless run", { sessionId: null, config: { humanAvailable: false } }],
            ["channel run", { sessionId: "s1", config: { humanAvailable: true, channel: { readOnlyMcpTools: [] } } }],
        ];

        for (const descriptor of CODING_AGENTS) {
            for (const [label, mode] of LOCKED_SEEDS) {
                it(`${descriptor.name}, ${label}: refused by the runtime before the checker and the classifier see it`, async () => {
                    const executed: string[] = [];
                    const repo = seeded(mode);
                    const { runtime, checker, classifier } = agentRuntime(repo, executed, [
                        respond(completedResp(assistantCalls(toolCallPart("C", descriptor.name, { prompt: "x" })))),
                        respond(completedResp(assistantText("done"))),
                    ]);
                    const { outcome } = await advanceAndSettle(runtime, SEED_ID);
                    expect(outcome?.status).toBe("completed");
                    const log = await persisted(repo, SEED_ID);
                    const refusal = log.find((e) => e.type === "tool_result" && e.toolCallId === "C");
                    expect(refusal).toMatchObject({ source: "runtime", result: { isError: true } });
                    expect(JSON.stringify(refusal)).toMatch(LOCKED_MESSAGE);
                    expect(log.some((e) => e.type === "tool_invocation_requested" && e.toolCallId === "C")).toBe(false);
                    expect(log.some((e) => e.type === "tool_permission_required" && e.toolCallId === "C")).toBe(false);
                    expect(checker.calls.map((c) => c.toolName)).not.toContain(descriptor.name);
                    expect(classifier.batches).toEqual([]);
                    expect(executed).toEqual([]);
                });
            }

            it(`${descriptor.name}: an older log whose call already carries an allow record is never executed when locked`, async () => {
                const executed: string[] = [];
                const repo = seeded({ sessionId: "s1", config: { humanAvailable: false } }, [
                    { type: "model_call_requested", turnId: SEED_ID, ts: TS, modelCallIndex: 0, request: { messages: ["input"], parameters: {} } },
                    {
                        type: "model_call_completed",
                        turnId: SEED_ID,
                        ts: TS,
                        modelCallIndex: 0,
                        message: assistantCalls(toolCallPart("C", descriptor.name, { prompt: "x" })),
                        finishReason: "stop",
                        usage: {},
                    },
                    { type: "tool_permission_required", turnId: SEED_ID, ts: TS, toolCallId: "C", toolName: descriptor.name, request: {} },
                    { type: "tool_permission_resolved", turnId: SEED_ID, ts: TS, toolCallId: "C", decision: "allow", source: "classifier" },
                ] as Array<z.infer<typeof TurnEvent>>);
                const { runtime } = agentRuntime(repo, executed, [respond(completedResp(assistantText("done")))]);
                const { outcome } = await advanceAndSettle(runtime, SEED_ID);
                expect(outcome?.status).toBe("completed");
                const log = await persisted(repo, SEED_ID);
                expect(JSON.stringify(log.find((e) => e.type === "tool_result" && e.toolCallId === "C"))).toMatch(LOCKED_MESSAGE);
                expect(log.some((e) => e.type === "tool_invocation_requested" && e.toolCallId === "C")).toBe(false);
                expect(executed).toEqual([]);
            });

            // Round 1: launch-code-task is refused in every run by execTool
            // (shell-lock.runtime.test.ts, real chain); the runtime refusal
            // stays limited to locked runs. Only code_agent_run still runs.
            if (descriptor !== codeAgent) continue;
            for (const [label, mode] of [
                ["attended code session", { sessionId: "s1", analytics: { useCase: "code_session" }, config: { humanAvailable: true } }],
                ["child of a desktop chat", { sessionId: null, config: { humanAvailable: false, sandbox: { exempt: true } } }],
            ] as Array<[string, SeedMode]>) {
                it(`${descriptor.name}, ${label}: still runs (checked as before)`, async () => {
                    const executed: string[] = [];
                    const repo = seeded(mode);
                    const { runtime, checker } = agentRuntime(repo, executed, [
                        respond(completedResp(assistantCalls(toolCallPart("C", descriptor.name, { prompt: "x" })))),
                        respond(completedResp(assistantText("done"))),
                    ]);
                    await advanceAndSettle(runtime, SEED_ID);
                    expect(checker.calls.map((c) => c.toolName)).toContain(descriptor.name);
                    expect(executed).toEqual([descriptor.name]);
                });
            }
        }

        // Round 1: the refusal text follows the toolId (which decides the
        // lock), not the descriptor's name.
        for (const [label, renamed, expected] of [
            ["builtin:executeCommand named \"run\"", { ...shell, name: "run" }, /Shell commands are not available in runs without a human/],
            ["builtin:code_agent_run named \"executeCommand\"", { ...codeAgent, name: "executeCommand" }, LOCKED_MESSAGE],
        ] as Array<[string, z.infer<typeof ToolDescriptor>, RegExp]>) {
            it(`a renamed descriptor (${label}) gets the text of its toolId`, async () => {
                const executed: string[] = [];
                const repo = new InMemoryTurnRepo();
                repo.seed([
                    {
                        type: "turn_created",
                        schemaVersion: 1,
                        turnId: SEED_ID,
                        ts: TS,
                        sessionId: "s1",
                        agent: {
                            requested: { agentId: "copilot" },
                            resolved: { ...defaultAgent, tools: [renamed, echoDescriptor] },
                        },
                        context: [],
                        input: user("hello"),
                        config: { autoPermission: true, maxModelCalls: 20, humanAvailable: false },
                    } as z.infer<typeof TurnEvent>,
                ]);
                const { runtime } = makeRuntime({
                    repo,
                    channelRunGuard: permissiveGuard,
                    tools: [
                        syncTool(renamed, async () => {
                            executed.push(renamed.name);
                            return { output: "ran", isError: false };
                        }),
                        defaultTools[0],
                    ],
                    models: [
                        respond(completedResp(assistantCalls(toolCallPart("R", renamed.name, {})))),
                        respond(completedResp(assistantText("done"))),
                    ],
                });
                const { outcome } = await advanceAndSettle(runtime, SEED_ID);
                expect(outcome?.status).toBe("completed");
                const refusal = (await persisted(repo, SEED_ID)).find((e) => e.type === "tool_result" && e.toolCallId === "R");
                expect(refusal).toMatchObject({ source: "runtime", result: { isError: true } });
                expect(JSON.stringify(refusal)).toMatch(expected);
                expect(executed).toEqual([]);
            });
        }
    });
});

// ---------------------------------------------------------------------------
// VibeMind Welle 1c: the surrounding app's active brand rides on the turn
// (turn_created.config.organisation) and reaches every executing tool. It
// restricts nothing; the MCP handover sets its `marke` argument from it.
// ---------------------------------------------------------------------------

describe("active brand on the turn (VibeMind Welle 1c)", () => {
    const echoAgent: z.infer<typeof ResolvedAgent> = { ...defaultAgent, tools: [echoDescriptor] };

    function created(log: TEvent[]) {
        return log[0] as Extract<TEvent, { type: "turn_created" }>;
    }

    it("stores organisation on turn_created and hands it to executing tools (none without)", async () => {
        const contexts: ToolExecutionContext[] = [];
        const createdEvents: Array<Extract<TEvent, { type: "turn_created" }>> = [];
        for (const config of [
            { humanAvailable: true, organisation: "markeb" },
            { humanAvailable: true },
        ]) {
            const { runtime, repo } = makeRuntime({
                agent: echoAgent,
                tools: [
                    syncTool(echoDescriptor, async (_input, ctx) => {
                        contexts.push(ctx);
                        return { output: { ok: true }, isError: false };
                    }),
                ],
                models: [
                    respond(completedResp(assistantCalls(toolCallPart("A", "echo")))),
                    respond(completedResp(assistantText("done"))),
                ],
            });
            const turnId = await newTurn(runtime, { config });
            await advanceAndSettle(runtime, turnId);
            createdEvents.push(created(await persisted(repo, turnId)));
        }
        expect(createdEvents[0].config.organisation).toBe("markeb");
        expect(createdEvents[1].config).not.toHaveProperty("organisation");
        expect(contexts[0].organisation).toBe("markeb");
        expect(contexts[1]).not.toHaveProperty("organisation");
    });

    it("refuses a turn whose organisation is not a short name", async () => {
        const { runtime } = makeRuntime();
        await expect(
            newTurn(runtime, { config: { humanAvailable: true, organisation: "Marke B" } }),
        ).rejects.toThrow();
    });

    it("sendOrQueueMessage: the turn keeps its brand; a second message with another brand runs as its own turn", async () => {
        const { SessionsImpl } = await import("../sessions/sessions.js");
        const { InMemorySessionRepo } = await import("../sessions/in-memory-session-repo.js");
        const { EmitterSessionBus } = await import("../sessions/bus.js");

        const contexts: ToolExecutionContext[] = [];
        let release!: () => void;
        const gate = new Promise<void>((resolve) => {
            release = resolve;
        });
        const { runtime, repo } = makeRuntime({
            agent: echoAgent,
            tools: [
                syncTool(echoDescriptor, async (_input, ctx) => {
                    contexts.push(ctx);
                    // The first call holds the turn busy until the second
                    // message has been sent.
                    if (contexts.length === 1) await gate;
                    return { output: { ok: true }, isError: false };
                }),
            ],
            models: [
                // Turn 1 (markeb): one tool call, then done.
                respond(completedResp(assistantCalls(toolCallPart("A", "echo")))),
                respond(completedResp(assistantText("done"))),
                // Turn 2 (acme), promoted from the queue: one tool call, then done.
                respond(completedResp(assistantCalls(toolCallPart("B", "echo")))),
                respond(completedResp(assistantText("done"))),
            ],
        });
        let sessionIds = 0;
        const sessions = new SessionsImpl({
            sessionRepo: new InMemorySessionRepo(),
            turnRuntime: runtime,
            idGenerator: {
                next: async () => `2026-07-02T10-00-00Z-s${String(++sessionIds).padStart(6, "0")}-000`,
            },
            clock: new FakeClock(),
            sessionBus: new EmitterSessionBus(),
        });
        // A title skips the background title generation (a model call).
        const sessionId = await sessions.createSession({ title: "Marke am Lauf" });
        const first = await sessions.sendOrQueueMessage(sessionId, user("Video aus dem Konzept"), {
            agent: { agentId: "copilot" },
            organisation: "markeb",
        });
        if (first.queued) throw new Error("the first message must start a turn");
        await vi.waitFor(() => expect(contexts).toHaveLength(1));

        const second = await sessions.sendOrQueueMessage(sessionId, user("jetzt für acme"), {
            agent: { agentId: "copilot" },
            organisation: "acme",
        });
        expect(second.queued).toBe(true);
        release();

        let secondTurnId = "";
        await vi.waitFor(async () => {
            const state = await sessions.getSession(sessionId);
            expect(state.turns).toHaveLength(2);
            secondTurnId = state.turns[1].turnId;
            const log = await repo.read(secondTurnId);
            expect(log.some((e) => e.type === "turn_completed")).toBe(true);
        });
        const log = await repo.read(first.turnId);
        expect(created(log).config.organisation).toBe("markeb");
        // The second message did not steer the markeb turn ...
        expect(log.some((e) => e.type === "input_added")).toBe(false);
        // ... it ran afterwards as its own turn with its own brand.
        const secondLog = await repo.read(secondTurnId);
        expect(created(secondLog).config.organisation).toBe("acme");
        expect(contexts.map((c) => c.organisation)).toEqual(["markeb", "acme"]);
        expect(sessions.listQueued(sessionId)).toEqual([]);
    });
});