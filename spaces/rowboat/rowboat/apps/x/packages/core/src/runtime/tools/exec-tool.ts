// Modified for VibeMind (Flissel/rowboat vibemind): ToolContext.channel / autorunContentForbidden / headlessSandbox, channel quarantine (Teil E); ToolContext.trustedMcp; protected paths need ToolContext.humanApproved (#330); ToolContext.organisation is handed to executeTool, which sets the handover's marke; ToolContext.humanAvailable (built-in browser lock, refused in execTool unless humanAvailable === true); ToolContext.shellLocked, executeCommand and the coding agents (code_agent_run, launch-code-task) refused when shell-locked or sandboxed (shell lock); launch-code-task refused in every run.
import { ToolAttachment } from "@x/shared/dist/agent.js";
import type { VertrauterMcpAufruf } from "@x/shared/dist/vertraute-mcp-werkzeuge.js";
import { RunEvent } from "@x/shared/dist/runs.js";
import { z } from "zod";
import { BuiltinTools } from "./catalog.js";
import { executeTool } from "../../mcp/mcp.js";
import { IAbortRegistry } from "../turns/abort-registry.js";
import { sandboxChecker, type HeadlessSandbox } from "./headless-sandbox.js";
import { quarantineChecker, quarantineMode } from "./channel-quarantine.js";
import { needsHumanForProtectedPath } from "./protected-paths.js";
import {
    LAUNCH_CODE_TASK_DISABLED_MESSAGE,
    disabledInEveryTurn,
    lockedInShellLockedTurn,
    shellLockedMessage,
} from "../turns/shell-lock.js";
import { BROWSER_NEEDS_HUMAN_MESSAGE, HUMAN_PRESENT_ONLY_BUILTINS } from "../turns/human-present-tools.js";

/**
 * Context passed to every tool execution, providing abort signal and run metadata.
 */
export interface ToolContext {
    runId: string;
    // The chat session the triggering turn belongs to (turns runtime); null
    // for standalone/headless turns and legacy runs. code_agent_run keys its
    // persistent ACP session on this (context survives across turns) and uses
    // it to resolve Code-section session pins (cwd/agent/policy/model).
    sessionId?: string | null;
    toolCallId: string;
    signal: AbortSignal;
    abortRegistry: IAbortRegistry;
    publish: (event: z.infer<typeof RunEvent>) => Promise<void>;
    // The composer code-mode chip for the message that triggered this turn. When set,
    // it is the authoritative coding agent — code_agent_run uses it rather than the
    // agent the model guessed, so switching the chip deterministically switches agents.
    codeMode?: 'claude' | 'codex' | null;
    // Set for Code-section sessions: the session's working directory and approval
    // policy. code_agent_run honors these over the model's cwd argument and the
    // global approval policy.
    codeCwd?: string | null;
    codePolicy?: 'ask' | 'auto-approve-reads' | 'yolo' | null;
    // Modified for VibeMind (Flissel/rowboat vibemind): set for turns started
    // from a mobile channel (turn_created.config.channel). Builtins apply
    // their execution-time channel restrictions when present (file-grep /
    // file-glob read filter, fetch-url host + redirect checks).
    channel?: { readOnlyMcpTools: string[] };
    // Modified for VibeMind (Flissel/rowboat vibemind): short name of the
    // turn's active brand (turn_created.config.organisation). Restricts
    // nothing; the trusted video handover takes its `marke` argument from it
    // (handed to mcp.ts executeTool as opts.organisation; rule in
    // domains/mcp-marke.ts).
    organisation?: string;
    // Modified for VibeMind (Flissel/rowboat vibemind): true for channel
    // runs and every turn that is not a desktop user chat (background agents
    // such as note tagging / curation). The file write builtins then refuse
    // to introduce autorun content (live / live_note frontmatter, task
    // fences) — see knowledge/autorun-write-check.ts.
    autorunContentForbidden?: boolean;
    // Set for runs no user is watching (headless, legacy engine, channel):
    // file builtins are confined to the sandbox (headless-sandbox.ts).
    headlessSandbox?: HeadlessSandbox;
    // Set only for a call the permission checker allowed WITHOUT a prompt
    // (trusted MCP list): executeTool then connects only if the entry it uses
    // still has the checked, trusted URL.
    trustedMcp?: VertrauterMcpAufruf;
    // VibeMind (ticket #330): true only when a human approved this very call
    // in the permission prompt (turn runtime, permission source "human").
    // Writes to protected paths (protected-paths.ts) are refused otherwise;
    // the legacy engine never sets it.
    humanApproved?: boolean;
    // Modified for VibeMind (Flissel/rowboat vibemind): the turn's
    // config.humanAvailable, set by the turns runtime for every tool call.
    // Unset (legacy runs) means unknown; only an explicit false counts as
    // "no human present" — todo-add then starts delegated runs unattended.
    // For the built-in browser (browser-control, load-browser-skill) only an
    // explicit true counts: unset or false, execTool refuses it.
    humanAvailable?: boolean;
    // Modified for VibeMind (Flissel/rowboat vibemind): true for every tool
    // call of a run that must not use the shell (runtime/turns/shell-lock.ts:
    // channel runs, runs without a human that are not a desktop chat's
    // child). execTool then refuses executeCommand and the coding agents
    // (code_agent_run, launch-code-task).
    shellLocked?: boolean;
}

async function execMcpTool(agentTool: z.infer<typeof ToolAttachment> & { type: "mcp" }, input: Record<string, unknown>, ctx?: ToolContext): Promise<unknown> {
    const result = await executeTool(
        agentTool.mcpServerName,
        agentTool.name,
        input,
        // VibeMind: the run's brand only; mcp.ts executeTool sets or removes
        // the handover's `marke` on the entry it resolves.
        {
            ...(ctx?.trustedMcp ? { vertraut: ctx.trustedMcp } : {}),
            ...(ctx?.organisation ? { organisation: ctx.organisation } : {}),
        },
    );
    return result;
}

export async function execTool(agentTool: z.infer<typeof ToolAttachment>, input: Record<string, unknown>, ctx?: ToolContext): Promise<unknown> {
    // Check abort before starting any tool
    ctx?.signal.throwIfAborted();

    switch (agentTool.type) {
        case "mcp":
            // MCP tools: let complete on graceful stop (most are fast)
            return execMcpTool(agentTool, input, ctx);
        case "builtin": {
            const builtinTool = BuiltinTools[agentTool.name];
            if (!builtinTool || !builtinTool.execute) {
                throw new Error(`Unsupported builtin tool: ${agentTool.name}`);
            }
            // Built-in browser lock (runtime/turns/human-present-tools.ts):
            // only an explicitly attended run drives it. No ctx, an unset
            // humanAvailable (legacy engine) or false: refused. An MCP tool
            // with the same name is not this branch.
            if (HUMAN_PRESENT_ONLY_BUILTINS.has(agentTool.name) && ctx?.humanAvailable !== true) {
                return { error: BROWSER_NEEDS_HUMAN_MESSAGE };
            }
            if (ctx?.headlessSandbox) {
                const refused = await sandboxChecker().toolError(agentTool.name, input, ctx.headlessSandbox);
                if (refused) return { error: refused };
            }
            // Channel quarantine knowledge/Kanal/ (fix round 4): channel runs
            // write only there, other non-desktop runs never touch it.
            const mode = quarantineMode(ctx);
            if (mode) {
                const refused = await quarantineChecker().toolError(agentTool.name, input, mode);
                if (refused) return { error: refused };
            }
            // Protected paths (ticket #330): config/, keys, channels/ ... are
            // written (fix round 1: and read) only after a human approved
            // this call.
            if (ctx?.humanApproved !== true && (await needsHumanForProtectedPath(agentTool.name, input))) {
                return {
                    error: `"${agentTool.name}" would read or change a protected workspace path (config/, keys, channels/, app data) or call Rowboat's own local server. This needs the human's approval in the permission prompt; it was not given for this call.`,
                };
            }
            // Shell lock (runtime/turns/shell-lock.ts): runs without a human
            // (shellLocked) and every sandboxed run (headless, channel,
            // legacy engine) never run a shell command or a coding agent
            // (code_agent_run, launch-code-task).
            if (lockedInShellLockedTurn(agentTool.name) && (ctx?.shellLocked === true || ctx?.headlessSandbox)) {
                return { error: shellLockedMessage(`builtin:${agentTool.name}`) };
            }
            // launch-code-task is switched off in every run (its session never
            // has a human), with or without a ctx.
            if (disabledInEveryTurn(agentTool.name)) {
                return { error: LAUNCH_CODE_TASK_DISABLED_MESSAGE };
            }
            return builtinTool.execute(input, ctx);
        }
    }
}
