// Modified for VibeMind (Flissel/rowboat vibemind): a broken config/mcp.json
// never reaches a model as a quoted piece of the file. Real FSMcpConfigRepo
// in a temp workspace; nothing is connected.
import fsSync from "node:fs";
import fs from "node:fs/promises";
import os from "node:os";
import path from "node:path";
import { afterAll, beforeEach, describe, expect, it, vi } from "vitest";

const root = fsSync.realpathSync(fsSync.mkdtempSync(path.join(os.tmpdir(), "mcp-repo-kaputt-ws-")));
process.env.ROWBOAT_WORKDIR = root;

vi.mock("../knowledge/version_history.js", () => ({
    commitAll: async () => undefined,
    initRepo: async () => undefined,
}));
vi.mock("../di/container.js", async () => {
    const { FSMcpConfigRepo } = await import("./repo.js");
    const mcpRepo = new FSMcpConfigRepo();
    return {
        default: {
            resolve: (name: string) => {
                if (name === "mcpConfigRepo") return mcpRepo;
                throw new Error(`unexpected resolve ${name}`);
            },
        },
    };
});
vi.mock("../spaces/orgs.js", () => ({ spacesMcpServers: async () => ({}) }));

const { FSMcpConfigRepo } = await import("./repo.js");
const { mcpTools } = await import("../runtime/tools/domains/mcp.js");

const mcpFile = path.join(root, "config", "mcp.json");
// The unquoted value makes JSON.parse quote this very spot in its message.
const KAPUTT = '{"mcpServers": {"x": {"url": "https://h.example/mcp", "headers": {"A": Bearer probe-wert-dateistueck}}}}';
const UNGUELTIG = "config/mcp.json is not valid JSON.";

beforeEach(async () => {
    await fs.mkdir(path.join(root, "config"), { recursive: true });
    await fs.writeFile(mcpFile, KAPUTT);
});

afterAll(async () => {
    await fs.rm(root, { recursive: true, force: true });
});

describe("broken config/mcp.json", () => {
    it("getConfig throws the fixed text, not the JSON.parse message", async () => {
        const err = await new FSMcpConfigRepo().getConfig().then(
            () => { throw new Error("expected a rejection"); },
            (error: unknown) => error as Error,
        );
        expect(err.message).toBe(UNGUELTIG);
        expect(String(err.stack)).not.toContain("probe-wert");
        expect(err.cause).toBeUndefined();
    });

    it("addMcpServer (http entry, no placeholder): the error holds no probe value and no piece of the file", async () => {
        const out = (await mcpTools.addMcpServer.execute(
            { serverName: "neu", config: { url: "https://h.example/mcp" } },
            undefined,
        )) as { success?: boolean; error?: string };
        expect(out.success).not.toBe(true);
        expect(out.error).toContain(UNGUELTIG);
        expect(out.error).not.toContain("probe-wert");
        expect(out.error).not.toContain("mcpServers");
        expect(out.error).not.toContain("Bearer");
        expect(await fs.readFile(mcpFile, "utf8")).toBe(KAPUTT);
    });

    it("listMcpServers: the fixed text", async () => {
        const out = (await mcpTools.listMcpServers.execute({}, undefined)) as { error?: string };
        expect(out.error).toBe(`Failed to list MCP servers: ${UNGUELTIG}`);
    });

    it("a readable file still parses", async () => {
        await fs.writeFile(mcpFile, JSON.stringify({ mcpServers: { a: { url: "https://h.example/mcp" } } }));
        await expect(new FSMcpConfigRepo().getConfig()).resolves.toEqual({ mcpServers: { a: { url: "https://h.example/mcp" } } });
    });
});
