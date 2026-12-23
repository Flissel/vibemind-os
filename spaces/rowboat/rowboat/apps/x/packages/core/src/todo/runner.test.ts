// Modified for VibeMind (Flissel/rowboat vibemind): runTodoItem forwards an
// explicit humanAvailable into the session config (built-in browser lock);
// so do startHomeChat, replyHomeChat and commentOnTodoItem (human presence by origin).
import { beforeEach, describe, expect, it, vi } from "vitest";

type Listener = (event: { turnId: string; event: { type: string } }) => void;

const sent: Array<Record<string, unknown>> = [];
const answered: string[] = [];
let listener: Listener | null = null;
// How the next sent turn settles (default: cancelled).
let nextSettle: { type: string; [key: string]: unknown } | null = null;

const fakeSessions = {
    createSession: async () => "s1",
    getSession: async () => ({}),
    sendMessage: async (_sessionId: string, _message: unknown, config: Record<string, unknown>) => {
        sent.push(config);
        // Settle immediately so the runner does not wait for a real turn.
        listener?.({ turnId: "t1", event: nextSettle ?? { type: "turn_cancelled" } });
        nextSettle = null;
        return { turnId: "t1" };
    },
    respondToAskHuman: async (_turnId: string, _toolCallId: string, answer: string) => {
        answered.push(answer);
        listener?.({ turnId: "t1", event: { type: "turn_cancelled" } });
    },
};
const fakeTurnEventBus = {
    subscribeAll: (fn: Listener) => {
        listener = fn;
        return () => {
            listener = null;
        };
    },
};

// The runner resolves sessions and the turn event bus lazily from the DI
// container; this is the seam.
vi.mock("../di/lazy-resolve.js", () => ({
    lazyResolve: async (name: string) => {
        if (name === "sessions") return fakeSessions;
        if (name === "turnEventBus") return fakeTurnEventBus;
        throw new Error(`unexpected dependency: ${name}`);
    },
}));
vi.mock("./fileops.js", () => ({
    TODO_REL_PATH: "todo.md",
    normalizeKey: (key: string) => key,
    findItem: async (key: string) => ({
        item: { key, text: key, checked: false, proposed: false, receipts: [], children: [] },
        parent: undefined,
    }),
    getItem: async () => null,
    attachReceipt: async () => undefined,
    setChecked: async () => undefined,
}));
vi.mock("./session-index.js", () => ({
    getSessionId: async () => null,
    setSessionId: async () => undefined,
}));
vi.mock("../application/notification/notifier.js", () => ({ notifyIfEnabled: async () => undefined }));
vi.mock("../models/defaults.js", () => ({
    getDefaultModelAndProvider: async () => ({ provider: "fake", model: "m" }),
}));
vi.mock("../runtime/assembly/headless.js", () => ({ assistantText: () => null }));
vi.mock("../runtime/turns/bridges/real-agent-resolver.js", () => ({ ASK_HUMAN_TOOL: "ask-human" }));

const { runTodoItem, startHomeChat, replyHomeChat, commentOnTodoItem } = await import("./runner.js");

beforeEach(() => {
    sent.length = 0;
    answered.length = 0;
    listener = null;
    nextSettle = null;
});

describe("runTodoItem attendance", () => {
    it("forwards humanAvailable: false into the session config", async () => {
        const result = await runTodoItem("@rowboat summarize X", undefined, { humanAvailable: false });
        expect(result.turnId).toBe("t1");
        expect(sent).toHaveLength(1);
        expect(sent[0].humanAvailable).toBe(false);
        expect(sent[0]).toMatchObject({ useCase: "todo_item_agent", subUseCase: "manual", autoPermission: true });
    });

    it("leaves the config without humanAvailable when not given (default path unchanged)", async () => {
        await runTodoItem("@rowboat summarize Y");
        expect(sent).toHaveLength(1);
        expect(sent[0]).not.toHaveProperty("humanAvailable");
    });
});

// Human presence by origin: the home-stream chat and item comments carry the
// host's decision the same way.
describe("home chat and comments attendance", () => {
    async function settledSend(): Promise<void> {
        for (let i = 0; i < 50 && sent.length === 0; i++) await new Promise((r) => setTimeout(r, 5));
        // Let the fire-and-forget chat turn finish its bookkeeping.
        await new Promise((r) => setTimeout(r, 20));
    }

    it.each([true, false])("startHomeChat forwards humanAvailable=%s", async (humanAvailable) => {
        await startHomeChat("hello", { humanAvailable });
        await settledSend();
        expect(sent).toHaveLength(1);
        expect(sent[0].humanAvailable).toBe(humanAvailable);
    });

    it.each([true, false])("replyHomeChat forwards humanAvailable=%s", async (humanAvailable) => {
        await replyHomeChat("s1", "more", { humanAvailable });
        expect(sent).toHaveLength(1);
        expect(sent[0].humanAvailable).toBe(humanAvailable);
    });

    it.each([true, false])("commentOnTodoItem forwards humanAvailable=%s", async (humanAvailable) => {
        await commentOnTodoItem("@rowboat summarize Z", "note", { humanAvailable });
        expect(sent).toHaveLength(1);
        expect(sent[0].humanAvailable).toBe(humanAvailable);
    });

    it("a comment without a human leaves a pending question for the human", async () => {
        nextSettle = {
            type: "turn_suspended",
            pendingPermissions: [],
            pendingAsyncTools: [{ toolCallId: "q1", toolId: "builtin:ask-human", toolName: "ask-human", input: { question: "Which one?" } }],
        };
        await runTodoItem("@rowboat ask me");
        expect(sent).toHaveLength(1);

        await commentOnTodoItem("@rowboat ask me", "from a program", { humanAvailable: false });
        expect(answered).toEqual([]);
        expect(sent).toHaveLength(2);
        expect(sent[1].humanAvailable).toBe(false);

        await commentOnTodoItem("@rowboat ask me", "the human's answer");
        expect(answered).toEqual(["the human's answer"]);
        expect(sent).toHaveLength(2);
    });

    it("without it, none of them sets humanAvailable", async () => {
        await startHomeChat("hello");
        await settledSend();
        await replyHomeChat("s1", "more");
        await commentOnTodoItem("@rowboat summarize Z", "note");
        expect(sent).toHaveLength(3);
        for (const config of sent) expect(config).not.toHaveProperty("humanAvailable");
    });
});
