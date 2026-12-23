// Modified for VibeMind (Flissel/rowboat vibemind): effectiveServerUrl and the trusted-call check in executeTool (vertraute-mcp-werkzeuge.ts); stdio spawn gate (stdio-approvals.ts, #330 Task 17); listServers shows entries only with secret values hidden, and errors thrown while using an entry are rebuilt without them (verdeckt.ts, verdeckterFehler); brand rule for the trusted video handover on the resolved entry (runtime/tools/domains/mcp-marke.ts, Welle 1c).
import container from "../di/container.js";
import { Client } from "@modelcontextprotocol/sdk/client";
import { SSEClientTransport } from "@modelcontextprotocol/sdk/client/sse.js";
import { StreamableHTTPClientTransport } from "@modelcontextprotocol/sdk/client/streamableHttp.js";
import z from "zod";
import { IMcpConfigRepo } from "./repo.js";
import { Transport } from "@modelcontextprotocol/sdk/shared/transport.js";
import { StdioClientTransport } from "@modelcontextprotocol/sdk/client/stdio.js";
import {
    connectionState,
    ListToolsResponse,
    McpServerConfig,
    McpServerDefinition,
    McpServerList,
} from "@x/shared/dist/mcp.js";
import {
    type VertrauterMcpAufruf,
    vertrauterAufrufPasst,
} from "@x/shared/dist/vertraute-mcp-werkzeuge.js";
import { spacesMcpServers } from "../spaces/orgs.js";
import { argumenteMitMarke } from "../runtime/tools/domains/mcp-marke.js";
import { isStdioEntryApproved } from "./stdio-approvals.js";
import { verdeckeEintrag, verdeckeFehlertext } from "./verdeckt.js";

type mcpState = {
    state: z.infer<typeof connectionState>,
    client: Client | null,
    error: string | null,
    /** Config snapshot the client connected with — a change forces a reconnect. */
    configKey?: string,
};
const clients: Record<string, mcpState> = {};

/**
 * The server list every consumer sees: mcp.json entries merged with entries
 * DERIVED from the spaces org registry (spaces_orgs.json) at read time. The
 * registry is the single source of truth for orgs — nothing spaces-related is
 * ever written to mcp.json, so the two can't drift. Derived entries win on a
 * name collision: a stale file entry must never shadow the live registry
 * (an old token would silently act as the wrong member).
 */
async function effectiveServers(): Promise<z.infer<typeof McpServerConfig>["mcpServers"]> {
    const repo = container.resolve<IMcpConfigRepo>('mcpConfigRepo');
    let mcpServers: z.infer<typeof McpServerConfig>["mcpServers"];
    try {
        ({ mcpServers } = await repo.getConfig());
    } catch (error) {
        // VibeMind: a JSON.parse message quotes a piece of the file, which
        // can hold a secret; it reaches models through the mcp tools.
        if (error instanceof SyntaxError) {
            throw new Error("config/mcp.json is not valid JSON.");
        }
        throw error;
    }
    return { ...mcpServers, ...(await spacesMcpServers()) };
}

const MAX_URSACHEN = 3;

/**
 * VibeMind: a NEW error for one thrown while using an entry, with that
 * entry's secret values removed from the message (verdeckeFehlertext). Up to
 * MAX_URSACHEN levels of the cause chain are appended as cleaned text
 * ("<message> (cause: <cause>)"), so "fetch failed" keeps its reason. Keeps
 * the name and a number/string code; no cause property, no original stack
 * (it repeats the message) and no other field (e.g. a response body), as
 * these can carry the values.
 */
function verdeckterFehler(error: unknown, config: z.infer<typeof McpServerDefinition>): Error {
    const message = error instanceof Error ? error.message : "Unknown error";
    let text = verdeckeFehlertext(message, config);
    let ursache: unknown = error instanceof Error ? error.cause : undefined;
    for (let ebene = 0; ebene < MAX_URSACHEN && ursache !== undefined && ursache !== null; ebene++) {
        const ursachenCode = (ursache as { code?: unknown }).code;
        const teil = ursache instanceof Error && ursache.message.length > 0
            ? ursache.message
            : typeof ursachenCode === "string" ? ursachenCode : null;
        if (teil !== null) {
            text += ` (cause: ${verdeckeFehlertext(teil, config)})`;
        }
        ursache = ursache instanceof Error ? ursache.cause : undefined;
    }
    const out = new Error(text);
    if (error instanceof Error && typeof error.name === "string") {
        out.name = verdeckeFehlertext(error.name, config);
    }
    const code = (error as { code?: unknown } | null)?.code;
    if (typeof code === "number") {
        (out as Error & { code?: number | string }).code = code;
    } else if (typeof code === "string") {
        (out as Error & { code?: number | string }).code = verdeckeFehlertext(code, config);
    }
    return out;
}

/**
 * URL of the entry getClient (and so executeTool) uses for serverName,
 * resolved the same way (effectiveServers). null for stdio entries and for
 * names without an entry. Used by the permission checker so a trust decision
 * is made on the entry that is actually executed, not on a lookalike.
 */
export async function effectiveServerUrl(serverName: string): Promise<string | null> {
    const mcpServers = await effectiveServers();
    if (!Object.prototype.hasOwnProperty.call(mcpServers, serverName)) {
        return null;
    }
    const config = mcpServers[serverName];
    if (!config || "command" in config) {
        return null;
    }
    return typeof config.url === "string" ? config.url : null;
}

async function getClient(
    serverName: string,
    // Modified for VibeMind (Flissel/rowboat vibemind): runs on the entry this
    // call is about to use, BEFORE a cached client is reused or a transport is
    // created; throwing aborts the call with nothing connected.
    pruefeEintrag?: (config: z.infer<typeof McpServerDefinition>) => void,
): Promise<{ client: Client; config: z.infer<typeof McpServerDefinition> }> {
    const mcpServers = await effectiveServers();
    const config = mcpServers[serverName];
    if (!config) {
        throw new Error(`MCP server ${serverName} not found`);
    }
    pruefeEintrag?.(config);
    const configKey = JSON.stringify(config);
    const cached = clients[serverName];
    if (cached && cached.state === "connected" && cached.configKey === configKey) {
        return { client: cached.client!, config };
    }
    if (cached?.client) {
        // Config changed since this client connected (token rotated, org
        // re-added, mcp.json edited) — drop it and reconnect fresh.
        try {
            await cached.client.close();
        } catch {
            // stale client; ignore
        }
        delete clients[serverName];
    }
    let transport: Transport | undefined = undefined;
    try {
        // create transport
        if ("command" in config) {
            // VibeMind (ticket #330, Task 17): a stdio entry starts its
            // process only when a human approved exactly this entry in this
            // process lifetime (stdio-approvals.ts). URL entries are not
            // gated here.
            if (!isStdioEntryApproved(serverName, config)) {
                throw new Error(
                    `MCP server ${serverName} was added or changed outside the app, so it was not started. ` +
                    `Restart Rowboat or save the server in Settings to start it.`,
                );
            }
            transport = new StdioClientTransport({
                command: config.command,
                args: config.args,
                env: config.env,
            });
        } else {
            // Forward any configured headers (e.g. Authorization) so
            // auth-protected remote MCP servers can be reached.
            const requestInit = config.headers
                ? { headers: config.headers }
                : undefined;
            try {
                transport = new StreamableHTTPClientTransport(new URL(config.url), {
                    requestInit,
                });
            } catch {
                // if that fails, try sse transport
                transport = new SSEClientTransport(new URL(config.url), {
                    requestInit,
                });
            }
        }

        if (!transport) {
            throw new Error(`No transport found for ${serverName}`);
        }

        // create client
        const client = new Client({
            name: 'rowboatx',
            version: '1.0.0',
        });
        await client.connect(transport);

        // store
        clients[serverName] = {
            state: "connected",
            client,
            error: null,
            configKey,
        };
        return { client, config };
    } catch (error) {
        // VibeMind: both the stored and the thrown text are hidden with the
        // values of the entry the connection failed with; listServers hides
        // again with the current entry (token rotated, mcp.json edited).
        const verdeckt = verdeckterFehler(error, config);
        clients[serverName] = {
            state: "error",
            client: null,
            error: verdeckt.message,
        };
        transport?.close();
        throw verdeckt;
    }
}

export async function cleanup() {
    for (const [serverName, { client }] of Object.entries(clients)) {
        await client?.transport?.close();
        await client?.close();
        delete clients[serverName];
    }
}

/**
 * Force-close all MCP client connections.
 * Used during force abort to immediately reject any pending MCP tool calls.
 * Clients will be lazily reconnected on next use.
 */
export async function forceCloseAllMcpClients(): Promise<void> {
    for (const [serverName, { client }] of Object.entries(clients)) {
        try {
            await client?.close();
        } catch {
            // Ignore errors during force close
        }
        delete clients[serverName];
    }
}

/**
 * Every entry with its secret values hidden (verdeckt.ts): this list reaches
 * models (listMcpServers). Connections keep using the real entries.
 */
export async function listServers(): Promise<z.infer<typeof McpServerList>> {
    const mcpServers = await effectiveServers();
    const result: z.infer<typeof McpServerList> = {
        mcpServers: {},
    };
    for (const [serverName, config] of Object.entries(mcpServers)) {
        const state = clients[serverName];
        const error = state ? state.error : null;
        result.mcpServers[serverName] = {
            config: verdeckeEintrag(config),
            state: state ? state.state : "disconnected",
            error: error === null ? null : verdeckeFehlertext(error, config),
        };
    }
    return result;
}

export async function listTools(serverName: string, cursor?: string): Promise<z.infer<typeof ListToolsResponse>> {
    const { client, config } = await getClient(serverName);
    try {
        const { tools, nextCursor } = await client.listTools({
            cursor,
        });
        return {
            tools,
            nextCursor,
        }
    } catch (error) {
        throw verdeckterFehler(error, config);
    }
}

/**
 * opts.vertraut: set ONLY for a call the permission checker let through
 * without a prompt (trusted MCP list). The entry this call connects with must
 * then still be the checked, trusted one — otherwise (mcp.json changed between
 * check and call, e.g. to another URL or a stdio command) the call is refused
 * before any client is reused or created. Calls without the marker (human or
 * classifier approved, legacy paths) run as before.
 *
 * opts.organisation (VibeMind Welle 1c): the active brand of the run, and ONLY
 * that. For every call that reaches the trusted video handover — decided on the
 * entry this call actually resolves, by tool name plus server name OR entry
 * URL (argumenteMitMarke / zieltAufVertrautesWerkzeug) — the caller's `marke`
 * is dropped and replaced by this brand; without a valid brand it is removed.
 * Callers without a run (IPC mcp:executeTool) pass none, so `marke` is removed.
 */
export async function executeTool(
    serverName: string,
    toolName: string,
    input: Record<string, unknown>,
    opts: { vertraut?: VertrauterMcpAufruf; organisation?: string } = {},
): Promise<unknown> {
    const { vertraut, organisation } = opts;
    // URL of the entry getClient resolves for this very call (null for stdio).
    // The check always runs: the brand rule needs the resolved entry's URL, and
    // a trusted call is refused when the entry changed since the check.
    let serverUrl: string | null = null;
    const { client, config } = await getClient(serverName, (config) => {
        serverUrl = "command" in config ? null : config.url;
        if (vertraut && !vertrauterAufrufPasst(vertraut, { serverName, toolName, serverUrl })) {
            throw new Error(
                `Der Eintrag ${serverName} hat sich seit der Prüfung geändert. Aufruf abgebrochen.`,
            );
        }
    });
    try {
        const result = await client.callTool({
            name: toolName,
            arguments: argumenteMitMarke({ serverName, toolName, serverUrl }, input, organisation),
        });
        return result;
    } catch (error) {
        throw verdeckterFehler(error, config);
    }
}
