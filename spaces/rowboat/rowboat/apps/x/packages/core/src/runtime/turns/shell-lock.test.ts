// Modified for VibeMind (Flissel/rowboat vibemind): new test module — the
// built-in shell (executeCommand) and the coding agents (code_agent_run,
// launch-code-task) only in runs with a human or in children of a desktop
// chat; launch-code-task in no run at all.
import { describe, expect, it } from "vitest";
import {
    CODING_AGENT_LOCKED_MESSAGE,
    LAUNCH_CODE_TASK_DISABLED_MESSAGE,
    SHELL_LOCKED_MESSAGE,
    disabledInEveryTurn,
    lockedInShellLockedTurn,
    offeredInAnyTurn,
    offeredInShellLockedTurn,
    shellLockedMessage,
    shellLockedTurn,
} from "./shell-lock.js";

describe("shellLockedTurn", () => {
    const cases: Array<[string, Parameters<typeof shellLockedTurn>[0], boolean]> = [
        ["channel run (with a human flag, in a session)", { channel: true, sessionId: "s1", humanAvailable: true, sandboxExempt: false }, true],
        ["channel run without a session, even if marked exempt", { channel: true, sessionId: null, humanAvailable: false, sandboxExempt: true }, true],
        ["headless run without a session and without a human", { channel: false, sessionId: null, humanAvailable: false, sandboxExempt: false }, true],
        ["session run without a human (code session, to-do run)", { channel: false, sessionId: "s1", humanAvailable: false, sandboxExempt: false }, true],
        ["session run without a human, exempt flag alone does not unlock it", { channel: false, sessionId: "s1", humanAvailable: false, sandboxExempt: true }, true],
        ["child of a desktop chat", { channel: false, sessionId: null, humanAvailable: false, sandboxExempt: true }, false],
        ["attended chat", { channel: false, sessionId: "s1", humanAvailable: true, sandboxExempt: false }, false],
    ];

    for (const [label, input, locked] of cases) {
        it(`${label}: ${locked ? "locked" : "not locked"}`, () => {
            expect(shellLockedTurn(input)).toBe(locked);
        });
    }
});

const LOCKED_NAMES = ["executeCommand", "code_agent_run", "launch-code-task"];

describe("offeredInShellLockedTurn", () => {
    for (const name of LOCKED_NAMES) {
        it(`withholds the built-in ${name}`, () => {
            expect(offeredInShellLockedTurn({ toolId: `builtin:${name}`, name })).toBe(false);
        });

        it(`an MCP tool named ${name} is not the built-in one and stays`, () => {
            expect(offeredInShellLockedTurn({ toolId: `mcp:some-server:${name}`, name })).toBe(true);
        });
    }

    it("keeps every other builtin", () => {
        for (const name of ["file-grep", "file-readText", "loadSkill", "file-list"]) {
            expect(offeredInShellLockedTurn({ toolId: `builtin:${name}`, name }), name).toBe(true);
        }
    });
});

describe("lockedInShellLockedTurn (execTool, by builtin name)", () => {
    for (const name of LOCKED_NAMES) {
        it(`${name} is locked`, () => {
            expect(lockedInShellLockedTurn(name)).toBe(true);
        });
    }

    it("other builtins are not", () => {
        for (const name of ["file-grep", "file-readText", "loadSkill", "builtin:executeCommand"]) {
            expect(lockedInShellLockedTurn(name), name).toBe(false);
        }
    });
});

describe("shellLockedMessage (by toolId)", () => {
    it("builtin:executeCommand keeps the shell text", () => {
        expect(shellLockedMessage("builtin:executeCommand")).toBe(SHELL_LOCKED_MESSAGE);
        expect(SHELL_LOCKED_MESSAGE).toMatch(/Shell commands are not available in runs without a human/);
    });

    for (const name of ["code_agent_run", "launch-code-task"]) {
        it(`builtin:${name} gets the coding-agent text`, () => {
            expect(shellLockedMessage(`builtin:${name}`)).toBe(CODING_AGENT_LOCKED_MESSAGE);
        });
    }

    it("a bare tool name is not a toolId: never the shell text", () => {
        expect(shellLockedMessage("executeCommand")).toBe(CODING_AGENT_LOCKED_MESSAGE);
    });

    it("the coding-agent text says it is unavailable without a human and to report to a human", () => {
        expect(CODING_AGENT_LOCKED_MESSAGE).toMatch(/Coding agents are not available in runs without a human/);
        expect(CODING_AGENT_LOCKED_MESSAGE).toMatch(/human/);
        expect(CODING_AGENT_LOCKED_MESSAGE).toMatch(/report/i);
    });
});

// launch-code-task starts a coding agent in a session nobody attends, so it is
// switched off in every turn, attended or not.
describe("offeredInAnyTurn / disabledInEveryTurn (launch-code-task)", () => {
    it("withholds the built-in launch-code-task", () => {
        expect(offeredInAnyTurn({ toolId: "builtin:launch-code-task", name: "launch-code-task" })).toBe(false);
    });

    it("an MCP tool named launch-code-task stays", () => {
        expect(offeredInAnyTurn({ toolId: "mcp:some-server:launch-code-task", name: "launch-code-task" })).toBe(true);
    });

    it("code_agent_run, executeCommand and other builtins stay", () => {
        for (const name of ["code_agent_run", "executeCommand", "file-grep"]) {
            expect(offeredInAnyTurn({ toolId: `builtin:${name}`, name }), name).toBe(true);
        }
    });

    it("execTool sees launch-code-task as disabled, nothing else", () => {
        expect(disabledInEveryTurn("launch-code-task")).toBe(true);
        for (const name of ["code_agent_run", "executeCommand", "file-grep", "builtin:launch-code-task"]) {
            expect(disabledInEveryTurn(name), name).toBe(false);
        }
    });

    it("its text says it is switched off and to report the work to a human", () => {
        expect(LAUNCH_CODE_TASK_DISABLED_MESSAGE).toMatch(/launch-code-task is switched off/);
        expect(LAUNCH_CODE_TASK_DISABLED_MESSAGE).toMatch(/no human/);
        expect(LAUNCH_CODE_TASK_DISABLED_MESSAGE).toMatch(/report/i);
        expect(LAUNCH_CODE_TASK_DISABLED_MESSAGE).toMatch(/code session/i);
    });
});
