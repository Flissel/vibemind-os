// Modified for VibeMind (Flissel/rowboat vibemind): new test module — the
// pre-built agents run without a human, so they search with file-grep instead
// of the shell (shell lock).
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { describe, expect, it } from "vitest";
import { parse } from "yaml";
import { BuiltinTools } from "../runtime/tools/catalog.js";

const here = path.dirname(fileURLToPath(import.meta.url));

function load(name: string): { tools: Record<string, { type: string; name: string }>; body: string } {
    const text = fs.readFileSync(path.join(here, `${name}.md`), "utf8").replace(/\r\n/g, "\n");
    const match = /^---\n([\s\S]*?)\n---\n([\s\S]*)$/.exec(text);
    if (!match) throw new Error(`${name}.md has no front matter`);
    const front = parse(match[1]) as { tools: Record<string, { type: string; name: string }> };
    return { tools: front.tools, body: match[2] };
}

// Tool names the instructions mention in backticks: hyphenated identifiers
// (file-grep, file-readText, ...) — paths, file names and JSON keys excluded.
function mentionedTools(body: string): string[] {
    const names = [...body.matchAll(/`([A-Za-z]+(?:-[A-Za-z]+)+)`/g)].map((m) => m[1]);
    return [...new Set(names)];
}

describe.each(["email-draft", "meeting-prep"])("pre-built agent %s", (name) => {
    const { tools, body } = load(name);

    it("has no executeCommand, neither as a tool nor in its instructions", () => {
        expect(Object.keys(tools)).not.toContain("executeCommand");
        expect(Object.values(tools).map((t) => t.name)).not.toContain("executeCommand");
        expect(body).not.toMatch(/executeCommand/);
        expect(body).not.toMatch(/grep -r/);
    });

    it("has file-grep as a builtin and names it in its instructions", () => {
        expect(tools["file-grep"]).toEqual({ type: "builtin", name: "file-grep" });
        expect(mentionedTools(body)).toContain("file-grep");
    });

    it("every tool it lists or names exists in the builtin catalog", () => {
        for (const tool of Object.values(tools)) {
            expect(tool.type).toBe("builtin");
            expect(BuiltinTools, tool.name).toHaveProperty([tool.name]);
        }
        for (const mentioned of mentionedTools(body)) {
            expect(BuiltinTools, mentioned).toHaveProperty([mentioned]);
            expect(Object.keys(tools), mentioned).toContain(mentioned);
        }
    });
});
