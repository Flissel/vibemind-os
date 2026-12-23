// Modified for VibeMind (Flissel/rowboat vibemind): the mcp tools never hand a
// model the secret values of an MCP entry, and hidden placeholders are never
// written back over the real values. Error texts arrive cleaned from mcp.ts
// (verdeckterFehler). Transports and client are fakes.
import { beforeEach, describe, expect, it, vi } from "vitest";

const state = vi.hoisted(() => ({
    file: {} as Record<string, unknown>,
    spaces: {} as Record<string, unknown>,
    upserts: [] as Array<{ name: string; config: unknown }>,
    configFehler: null as unknown,
    connectFehler: null as string | null,
    callFehler: null as string | null,
}));

vi.mock("../../../di/container.js", () => ({
    default: {
        resolve: (name: string) => {
            if (name !== "mcpConfigRepo") throw new Error(`unexpected resolve ${name}`);
            return {
                getConfig: async () => {
                    if (state.configFehler) throw state.configFehler;
                    return { mcpServers: state.file };
                },
                upsert: async (serverName: string, config: unknown) => {
                    state.upserts.push({ name: serverName, config });
                },
            };
        },
    },
}));
vi.mock("../../../spaces/orgs.js", () => ({ spacesMcpServers: async () => state.spaces }));
const approveStdioEntry = vi.hoisted(() => vi.fn());
vi.mock("../../../mcp/stdio-approvals.js", async (importOriginal) => {
    const original = await importOriginal<typeof import("../../../mcp/stdio-approvals.js")>();
    return {
        ...original,
        approveStdioEntry: (...args: Parameters<typeof original.approveStdioEntry>) => {
            approveStdioEntry(...args);
            return original.approveStdioEntry(...args);
        },
    };
});
vi.mock("@modelcontextprotocol/sdk/client/streamableHttp.js", () => ({
    StreamableHTTPClientTransport: class {
        close() {}
    },
}));
vi.mock("@modelcontextprotocol/sdk/client/sse.js", () => ({
    SSEClientTransport: class {
        close() {}
    },
}));
vi.mock("@modelcontextprotocol/sdk/client", () => ({
    Client: class {
        async connect() {
            if (state.connectFehler) throw new Error(state.connectFehler);
        }
        async close() {}
        async listTools() {
            return { tools: [] };
        }
        async callTool() {
            if (state.callFehler) throw new Error(state.callFehler);
            return { content: [] };
        }
    },
}));

const { cleanup } = await import("../../../mcp/mcp.js");
const { mcpTools } = await import("./mcp.js");

const PROBEWERTE = ["probe-wert-bearer", "probe-wert-pfad", "probe-wert-spaces", "probe-wert-umgebung", "probe-wert-argument"];

beforeEach(async () => {
    await cleanup();
    state.upserts = [];
    approveStdioEntry.mockClear();
    state.configFehler = null;
    state.connectFehler = null;
    state.callFehler = null;
    state.file = {
        web: { url: "https://h.example/probe-wert-pfad/mcp", headers: { Authorization: "Bearer probe-wert-bearer" } },
        lokal: { command: "node", args: ["probe-wert-argument"], env: { KEY: "probe-wert-umgebung" } },
    };
    state.spaces = { org: { url: "https://spaces.example/mcp", headers: { authorization: "Bearer probe-wert-spaces" } } };
});

type Ergebnis = { success?: boolean; error?: string; count?: number; result?: unknown };
const run = async (name: keyof typeof mcpTools, input: Record<string, unknown>, ctx?: Record<string, unknown>) =>
    (await mcpTools[name].execute(input, ctx)) as Ergebnis;

describe("listMcpServers", () => {
    it("returns no probe value and the right count", async () => {
        const out = await run("listMcpServers", {});
        const text = JSON.stringify(out);
        for (const wert of PROBEWERTE) {
            expect(text, wert).not.toContain(wert);
        }
        expect(out.count).toBe(3);
        expect(text).toContain("https://h.example/[hidden]");
    });

    it("broken mcp.json: the fixed text, no piece of the file", async () => {
        try {
            JSON.parse('{"mcpServers": {"x": {"headers": {"A": probe-wert-dateistueck}}}}');
        } catch (error) {
            state.configFehler = error;
        }
        expect(state.configFehler).toBeInstanceOf(SyntaxError);
        const out = await run("listMcpServers", {});
        expect(out.error).toBe("Failed to list MCP servers: config/mcp.json is not valid JSON.");
    });

    it("its description tells the model that secret values are hidden", () => {
        expect(mcpTools.listMcpServers.description).toBe(
            'List all available MCP servers from the configuration. Secret values (header values, env values, command arguments and everything in a URL after the host) are shown as "[hidden]".',
        );
    });
});

describe("addMcpServer refuses hidden placeholders", () => {
    it.each([
        ["header", { url: "https://h.example/mcp", headers: { Authorization: "[hidden]" } }],
        ["url", { url: "https://h.example/[hidden]" }],
        ["env", { command: "node", env: { KEY: "[hidden]" } }],
        ["arg", { command: "node", args: ["[hidden]"] }],
    ])("%s: success false, nothing written", async (_label, config) => {
        const out = await run("addMcpServer", { serverName: "web", config }, { humanApproved: true });
        expect(out.success).toBe(false);
        expect(out.error).toContain("[hidden]");
        expect(out.error).toMatch(/Settings/);
        expect(state.upserts).toEqual([]);
        expect(approveStdioEntry).not.toHaveBeenCalled();
    });

    it("a stdio entry with a placeholder is not approved, even with humanApproved; without one it is", async () => {
        const mitPlatzhalter = { command: "node", args: ["server.js"], env: { KEY: "[hidden]" } };
        const out = await run("addMcpServer", { serverName: "lokal", config: mitPlatzhalter }, { humanApproved: true });
        expect(out.success).toBe(false);
        expect(approveStdioEntry).not.toHaveBeenCalled();
        expect(state.upserts).toEqual([]);
        // Control: the spy sees a real approval.
        const echt = { command: "node", args: ["server.js"], env: { KEY: "probe-wert-neu-env" } };
        expect(await run("addMcpServer", { serverName: "lokal", config: echt }, { humanApproved: true })).toMatchObject({ success: true });
        expect(approveStdioEntry).toHaveBeenCalledWith("lokal", echt);
    });

    it("an http entry without placeholders is written as before", async () => {
        const config = { url: "https://h.example/mcp", headers: { Authorization: "Bearer probe-wert-neu" } };
        const out = await run("addMcpServer", { serverName: "neu", config });
        expect(out.success).toBe(true);
        expect(state.upserts).toEqual([{ name: "neu", config }]);
    });
});

describe("error texts of listMcpTools and executeMcpTool", () => {
    it("listMcpTools: connection error without the probe value", async () => {
        state.connectFehler = "401 Bearer probe-wert-bearer at https://h.example/probe-wert-pfad/mcp";
        const out = await run("listMcpTools", { serverName: "web" });
        expect(out.error).toContain("Failed to list MCP tools");
        for (const wert of PROBEWERTE) {
            expect(out.error, wert).not.toContain(wert);
        }
    });

    it("executeMcpTool: call error without the probe value (spaces entry)", async () => {
        state.callFehler = "server said: authorization Bearer probe-wert-spaces is expired";
        const out = await run("executeMcpTool", { serverName: "org", toolName: "x", arguments: {} });
        expect(out.success).toBe(false);
        expect(out.error).toContain("Failed to execute MCP tool");
        expect(out.error).not.toContain("probe-wert-spaces");
    });
});
