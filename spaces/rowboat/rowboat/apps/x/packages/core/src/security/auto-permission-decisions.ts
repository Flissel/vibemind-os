// Modified for VibeMind (Flissel/rowboat vibemind): the answer shape of the
// auto permission classifier, split out of auto-permission-classifier.ts so it
// can be tested without a model.
//
// Why the reason is optional: the classifier model regularly answers
// {toolCallId, decision} and leaves the reason out. With a required reason the
// whole answer failed the schema (also on the retry), the turn logged
// tool_permission_classification_failed and every call went back to the human
// although auto permission was on: 10 of 17 classifier batches in the turn
// logs of 13.11.–09.12.2026, each of them a plain "allow". A missing, empty or
// null reason therefore gets a fixed text. The decision itself stays strict.
import { z } from "zod";

export const MISSING_REASON = "No reason given by the classifier.";

export const DecisionSchema = z.object({
    decisions: z.array(z.object({
        toolCallId: z.string(),
        decision: z.enum(["allow", "deny"]),
        reason: z.string().nullish(),
    })),
});

export type AutoPermissionDecision = {
    toolCallId: string;
    decision: "allow" | "deny";
    reason: string;
};

// Keeps only decisions for the tool calls that were asked about and gives
// every one a non-empty reason.
export function normalizeDecisions(
    answer: z.infer<typeof DecisionSchema>,
    askedIds: ReadonlySet<string>,
): AutoPermissionDecision[] {
    return answer.decisions
        .filter((decision) => askedIds.has(decision.toolCallId))
        .map((decision) => ({
            toolCallId: decision.toolCallId,
            decision: decision.decision,
            reason: decision.reason?.trim() || MISSING_REASON,
        }));
}
