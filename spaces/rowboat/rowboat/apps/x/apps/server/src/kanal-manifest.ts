// VibeMind addition: the channel manifest. A host that runs the renderer
// outside the Electron shell (VibeMind) needs to know which channels exist,
// which of them are push channels, and which this server serves over /rpc
// and WS. Generated into apps/x/kanal-manifest.json by scripts/kanal-manifest.mjs.
import { ipc, pushChannels } from '@x/shared';
import { RPC_CHANNELS } from './channels.js';

export type KanalManifest = {
  /** Renderer request/response channels (ipcSchemas, not push). */
  invoke: string[];
  /** Renderer push channels (ipcSchemas whose response is null). */
  push: string[];
  /** Channels this server serves over POST /rpc/{channel}. */
  server: string[];
  /** Push channels this server broadcasts over WS /events. */
  serverPush: string[];
};

const sortiert = (kanaele: readonly string[]): string[] => [...kanaele].sort();

export function buildKanalManifest(): KanalManifest {
  const alle = Object.keys(ipc.ipcSchemas) as Array<keyof typeof ipc.ipcSchemas>;
  return {
    invoke: sortiert(alle.filter((c) => !ipc.isPushChannel(c))),
    push: sortiert(alle.filter((c) => ipc.isPushChannel(c))),
    server: sortiert(RPC_CHANNELS),
    serverPush: sortiert(pushChannels.PUSH_CHANNELS),
  };
}
