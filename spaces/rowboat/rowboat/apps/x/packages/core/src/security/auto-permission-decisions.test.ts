import { describe, expect, it } from "vitest";
import {
    DecisionSchema,
    MISSING_REASON,
    normalizeDecisions,
} from "./auto-permission-decisions.js";

const ids = new Set(["call_1", "call_2"]);

function parse(value: unknown) {
    return DecisionSchema.safeParse(value);
}

describe("auto permission decisions", () => {
    // The shape the classifier model really returns (turn logs 13.11.–09.12.2026):
    // a valid decision with no reason. It used to fail the schema, so every
    // such call fell back to the human although auto permission was on.
    it("accepts a decision without a reason and fills in the fixed text", () => {
        const parsed = parse({ decisions: [{ toolCallId: "call_1", decision: "allow" }] });
        expect(parsed.success).toBe(true);
        if (!parsed.success) return;
        expect(normalizeDecisions(parsed.data, ids)).toEqual([
            { toolCallId: "call_1", decision: "allow", reason: MISSING_REASON },
        ]);
    });

    it("treats an empty, blank or null reason like a missing one", () => {
        for (const reason of ["", "   ", null]) {
            const parsed = parse({ decisions: [{ toolCallId: "call_1", decision: "deny", reason }] });
            expect(parsed.success).toBe(true);
            if (!parsed.success) return;
            expect(normalizeDecisions(parsed.data, ids)).toEqual([
                { toolCallId: "call_1", decision: "deny", reason: MISSING_REASON },
            ]);
        }
    });

    it("keeps a given reason, trimmed", () => {
        const parsed = parse({
            decisions: [{ toolCallId: "call_2", decision: "deny", reason: "  deletes data  " }],
        });
        expect(parsed.success).toBe(true);
        if (!parsed.success) return;
        expect(normalizeDecisions(parsed.data, ids)).toEqual([
            { toolCallId: "call_2", decision: "deny", reason: "deletes data" },
        ]);
    });

    it("drops decisions for tool calls that were not asked about", () => {
        const parsed = parse({
            decisions: [
                { toolCallId: "call_1", decision: "allow" },
                { toolCallId: "call_other", decision: "allow", reason: "x" },
            ],
        });
        expect(parsed.success).toBe(true);
        if (!parsed.success) return;
        expect(normalizeDecisions(parsed.data, ids).map((d) => d.toolCallId)).toEqual(["call_1"]);
    });

    // Leniency stops at the reason: the decision itself stays strict, so an
    // unclear answer still goes to the human.
    it("still rejects a missing or unknown decision and a missing toolCallId", () => {
        expect(parse({ decisions: [{ toolCallId: "call_1" }] }).success).toBe(false);
        expect(parse({ decisions: [{ toolCallId: "call_1", decision: "maybe" }] }).success).toBe(false);
        expect(parse({ decisions: [{ decision: "allow", reason: "ok" }] }).success).toBe(false);
        expect(parse({ decisions: "allow" }).success).toBe(false);
    });
});
