// Modified for VibeMind (Flissel/rowboat vibemind): new module — builtins that
// are offered and executed only in turns with a human present; the refusal
// text both the turns runtime and execTool return.
//
// The built-in browser keeps a persistent profile and can carry signed-in
// sessions. A run without a human (background task, live note, scheduled
// run, channel run, spawned sub-agent) must not drive it.

const BUILTIN_PREFIX = "builtin:";

// The refusal for a built-in browser call without a human: the turns runtime
// (refuseBrowserWithoutHuman) and execTool (every runtime, the legacy engine
// included) return the same text.
export const BROWSER_NEEDS_HUMAN_MESSAGE =
    "The built-in browser is only available when a human is present.";

export const HUMAN_PRESENT_ONLY_BUILTINS: ReadonlySet<string> = new Set<string>([
    "browser-control",
    "load-browser-skill",
]);

// False for a builtin from HUMAN_PRESENT_ONLY_BUILTINS, recognised by its
// toolId ("builtin:<name>") like the channel-run guard does — an MCP tool
// that happens to share the name is not the built-in one and stays.
export function offeredWithoutHuman(tool: { toolId: string; name: string }): boolean {
    if (!tool.toolId.startsWith(BUILTIN_PREFIX)) {
        return true;
    }
    return !HUMAN_PRESENT_ONLY_BUILTINS.has(tool.toolId.slice(BUILTIN_PREFIX.length));
}
