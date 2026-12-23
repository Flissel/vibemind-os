// Modified for VibeMind (Flissel/rowboat vibemind): new module (human presence by origin;
// terminal channels only for a human).
// A caller announces itself as a program with this header (apps/server
// server.ts): its runs are unattended and its answers delegated, whatever key
// it holds. Main sends it on calls it forwards for an "embed-agent" origin.
// A leaf with no imports on purpose: the server's auth middleware reads it
// without loading the core (restricted-principal.ts re-exports the values).
export const HUMAN_ABSENT_HEADER = "x-rowboat-human";
export const HUMAN_ABSENT_VALUE = "absent";

// The refusal when a caller that is not the human answers a question put to
// the human (sessions' ask-human, the legacy runs' human input).
export const HUMAN_ONLY_ANSWER =
    "Only a human may answer this question; the answer was not delivered.";

// The refusal when a caller that is not the human uses a terminal channel
// (terminal:ensure / input / resize / dispose start and drive a shell on the
// core's machine with its whole environment).
export const HUMAN_ONLY_TERMINAL =
    "Only a human may use the terminal; the call was not carried out.";
