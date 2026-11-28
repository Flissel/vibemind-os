import fsSync from 'node:fs';
import fs from 'node:fs/promises';
import path from 'node:path';
import type { IpcMainInvokeEvent } from 'electron';
import { WorkDir } from '@x/core/dist/config/config.js';
// VibeMind (#330, Task 17 fix round 3): app:// gate moved into core, where it
// follows EMBED_IS_TRUSTED and is tested for both values.
import { embedMayServe } from '@x/core/dist/security/restricted-principal.js';
import { generateEmbedToken, startEmbedBridge, type EmbedBridge } from '@x/server';
import { isEmbedUnsupportedInvoke } from '@x/shared/dist/embed-channels.js';
import { konzeptOeffnenPfad } from '@x/shared/dist/konzept.js';
import { invokeIpcChannel, listInvokeChannels } from './ipc.js';
import { setEmbedSink } from './embed-sink.js';
import { dispatchDeepLink } from './deeplink.js';

/** rowboat://open-Link fuer einen geprueften Konzept-Pfad, sonst null. */
export function konzeptOeffnenLink(requested: unknown): string | null {
  const p = konzeptOeffnenPfad(requested);
  return p === null ? null : `rowboat://open?type=file&path=${encodeURIComponent(p)}`;
}

// VibeMind-Einbettung (Spec vibemind-os 2026-10-17-rowboat-einbettung): startet den lokalen
// Zugang und schreibt embed.json, ueber die sich die Multiverse-Ansicht der voice-App verbindet.

export const EMBED_INFO_FILE = 'embed.json';

export function embedRequested(
  argv: readonly string[] = process.argv,
  env: NodeJS.ProcessEnv = process.env,
): boolean {
  return argv.includes('--embed') || env.ROWBOAT_EMBED === '1';
}

let bridge: EmbedBridge | null = null;

export async function startEmbedHost(options: {
  showApp: () => void;
  preloadPath: string;
  serveApp: (request: Request) => Promise<Response>;
}): Promise<void> {
  if (bridge) return;
  const token = generateEmbedToken();
  const live = await startEmbedBridge({
    token,
    invoke: (channel, sender, args) =>
      // VibeMind (#330, Task 17): 'embed'. Fix round 3: restricted only while
      // core's EMBED_IS_TRUSTED is false; trusted, it is treated as the renderer.
      invokeIpcChannel(channel, { sender } as unknown as IpcMainInvokeEvent, args, 'embed'),
    invokeChannels: listInvokeChannels,
    isUnsupported: isEmbedUnsupportedInvoke,
    // VibeMind (#330, Task 17 fix round 1, review I-1): app://workspace/<path>
    // serves workspace files; a protected entry is not served to a restricted
    // embed (fix round 3: everything is served while the embed is trusted).
    serveApp: async (request) => (await embedMayServe(request.url)) ? options.serveApp(request) : new Response('Forbidden', { status: 403 }),
    // „In Rowboat öffnen": ein gepruefter Wissens-HTML-Pfad (nie Kanal, nie ..) oeffnet die Datei im eigenen
    // Fenster ueber den Deep-Link-Weg; jeder andere Pfad zeigt nur das Fenster, wie ohne Pfad.
    onShowApp: (requested) => {
      options.showApp();
      const link = konzeptOeffnenLink(requested);
      if (link) dispatchDeepLink(link);
    },
    // app:openUrl ist ein Fenster-Kanal: nur an die anderen Einbettungs-Verbindungen, nie ueber
    // mirrorToEmbed und nie an Rowboats eigenes Fenster.
    onOpenUrl: (url, sender) => live.broadcastExcept('app:openUrl', { url }, sender),
    log: (message) => console.warn(message),
  });
  bridge = live;
  setEmbedSink((channel, payload) => live.broadcast(channel, payload));
  const file = path.join(WorkDir, EMBED_INFO_FILE);
  const tmp = `${file}.${process.pid}.tmp`;
  const info = { v: 1, port: live.port, token, pid: process.pid, preloadPath: options.preloadPath };
  await fs.writeFile(tmp, JSON.stringify(info), { mode: 0o600 });
  await fs.rename(tmp, file);
  console.log(`[embed] Einbettungszugang auf 127.0.0.1:${live.port} (${EMBED_INFO_FILE})`);
}

/** Beim Beenden: embed.json nur loeschen, wenn sie von diesem Prozess stammt. */
export function stopEmbedHost(): void {
  if (!bridge) return;
  setEmbedSink(null);
  const file = path.join(WorkDir, EMBED_INFO_FILE);
  try {
    const info = JSON.parse(fsSync.readFileSync(file, 'utf8')) as { pid?: unknown };
    if (info.pid === process.pid) fsSync.rmSync(file, { force: true });
  } catch {
    // weg oder fremd: nichts zu tun
  }
  void bridge.close();
  bridge = null;
}
