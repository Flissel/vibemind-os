// VibeMind: Lese-Karten der Spaces aus WorkDir/vibemind-spaces/*.md.
// Erzeugt im aeusseren Repo von spaces/rowboat/scripts/agenten_verzeichnis.py. Keine Rowboat-Agenten:
// der Kopf hat eigene Felder (space, agent, titel, rolle, stand, beispiele | geplant), nie name/instructions/tools.
import { parse as parseYaml } from 'yaml'

export const ORDNER = 'vibemind-spaces'
export const LAEUFT = 'läuft'

export type SpaceKarte = {
  space: string
  agent: string
  titel: string
  rolle: string
  laeuft: boolean
  beispiele: string[]
  geplant: string | null
}

const KOPF = /^---\r?\n([\s\S]*?)\r?\n---(?:\r?\n|$)/

function text(wert: unknown): string | null {
  return typeof wert === 'string' && wert.trim() ? wert.trim() : null
}

/** Liest eine Karte; null, wenn der Kopf fehlt oder unvollstaendig ist (die Ansicht zeigt sie dann nicht). */
export function lesekarte(inhalt: string): SpaceKarte | null {
  const treffer = KOPF.exec(inhalt)
  if (!treffer) return null
  let kopf: unknown
  try { kopf = parseYaml(treffer[1]) } catch { return null }
  if (!kopf || typeof kopf !== 'object' || Array.isArray(kopf)) return null
  const k = kopf as Record<string, unknown>
  const space = text(k.space), agent = text(k.agent), titel = text(k.titel), rolle = text(k.rolle), stand = text(k.stand)
  if (!space || !agent || !titel || !rolle || !stand) return null
  const laeuft = stand === LAEUFT
  const beispiele = laeuft && Array.isArray(k.beispiele)
    ? k.beispiele.map(text).filter((s): s is string => s !== null).slice(0, 4)
    : []
  return { space, agent, titel, rolle, laeuft, beispiele, geplant: laeuft ? null : text(k.geplant) }
}

/** Laufende zuerst, dann nach Titel. */
export function sortiert(karten: SpaceKarte[]): SpaceKarte[] {
  return [...karten].sort((a, b) => Number(b.laeuft) - Number(a.laeuft) || a.titel.localeCompare(b.titel, 'de'))
}

type Invoke = typeof window.ipc.invoke

/** Liest den Ordner nur ueber die Lese-Kanaele des Arbeitsbereichs. Im Fernbetrieb gehen genau diese
 *  Kanaele an die Zentrale (RPC_CHANNELS in apps/server/src/channels.ts), also an deren WorkDir. */
export async function kartenLaden(invoke: Invoke): Promise<SpaceKarte[] | 'kein_ordner'> {
  const { exists } = await invoke('workspace:exists', { path: ORDNER })
  if (!exists) return 'kein_ordner'
  const eintraege = await invoke('workspace:readdir', { path: ORDNER, opts: { allowedExtensions: ['.md'] } })
  const dateien = eintraege.filter((e) => e.kind === 'file' && e.name.toLowerCase() !== 'readme.md')
  const gelesen = await Promise.all(dateien.map(async (e) => {
    try {
      const datei = await invoke('workspace:readFile', { path: e.path, encoding: 'utf8' })
      return lesekarte(datei.data)
    } catch { return null }
  }))
  return sortiert(gelesen.filter((k): k is SpaceKarte => k !== null))
}
