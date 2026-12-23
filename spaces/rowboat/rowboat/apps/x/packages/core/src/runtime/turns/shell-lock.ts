// Modified for VibeMind (Flissel/rowboat vibemind): new module — the built-in
// shell (executeCommand) and the built-in coding agents (code_agent_run,
// launch-code-task) are offered and executed only in runs with a human or in
// children of a desktop chat; launch-code-task in no run at all (below).
//
// A shell command cannot be checked reliably by its text (globs, variables,
// env / printenv): the allow-list fast path and the protected-path check only
// see the wording. A run no human watches takes its input from notes, mail
// and web pages and runs with automatic permission, so it does not get the
// shell at all; it searches with the file builtins (file-grep, file-glob,
// file-readText, file-list), which the headless sandbox confines. A coding
// agent (Claude Code / Codex, started by code_agent_run directly or through a
// code session by launch-code-task) has a shell of its own, so it is locked
// the same way. A code session a human writes in is an attended run and keeps
// both.
//
// One set of tools, one rule, used by createTurn (not offered), by skill
// additions mid-turn (not added), by the runtime before any permission check
// (a stored tool set that still holds one: refused) and by the tool execution
// (ToolContext.shellLocked, refused in execTool). The legacy engine is locked
// through its headlessSandbox (execTool refuses these builtins there too).
//
// launch-code-task is switched off in every run, attended or not: the code
// session it starts always runs without a human (background-tasks/
// code-sessions.ts), so its coding agent is locked there and the launch would
// only leave a session, a worktree and a "running" row behind. It is never
// offered (createTurn, skill additions) and execTool always refuses it.

const SHELL_TOOL_ID = "builtin:executeCommand";
const LAUNCH_CODE_TASK = "launch-code-task";

// The locked builtins, recognised by their toolId like human-present-tools.ts
// does — an MCP tool that happens to share a name is not the built-in one and
// stays.
const LOCKED_TOOL_IDS: ReadonlySet<string> = new Set([
    SHELL_TOOL_ID,
    "builtin:code_agent_run",
    `builtin:${LAUNCH_CODE_TASK}`,
]);

// The builtins no run gets, recognised the same way.
const NEVER_OFFERED_TOOL_IDS: ReadonlySet<string> = new Set([
    `builtin:${LAUNCH_CODE_TASK}`,
]);

// The error both the runtime and execTool return for a refused shell call.
export const SHELL_LOCKED_MESSAGE =
    "Shell commands are not available in runs without a human. Use the file tools instead: file-grep to search file contents, file-glob to find files by name, file-readText to read a file, file-list to list a folder.";

// The same for a refused coding agent (code_agent_run, launch-code-task).
export const CODING_AGENT_LOCKED_MESSAGE =
    "Coding agents are not available in runs without a human. Do not try to do the coding work another way: report to a human what needs to be done and why (for example in the result of this run), so they can start it themselves.";

// The error execTool returns for launch-code-task in any run.
export const LAUNCH_CODE_TASK_DISABLED_MESSAGE =
    "launch-code-task is switched off: it starts a coding agent in a code session with no human present. Do not try to do the coding work another way: report to a human what needs to be done and why (for example in the result of this run), so they can start it themselves in a code session.";

export interface ShellLockInput {
    // The turn comes from a mobile channel (config.channel set).
    channel: boolean;
    sessionId: string | null;
    humanAvailable: boolean;
    // config.sandbox?.exempt === true (spawn-agent sets it for children of a
    // desktop chat).
    sandboxExempt: boolean;
}

// True when the run must not get the locked builtins: a channel run, or a run
// without a human that is not the child of a desktop chat. A child of a
// desktop chat is the same as runtime.ts's desktopChild: no channel, no
// session, sandbox exempt.
export function shellLockedTurn(input: ShellLockInput): boolean {
    if (input.channel) {
        return true;
    }
    const desktopChild = input.sessionId === null && input.sandboxExempt;
    return !input.humanAvailable && !desktopChild;
}

// False only for the locked builtins, recognised by their toolId.
export function offeredInShellLockedTurn(tool: { toolId: string; name: string }): boolean {
    return !LOCKED_TOOL_IDS.has(tool.toolId);
}

// The same set for execTool, which knows a builtin by its name only.
export function lockedInShellLockedTurn(builtinName: string): boolean {
    return LOCKED_TOOL_IDS.has(`builtin:${builtinName}`);
}

// The refusal text for a locked builtin, chosen by its toolId (which decides
// the lock), never by the descriptor's name.
export function shellLockedMessage(toolId: string): string {
    return toolId === SHELL_TOOL_ID ? SHELL_LOCKED_MESSAGE : CODING_AGENT_LOCKED_MESSAGE;
}

// False only for the builtins no run gets (launch-code-task), recognised by
// their toolId; an MCP tool with the same name stays. Used by createTurn and
// skill additions in every turn.
export function offeredInAnyTurn(tool: { toolId: string; name: string }): boolean {
    return !NEVER_OFFERED_TOOL_IDS.has(tool.toolId);
}

// The same set for execTool (by builtin name): refused in every run, with or
// without a ctx.
export function disabledInEveryTurn(builtinName: string): boolean {
    return NEVER_OFFERED_TOOL_IDS.has(`builtin:${builtinName}`);
}
