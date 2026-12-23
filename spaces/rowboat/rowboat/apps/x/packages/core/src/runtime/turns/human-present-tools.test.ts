// Modified for VibeMind (Flissel/rowboat vibemind): new test module — the
// built-in browser is offered only in turns with a human.
import { describe, expect, it } from "vitest";
import { HUMAN_PRESENT_ONLY_BUILTINS, offeredWithoutHuman } from "./human-present-tools.js";

describe("human-present-only builtins", () => {
    it("the set is exactly browser-control and load-browser-skill", () => {
        expect([...HUMAN_PRESENT_ONLY_BUILTINS].sort()).toEqual(["browser-control", "load-browser-skill"]);
    });

    it("withholds both built-in browser tools from a turn without a human", () => {
        expect(offeredWithoutHuman({ toolId: "builtin:browser-control", name: "browser-control" })).toBe(false);
        expect(offeredWithoutHuman({ toolId: "builtin:load-browser-skill", name: "load-browser-skill" })).toBe(false);
    });

    it("keeps every other builtin", () => {
        expect(offeredWithoutHuman({ toolId: "builtin:file-readText", name: "file-readText" })).toBe(true);
        expect(offeredWithoutHuman({ toolId: "builtin:loadSkill", name: "loadSkill" })).toBe(true);
    });

    it("an MCP tool named browser-control is not the built-in one and stays", () => {
        expect(offeredWithoutHuman({ toolId: "mcp:some-server:browser-control", name: "browser-control" })).toBe(true);
    });
});
