import path from 'node:path';

// VibeMind-Einbettung: echter Pfad gegen Ordner-Verknüpfungen (Sicherheitsdurchsicht B5).
// workspace:stat meldet isSymlink nur für das letzte Glied; eine Junction oder ein Symlink weiter vorn im Pfad
// (knowledge/x -> anderswo) bliebe unsichtbar. Für eingebettete Gäste gilt darum: das Ziel muss nach realpath im
// Arbeitsordner liegen – dasselbe Muster wie app://workspace in main.ts und realpathEscapes im Core.
// Bewusst nur auf dem Einbettungsweg: Rowboats eigene Oberfläche zeigt verknüpfte Ordner weiter.

/** Kanäle, deren Pfad auf dem Einbettungsweg gegen den echten Arbeitsordner geprüft wird. */
export const EMBED_PFAD_KANAELE: ReadonlySet<string> = new Set(['workspace:stat', 'workspace:readFile']);
export const EMBED_FORBIDDEN_PATH = 'forbidden_path';

export interface EmbedPfadDeps {
  /** Arbeitsordner (absolut). */
  root: () => string;
  /** Relativer Pfad -> absolut im Arbeitsordner; wirft bei `..` und Ähnlichem. */
  resolve: (relPath: string) => string;
  realpath: (p: string) => Promise<string>;
  log?: (message: string) => void;
}

function istFehlend(err: unknown): boolean {
  const code = (err as { code?: unknown } | null)?.code;
  return code === 'ENOENT' || code === 'ENOTDIR';
}

/**
 * Wirft `forbidden_path`, wenn der Pfad eines geprüften Kanals über eine Verknüpfung aus dem Arbeitsordner führt.
 * Fehlt das Ziel, entscheidet der Kanal selbst (er meldet dann „nicht gefunden"); andere Kanäle laufen durch.
 */
export async function embedPfadPruefen(channel: string, args: unknown, deps: EmbedPfadDeps): Promise<void> {
  if (!EMBED_PFAD_KANAELE.has(channel)) return;
  const rel = (args as { path?: unknown } | null)?.path;
  if (typeof rel !== 'string' || rel === '') return; // das Schema des Kanals lehnt das ab
  const abs = deps.resolve(rel);
  const realRoot = await deps.realpath(deps.root());
  let realTarget: string;
  try {
    realTarget = await deps.realpath(abs);
  } catch (err) {
    if (istFehlend(err)) return;
    throw err;
  }
  if (realTarget === realRoot || realTarget.startsWith(realRoot + path.sep)) return;
  deps.log?.(`[embed] ${EMBED_FORBIDDEN_PATH}: ${channel} ${rel} fuehrt ueber eine Verknuepfung aus dem Arbeitsordner`);
  const err = new Error(`${EMBED_FORBIDDEN_PATH}: ${channel} – Pfad fuehrt ueber eine Verknuepfung aus dem Arbeitsordner`);
  (err as Error & { code: string }).code = EMBED_FORBIDDEN_PATH;
  throw err;
}
