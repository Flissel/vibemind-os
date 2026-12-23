// Modified for VibeMind (Flissel/rowboat vibemind): new module (human presence by origin).
// Who called the IPC handler running now, moved out of ipc.ts so the spaces
// handlers (spaces/ipc.ts, which ipc.ts imports) can read it too.
// VibeMind (ticket #330, Task 17 fix round 1): 'embed' = the embed bridge
// (embed-host.ts): its token sits in embed.json and is also used by other
// local programs (the rowboat-ui access for agents). Handlers read it with
// currentIpcOrigin().
// Fix round 2 (review m-5): every handler runs inside invokeIpcChannel, which
// always sets the origin.
// Fix round 3 (operator decision 19.11.2026): whether the embed is restricted
// is core's EMBED_IS_TRUSTED (security/restricted-principal.ts, true for now:
// the embed is treated as the renderer). A handler reached outside
// invokeIpcChannel has no recorded origin ('unknown') and stays restricted.
// Human presence by origin: 'embed-agent' = an embed connection that announced
// itself as a program (hello with unattended: true). Same trust as 'embed',
// but never the human: the runs it starts are unattended, its answers are
// delegated (humanPresentForOrigin).
import { AsyncLocalStorage } from 'node:async_hooks';
import {
  answeredByForOrigin,
  humanPresentForOrigin,
  type CallerOrigin,
} from '@x/core/dist/security/restricted-principal.js';

export type IpcOrigin = 'renderer' | 'embed' | 'embed-agent';

export const ipcOrigin = new AsyncLocalStorage<IpcOrigin>();

export function currentIpcOrigin(): CallerOrigin {
  return ipcOrigin.getStore() ?? 'unknown';
}

export function answeredByForCaller(): 'human' | 'delegated' {
  return answeredByForOrigin(currentIpcOrigin());
}

// Whether a run the current caller starts is attended (config.humanAvailable).
export function humanPresentForCaller(): boolean {
  return humanPresentForOrigin(currentIpcOrigin());
}
