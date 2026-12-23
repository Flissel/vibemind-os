// Modified for VibeMind (Flissel/rowboat vibemind): new test module — execTool
// runs the built-in browser (browser-control, load-browser-skill) only in an
// explicitly attended run (ToolContext.humanAvailable === true). No ctx, an
// unset humanAvailable (legacy engine) or false: refused, execute never called.
// No real browser: execute is a spy; MCP calls are recorded, never sent.
import fsSync from "node:fs";
import fs from "node:fs/promises";
import os from "node:os";
import path from "node:path";
import { afterAll, afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const root = fsSync.realpathSync(fsSync.mkdtempSync(path.join(os.tmpdir(), "exec-browser-lock-ws-")));
process.env.ROWBOAT_WORKDIR = root;

// No shim files in the test workspace.
vi.mock("../../slack/agent-slack-exec.js", () => ({ agentSlackShimEnv: () => ({}) }));
// MCP calls are recorded, never sent.
const mcpCalls = vi.hoisted((): Array<{ server: string; tool: string }> => []);
vi.mock("../../mcp/mcp.js", async (importOriginal) => ({
    ...(await importOriginal<Record<string, unknown>>()),
    executeTool: async (server: string, tool: string) => {
        mcpCalls.push({ server, tool });
        return { ok: true };
    },
}));

const { execTool } = await import("./exec-tool.js");
const { BuiltinTools } = await import("./catalog.js");
const { EMPTY_SANDBOX } = await import("./headless-sandbox.js");
const { InMemoryAbortRegistry } = await import("../turns/abort-registry.js");
const humanPresentTools = await import("../turns/human-present-tools.js");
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

const BROWSER_BUILTINS = ["browser-control", "load-browser-skill"] as const;
const INPUTS: Record<(typeof BROWSER_BUILTINS)[number], Record<string, unknown>> = {
    "browser-control": { action: "navigate", url: "about:blank" },
    "load-browser-skill": { site: "example" },
};

const reached: string[] = [];
beforeEach(() => {
    reached.length = 0;
    mcpCalls.length = 0;
    for (const name of BROWSER_BUILTINS) {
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
afterAll(async () => {
    await fs.rm(root, { recursive: true, force: true });
});

describe("execTool browser lock", () => {
    it("the refusal is the one the turns runtime uses", () => {
        expect(humanPresentTools.BROWSER_NEEDS_HUMAN_MESSAGE).toBe(
            "The built-in browser is only available when a human is present.",
        );
    });

    for (const name of BROWSER_BUILTINS) {
        for (const [label, context] of [
            ["no ctx at all", undefined],
            ["ctx without humanAvailable, with headlessSandbox (legacy engine)", ctx({ headlessSandbox: EMPTY_SANDBOX })],
            ["ctx without humanAvailable", ctx()],
            ["humanAvailable: false", ctx({ humanAvailable: false })],
        ] as const) {
            it(`${name}, ${label}: refused, execute never called`, async () => {
                const result = (await execTool({ type: "builtin", name }, INPUTS[name], context)) as { error?: string };
                expect(result.error).toBe(humanPresentTools.BROWSER_NEEDS_HUMAN_MESSAGE);
                expect(reached).toEqual([]);
            });
        }

        it(`${name}, humanAvailable: true: execute is reached`, async () => {
            const result = (await execTool({ type: "builtin", name }, INPUTS[name], ctx({ humanAvailable: true }))) as { error?: string };
            expect(result.error).toBeUndefined();
            expect(reached).toEqual([name]);
        });
    }

    it("an MCP tool named browser-control is not the built-in one: it runs without a human", async () => {
        const result = await execTool(
            { type: "mcp", name: "browser-control", mcpServerName: "fremd", description: "", inputSchema: {} },
            {},
            ctx({ humanAvailable: false }),
        );
        expect(result).toEqual({ ok: true });
        expect(mcpCalls).toEqual([{ server: "fremd", tool: "browser-control" }]);
        expect(reached).toEqual([]);
    });
});
