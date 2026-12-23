// Modified for VibeMind (Flissel/rowboat vibemind): new test module — execTool
// never runs executeCommand, code_agent_run or launch-code-task in a run
// without a human (shell lock), and never runs launch-code-task at all.
import fsSync from "node:fs";
import fs from "node:fs/promises";
import os from "node:os";
import path from "node:path";
import { afterAll, afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const root = fsSync.realpathSync(fsSync.mkdtempSync(path.join(os.tmpdir(), "exec-shell-lock-ws-")));
process.env.ROWBOAT_WORKDIR = root;

// The executor never spawns anything here: both entry points are recorded.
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
// No shim files in the test workspace.
vi.mock("../../slack/agent-slack-exec.js", () => ({ agentSlackShimEnv: () => ({}) }));

const { execTool } = await import("./exec-tool.js");
const { BuiltinTools } = await import("./catalog.js");
const { EMPTY_SANDBOX } = await import("./headless-sandbox.js");
const { InMemoryAbortRegistry } = await import("../turns/abort-registry.js");
type Ctx = NonNullable<Parameters<typeof execTool>[2]>;

function ctx(extra: Partial<Ctx> = {}): Ctx {
    return {
        runId: "t1",
        toolCallId: "c1",
        signal: new AbortController().signal,
        abortRegistry: new InMemoryAbortRegistry(),
        publish: async () => undefined,
        ...extra,
    };
}

const shell = { type: "builtin" as const, name: "executeCommand" };
const COMMANDS = ["cat conf*/mcp.json", "env", "ls"];

beforeEach(() => {
    executed.length = 0;
});

afterAll(async () => {
    await fs.rm(root, { recursive: true, force: true });
});

async function run(command: string, context?: Ctx): Promise<{ error?: string } | null> {
    return (await execTool(shell, { command }, context)) as { error?: string } | null;
}

describe("execTool shell lock", () => {
    for (const [label, extra] of [
        ["headlessSandbox set (headless, channel and legacy runs)", { headlessSandbox: EMPTY_SANDBOX }],
        ["shellLocked: true (session runs without a human)", { shellLocked: true }],
    ] as const) {
        it(`${label}: refused before the executor, which is never called`, async () => {
            for (const command of COMMANDS) {
                const result = await run(command, ctx(extra));
                expect(result?.error, command).toMatch(/shell commands are not available/i);
                expect(result?.error, command).toMatch(/file-grep/);
            }
            expect(executed).toEqual([]);
        });
    }

    it("a ctx with neither: the executor runs every command", async () => {
        for (const command of COMMANDS) {
            const result = await run(command, ctx());
            expect(result?.error, command).toBeUndefined();
        }
        expect(executed).toEqual(COMMANDS);
    });

    it("shellLocked: false is not a lock", async () => {
        await run("ls", ctx({ shellLocked: false }));
        expect(executed).toEqual(["ls"]);
    });

    it("a call without any ctx is unchanged", async () => {
        const result = await run("ls");
        expect(result?.error).toBeUndefined();
        expect(executed).toEqual(["ls"]);
    });

    it("other builtins are not affected by shellLocked", async () => {
        await fs.mkdir(path.join(root, "knowledge"), { recursive: true });
        await fs.writeFile(path.join(root, "knowledge", "x.md"), "# x\n");
        const result = (await execTool(
            { type: "builtin", name: "file-readText" },
            { path: "knowledge/x.md" },
            ctx({ shellLocked: true }),
        )) as { error?: string };
        expect(result.error).toBeUndefined();
    });
});

// The coding agents: their execute is replaced by a spy for the whole
// describe, so no coding agent, process or repository is ever touched.
describe("execTool shell lock: coding agents", () => {
    const CODING_AGENTS = ["code_agent_run", "launch-code-task"] as const;
    const INPUTS: Record<(typeof CODING_AGENTS)[number], Record<string, unknown>> = {
        code_agent_run: { agent: "claude", prompt: "x" },
        "launch-code-task": { taskSlug: "t", title: "x", prompt: "x" },
    };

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

    for (const name of CODING_AGENTS) {
        for (const [label, extra] of [
            ["shellLocked: true", { shellLocked: true }],
            ["headlessSandbox set (legacy engine, headless, channel)", { headlessSandbox: EMPTY_SANDBOX }],
        ] as const) {
            it(`${name}, ${label}: refused, execute never called`, async () => {
                const result = (await execTool({ type: "builtin", name }, INPUTS[name], ctx(extra))) as { error?: string };
                expect(result.error).toMatch(/Coding agents are not available in runs without a human/);
                expect(reached).toEqual([]);
            });
        }

    }

    it("code_agent_run, neither set: execute is reached", async () => {
        const result = (await execTool({ type: "builtin", name: "code_agent_run" }, INPUTS.code_agent_run, ctx())) as { error?: string };
        expect(result.error).toBeUndefined();
        expect(reached).toEqual(["code_agent_run"]);
    });

    it("code_agent_run, shellLocked: false is not a lock", async () => {
        await execTool({ type: "builtin", name: "code_agent_run" }, INPUTS.code_agent_run, ctx({ shellLocked: false }));
        expect(reached).toEqual(["code_agent_run"]);
    });

    // launch-code-task is switched off in every run (its session never has a
    // human): refused without any lock and even without a ctx.
    for (const [label, context] of [
        ["ctx without any lock", ctx()],
        ["shellLocked: false", ctx({ shellLocked: false })],
        ["no ctx at all", undefined],
    ] as const) {
        it(`launch-code-task, ${label}: refused, execute never called`, async () => {
            const result = (await execTool({ type: "builtin", name: "launch-code-task" }, INPUTS["launch-code-task"], context)) as { error?: string };
            expect(result.error).toMatch(/launch-code-task is switched off/);
            expect(reached).toEqual([]);
        });
    }
});
