// Modified for VibeMind (Flissel/rowboat vibemind): new test module — the shell
// lock through the whole turn loop: real RealPermissionChecker, real
// RealToolRegistry -> execTool -> executeCommand, a temp workspace. The command
// executor itself is recorded, never spawned; the coding agents' execute is a
// spy.
import fsSync from "node:fs";
import fs from "node:fs/promises";
import os from "node:os";
import path from "node:path";
import { afterAll, afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { z } from "zod";
import type { JsonValue, ToolDescriptor, TurnEvent } from "@x/shared/dist/turns.js";
import type { TurnExecution, TurnOutcome } from "./api.js";
import type { IModelRegistry, LlmStreamEvent, ModelStreamRequest, ResolvedModel } from "./model-registry.js";
import type {
    IPermissionChecker,
    IPermissionClassifier,
    PermissionCheckInput,
    PermissionClassification,
    PermissionClassificationBatch,
    PermissionClassificationInput,
} from "./permission.js";

const root = fsSync.realpathSync(fsSync.mkdtempSync(path.join(os.tmpdir(), "shell-lock-turn-ws-")));
process.env.ROWBOAT_WORKDIR = root;

const executed = vi.hoisted((): string[] => []);
vi.mock("../../application/lib/command-executor.js", async (importOriginal) => {
    const original = await importOriginal<typeof import("../../application/lib/command-executor.js")>();
    return {
        ...original,
        executeCommand: async (command: string) => {
            executed.push(command);
            return { stdout: "", stderr: "", exitCode: 0 };
        },
        executeCommandAbortable: (command: string) => {
            executed.push(command);
            return {
                promise: Promise.resolve({ stdout: "", stderr: "", exitCode: 0, wasAborted: false }),
                process: { once: () => undefined },
            };
        },
    };
});
vi.mock("../../slack/agent-slack-exec.js", () => ({ agentSlackShimEnv: () => ({}) }));
vi.mock("../../config/turn_limits.js", () => ({
    loadTurnLimitsSettings: async () => ({ maxModelCalls: 50 }),
}));

const { TurnRuntime } = await import("./runtime.js");
const { InMemoryTurnRepo } = await import("./in-memory-turn-repo.js");
const { TurnRepoContextResolver } = await import("./context-resolver.js");
const { RealPermissionChecker } = await import("./bridges/real-permission-checker.js");
const { RealToolRegistry } = await import("./bridges/real-tool-registry.js");
const { resetSecurityAllowListCache } = await import("../../config/security.js");
const { BuiltinTools } = await import("../tools/catalog.js");

type TEvent = z.infer<typeof TurnEvent>;

const SEED_ID = "2026-12-22T10-00-00Z-0000001-000";
const TS = "2026-12-22T10:00:00Z";

const shellDescriptor: z.infer<typeof ToolDescriptor> = {
    toolId: "builtin:executeCommand",
    name: "executeCommand",
    description: "executeCommand",
    inputSchema: {},
    execution: "sync",
    requiresHuman: false,
};

function respondShell(command: string) {
    return async function* (): AsyncGenerator<LlmStreamEvent, void, void> {
        yield {
            type: "completed",
            message: {
                role: "assistant",
                content: [{ type: "tool-call" as const, toolCallId: "S", toolName: "executeCommand", arguments: { command } }],
            },
            finishReason: "tool-calls",
            usage: { inputTokens: 1, outputTokens: 1, totalTokens: 2 },
        };
    };
}

function respondText(text: string) {
    return async function* (): AsyncGenerator<LlmStreamEvent, void, void> {
        yield {
            type: "completed",
            message: { role: "assistant", content: text },
            finishReason: "stop",
            usage: { inputTokens: 1, outputTokens: 1, totalTokens: 2 },
        };
    };
}

class ScriptedModels implements IModelRegistry {
    private next = 0;
    constructor(private readonly calls: Array<(r: ModelStreamRequest) => AsyncGenerator<LlmStreamEvent, void, void>>) {}
    async resolve(descriptor: ResolvedModel["descriptor"]): Promise<ResolvedModel> {
        return {
            descriptor,
            encodeMessages: (messages) => messages as unknown as JsonValue[],
            stream: (request) => {
                const call = this.calls[this.next++];
                if (!call) throw new Error("no scripted model call remaining");
                return call(request);
            },
        };
    }
}

// The real checker, recording every call it is asked about.
class SpyChecker implements IPermissionChecker {
    seen: string[] = [];
    private readonly real = new RealPermissionChecker();
    async check(input: PermissionCheckInput) {
        this.seen.push(input.toolName);
        return this.real.check(input);
    }
}

class SpyClassifier implements IPermissionClassifier {
    batches: PermissionClassificationInput[][] = [];
    async classify(batch: PermissionClassificationBatch): Promise<PermissionClassification[]> {
        this.batches.push(batch.requests);
        return batch.requests.map((r) => ({ toolCallId: r.toolCallId, decision: "allow" as const, reason: "spy" }));
    }
}

type Mode = { sessionId: string | null; useCase: string; config: { humanAvailable: boolean; channel?: { readOnlyMcpTools: string[] }; sandbox?: { exempt: true } } };

// A turn written before the createTurn filter existed: its stored tool set
// still holds the built-in shell.
function run(mode: Mode, command: string) {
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
                resolved: { agentId: "copilot", systemPrompt: "SYS", model: { provider: "fake", model: "m" }, tools: [shellDescriptor] },
            },
            context: [],
            input: { role: "user", content: "go" },
            analytics: { useCase: mode.useCase },
            config: { autoPermission: true, maxModelCalls: 20, ...mode.config },
        } as TEvent,
    ]);
    const checker = new SpyChecker();
    const classifier = new SpyClassifier();
    const runtime = new TurnRuntime({
        turnRepo: repo,
        idGenerator: { next: async () => "2026-12-22T10-00-00Z-0000099-000" },
        clock: { now: () => TS },
        agentResolver: { resolve: async () => { throw new Error("not used"); } },
        modelRegistry: new ScriptedModels([respondShell(command), respondText("done")]),
        toolRegistry: new RealToolRegistry(),
        contextResolver: new TurnRepoContextResolver({ turnRepo: repo }),
        permissionChecker: checker,
        permissionClassifier: classifier,
        lifecycleBus: { publish: () => undefined },
        turnEventBus: { publish: () => undefined, subscribe: () => () => undefined, subscribeAll: () => () => undefined },
        usageReporter: { reportModelUsage: () => undefined },
    });
    return { runtime, repo, checker, classifier };
}

async function settle(execution: TurnExecution): Promise<TurnOutcome> {
    const drain = (async () => {
        try {
            for await (const _ of execution.events) { /* drain */ }
        } catch { /* outcome carries the error */ }
    })();
    const outcome = await execution.outcome;
    await drain;
    return outcome;
}

function resultFor(log: TEvent[], toolCallId: string) {
    return log.find((e): e is Extract<TEvent, { type: "tool_result" }> => e.type === "tool_result" && e.toolCallId === toolCallId);
}

beforeEach(async () => {
    executed.length = 0;
    await fs.mkdir(path.join(root, "config"), { recursive: true });
    await fs.writeFile(path.join(root, "config", "security.json"), JSON.stringify({ allowedCommands: ["cat", "ls", "env"], allowedFileAccess: [] }));
    resetSecurityAllowListCache();
});

afterAll(async () => {
    await fs.rm(root, { recursive: true, force: true });
});

describe("shell lock through the real chain (stored tool set with executeCommand)", () => {
    const LOCKED: Array<[string, Mode]> = [
        ["session run without a human (to-do run)", { sessionId: "s1", useCase: "todo_item_agent", config: { humanAvailable: false } }],
        ["headless run", { sessionId: null, useCase: "knowledge_sync", config: { humanAvailable: false } }],
    ];

    for (const [label, mode] of LOCKED) {
        it(`${label}: refused, executor never called, checker and classifier never see the command`, async () => {
            const { runtime, repo, checker, classifier } = run(mode, "cat conf*/mcp.json");
            const outcome = await settle(runtime.advanceTurn(SEED_ID));
            expect(outcome.status).toBe("completed");
            const log = await repo.read(SEED_ID);
            const result = resultFor(log, "S");
            expect(result).toMatchObject({ source: "runtime", result: { isError: true } });
            expect(JSON.stringify(result)).toMatch(/Shell commands are not available in runs without a human/);
            expect(log.some((e) => e.type === "tool_permission_required")).toBe(false);
            expect(checker.seen).toEqual([]);
            expect(classifier.batches).toEqual([]);
            expect(executed).toEqual([]);
        });
    }

    it("control: an attended chat runs the same allow-listed command through the same chain", async () => {
        const { runtime, repo, checker } = run(
            { sessionId: "s1", useCase: "copilot_chat", config: { humanAvailable: true } },
            "ls",
        );
        const outcome = await settle(runtime.advanceTurn(SEED_ID));
        expect(outcome.status).toBe("completed");
        expect(resultFor(await repo.read(SEED_ID), "S")).toMatchObject({ source: "sync", result: { isError: false } });
        expect(checker.seen).toEqual(["executeCommand"]);
        expect(executed).toEqual(["ls"]);
    });
});

// The coding agents through the same chain. Their execute is replaced by a
// spy, so no coding agent, process or repository is ever touched.
describe("shell lock through the real chain (stored tool set with a coding agent)", () => {
    const CODING_AGENTS = ["code_agent_run", "launch-code-task"] as const;
    const reached: string[] = [];

    beforeEach(() => {
        reached.length = 0;
        for (const name of CODING_AGENTS) {
            const tool = BuiltinTools[name];
            if (!tool?.execute) throw new Error(`${name} has no execute`);
            vi.spyOn(tool, "execute").mockImplementation(async () => {
                reached.push(name);
                return { success: true };
            });
        }
    });
    afterEach(() => {
        vi.restoreAllMocks();
    });

    function agentRun(mode: Mode, name: string) {
        const descriptor: z.infer<typeof ToolDescriptor> = { ...shellDescriptor, toolId: `builtin:${name}`, name, description: name };
        const checker = new SpyChecker();
        const classifier = new SpyClassifier();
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
                    resolved: { agentId: "copilot", systemPrompt: "SYS", model: { provider: "fake", model: "m" }, tools: [descriptor] },
                },
                context: [],
                input: { role: "user", content: "go" },
                analytics: { useCase: mode.useCase },
                config: { autoPermission: true, maxModelCalls: 20, ...mode.config },
            } as TEvent,
        ]);
        const call = async function* (): AsyncGenerator<LlmStreamEvent, void, void> {
            yield {
                type: "completed",
                message: {
                    role: "assistant",
                    content: [{ type: "tool-call" as const, toolCallId: "C", toolName: name, arguments: { prompt: "x" } }],
                },
                finishReason: "tool-calls",
                usage: { inputTokens: 1, outputTokens: 1, totalTokens: 2 },
            };
        };
        const runtime = new TurnRuntime({
            turnRepo: repo,
            idGenerator: { next: async () => "2026-12-22T10-00-00Z-0000099-000" },
            clock: { now: () => TS },
            agentResolver: { resolve: async () => { throw new Error("not used"); } },
            modelRegistry: new ScriptedModels([call, respondText("done")]),
            toolRegistry: new RealToolRegistry(),
            contextResolver: new TurnRepoContextResolver({ turnRepo: repo }),
            permissionChecker: checker,
            permissionClassifier: classifier,
            lifecycleBus: { publish: () => undefined },
            turnEventBus: { publish: () => undefined, subscribe: () => () => undefined, subscribeAll: () => () => undefined },
            usageReporter: { reportModelUsage: () => undefined },
        });
        return { runtime, repo, checker, classifier };
    }

    const LOCKED: Array<[string, Mode]> = [
        ["code session without a human", { sessionId: "s1", useCase: "code_session", config: { humanAvailable: false } }],
        ["headless run", { sessionId: null, useCase: "knowledge_sync", config: { humanAvailable: false } }],
    ];

    for (const name of CODING_AGENTS) {
        for (const [label, mode] of LOCKED) {
            it(`${name}, ${label}: refused, never executed, checker and classifier never see it`, async () => {
                const { runtime, repo, checker, classifier } = agentRun(mode, name);
                const outcome = await settle(runtime.advanceTurn(SEED_ID));
                expect(outcome.status).toBe("completed");
                const log = await repo.read(SEED_ID);
                const result = resultFor(log, "C");
                expect(result).toMatchObject({ source: "runtime", result: { isError: true } });
                expect(JSON.stringify(result)).toMatch(/Coding agents are not available in runs without a human/);
                expect(log.some((e) => e.type === "tool_permission_required")).toBe(false);
                expect(checker.seen).toEqual([]);
                expect(classifier.batches).toEqual([]);
                expect(reached).toEqual([]);
            });
        }
    }

    // Round 1: launch-code-task is switched off in every run. A run that is
    // not locked lets the call through to execTool, which refuses it.
    const OPEN: Array<[string, Mode]> = [
        ["attended chat", { sessionId: "s1", useCase: "copilot_chat", config: { humanAvailable: true } }],
        ["child of a desktop chat", { sessionId: null, useCase: "copilot_chat", config: { humanAvailable: false, sandbox: { exempt: true } } }],
    ];
    for (const [label, mode] of OPEN) {
        it(`launch-code-task, ${label}: refused by execTool, never executed`, async () => {
            const { runtime, repo } = agentRun(mode, "launch-code-task");
            const outcome = await settle(runtime.advanceTurn(SEED_ID));
            expect(outcome.status).toBe("completed");
            const result = resultFor(await repo.read(SEED_ID), "C");
            expect(result).toMatchObject({ result: { isError: true } });
            expect(JSON.stringify(result)).toMatch(/launch-code-task is switched off/);
            expect(reached).toEqual([]);
        });
    }
});
