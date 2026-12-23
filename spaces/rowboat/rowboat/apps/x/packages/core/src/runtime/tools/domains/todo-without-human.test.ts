// Modified for VibeMind (Flissel/rowboat vibemind): todo-add from a run
// without a human starts delegated items unattended (built-in browser lock).
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { afterAll, beforeEach, describe, expect, it, vi } from "vitest";

const root = fs.realpathSync(fs.mkdtempSync(path.join(os.tmpdir(), "todo-human-ws-")));
process.env.ROWBOAT_WORKDIR = root;

const runTodoItem = vi.fn<(...args: unknown[]) => Promise<object>>(async () => ({}));
vi.mock("../../../todo/runner.js", () => ({ runTodoItem }));

const { todoTools } = await import("./todo.js");
type ToolContext = import("../exec-tool.js").ToolContext;

afterAll(() => {
    fs.rmSync(root, { recursive: true, force: true });
});

beforeEach(() => {
    runTodoItem.mockClear();
    fs.writeFileSync(path.join(root, "todo.md"), "- [ ] @rowboat prepare the deck\n- [ ] plain parent\n");
});

function ctx(flags: Partial<ToolContext> = {}): ToolContext {
    return {
        runId: "t1",
        toolCallId: "c1",
        signal: new AbortController().signal,
        abortRegistry: {} as ToolContext["abortRegistry"],
        publish: async () => undefined,
        ...flags,
    };
}

function todoAdd(items: Array<{ text: string; parent?: string }>, context: ToolContext) {
    return todoTools["todo-add"].execute!({ items }, context) as Promise<{
        success: boolean;
        added?: string[];
        failed?: string[];
    }>;
}

const todoFile = () => fs.readFileSync(path.join(root, "todo.md"), "utf8");

describe("todo-add from a run without a human", () => {
    it("starts a delegated item as an unattended run", async () => {
        const result = await todoAdd([{ text: "@rowboat summarize X" }], ctx({ humanAvailable: false }));
        expect(result.success).toBe(true);
        expect(runTodoItem).toHaveBeenCalledTimes(1);
        // runTodoItem(key, context?, opts?): no extra context, only the option.
        expect(runTodoItem.mock.calls[0]).toHaveLength(3);
        expect(runTodoItem.mock.calls[0][1]).toBeUndefined();
        expect(runTodoItem.mock.calls[0][2]).toEqual({ humanAvailable: false });
    });

    it("refuses a sub-item under a delegated parent, nothing added", async () => {
        const result = await todoAdd(
            [{ text: "send it to everyone", parent: "@rowboat prepare the deck" }],
            ctx({ humanAvailable: false }),
        );
        expect(result.success).toBe(false);
        expect(result.failed).toEqual([
            "send it to everyone (sub-items of an @rowboat item cannot be added from a run without a human)",
        ]);
        expect(todoFile()).not.toMatch(/send it to everyone/);
        expect(runTodoItem).not.toHaveBeenCalled();
    });

    it("a sub-item under a plain parent is still added", async () => {
        const result = await todoAdd([{ text: "first step", parent: "plain parent" }], ctx({ humanAvailable: false }));
        expect(result.success).toBe(true);
        expect(todoFile()).toMatch(/first step/);
        expect(runTodoItem).not.toHaveBeenCalled();
    });

    it("a channel run keeps its own refusal (the channel check runs first)", async () => {
        const result = await todoAdd(
            [{ text: "@rowboat run the deploy" }],
            ctx({ humanAvailable: false, channel: { readOnlyMcpTools: [] } }),
        );
        expect(result.success).toBe(false);
        expect(result.failed?.[0]).toMatch(/mobile channel/);
        expect(runTodoItem).not.toHaveBeenCalled();
    });
});

describe("todo-add with a human or unknown attendance (unchanged)", () => {
    for (const [label, context] of [
        ["no field", ctx()],
        ["humanAvailable: true", ctx({ humanAvailable: true })],
    ] as const) {
        it(`${label}: a delegated item starts its run without the option`, async () => {
            await todoAdd([{ text: "@rowboat summarize Y" }], context);
            expect(runTodoItem).toHaveBeenCalledTimes(1);
            expect(runTodoItem.mock.calls[0]).toHaveLength(1);
        });

        it(`${label}: a sub-item under a delegated parent is added`, async () => {
            const result = await todoAdd([{ text: "second step", parent: "@rowboat prepare the deck" }], context);
            expect(result.success).toBe(true);
            expect(todoFile()).toMatch(/second step/);
        });
    }
});
